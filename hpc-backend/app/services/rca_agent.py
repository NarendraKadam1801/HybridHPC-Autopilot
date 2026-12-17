import json
from datetime import datetime, timezone, timedelta
from typing import TypedDict
import httpx
from google import genai
from langgraph.graph import StateGraph, END
from sqlalchemy.orm import Session
from app.database import settings
from app.models.tables import Incident, ClusterNode, RcaReport, ApprovalRequest, AuditLog

ALLOWED_PLAYBOOKS = ["clean_tmp_disk.yml", "restart_slurmd.yml", "cancel_zombie_job.yml", "drain_and_burst_cloud.yml"]

class RcaState(TypedDict):
    incident_id: int
    node_name: str
    description: str
    logs: str
    past_rcas: str
    diagnosis: dict

def _fetch_loki_logs(node_name: str) -> str:
    try:
        r = httpx.get(f"{settings.loki_url}/loki/api/v1/query_range", params={"query": f'{{host="{node_name}"}}', "limit": 25}, timeout=3.0)
        streams = r.json().get("data", {}).get("result", [])
        lines = [val[1] for s in streams for val in s.get("values", [])][-15:]
        return "\n".join(lines) if lines else "No recent Loki log lines found."
    except Exception as e:
        return f"Loki unavailable: {e}"

def gather_context(state: RcaState) -> RcaState:
    state["logs"] = _fetch_loki_logs(state["node_name"])
    return state

def diagnose_llm(state: RcaState) -> RcaState:
    client = genai.Client(api_key=settings.gemini_api_key)
    prompt = f"""You are an HPC Site Reliability Engineer. Analyze this Slurm cluster incident and return ONLY valid JSON with keys: root_cause (string), playbook (must be one of {ALLOWED_PLAYBOOKS}), risk_level ("LOW" or "HIGH"), confidence (float 0.0-1.0).
Node: {state["node_name"]}
Incident: {state["description"]}
Recent Logs:
{state["logs"]}
Past RCAs:
{state["past_rcas"]}
Rules: restart_slurmd.yml, clean_tmp_disk.yml, cancel_zombie_job.yml are LOW risk. drain_and_burst_cloud.yml is HIGH risk."""
    try:
        resp = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
        raw = resp.text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(raw)
        if parsed.get("playbook") not in ALLOWED_PLAYBOOKS:
            parsed["playbook"] = "restart_slurmd.yml"
        if parsed.get("risk_level") not in ("LOW", "HIGH"):
            parsed["risk_level"] = "HIGH"
        state["diagnosis"] = parsed
    except Exception as e:
        state["diagnosis"] = {"root_cause": f"{state['description']} (LLM fallback: {e})", "playbook": "restart_slurmd.yml", "risk_level": "HIGH", "confidence": 0.60}
    return state

_wf = StateGraph(RcaState)
_wf.add_node("gather_context", gather_context)
_wf.add_node("diagnose_llm", diagnose_llm)
_wf.set_entry_point("gather_context")
_wf.add_edge("gather_context", "diagnose_llm")
_wf.add_edge("diagnose_llm", END)
RCA_GRAPH = _wf.compile()

def process_open_incidents(db: Session) -> list:
    open_incs = db.query(Incident).filter_by(status="OPEN").all()
    past = db.query(RcaReport).order_by(RcaReport.created_at.desc()).limit(3).all()
    past_txt = "\n".join([f"- {r.root_cause} -> {r.recommended_action}" for r in past]) or "None"
    processed = []
    for inc in open_incs:
        node = db.query(ClusterNode).filter_by(node_id=inc.node_id).first()
        node_name = node.node_name if node else "cluster-wide"
        res = RCA_GRAPH.invoke({"incident_id": inc.incident_id, "node_name": node_name, "description": inc.description or "", "logs": "", "past_rcas": past_txt, "diagnosis": {}})
        diag = res["diagnosis"]
        playbook = diag["playbook"]
        risk = diag["risk_level"]

        db.add(RcaReport(
            incident_id=inc.incident_id, ai_model="gemini-3.5-flash-lite",
            root_cause=diag["root_cause"], recommended_action=f"playbook:{playbook} (risk={risk})",
            confidence_score=round(float(diag.get("confidence", 0.85)), 4)
        ))
        if risk == "HIGH":
            inc.status = "INVESTIGATING"
            db.add(ApprovalRequest(
                incident_id=inc.incident_id, requested_action=f"Execute {playbook} on {node_name}",
                approval_status="PENDING", expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
                comment=diag["root_cause"]
            ))
        else:
            inc.status = "REMEDIATING"

        db.add(AuditLog(
            incident_id=inc.incident_id, actor_type="SERVICE", action="RCA_COMPLETED",
            details={"playbook": playbook, "risk_level": risk, "node": node_name}
        ))
        processed.append({"incident_id": inc.incident_id, "node": node_name, "playbook": playbook, "risk_level": risk, "root_cause": diag["root_cause"]})
    db.commit()
    return processed
