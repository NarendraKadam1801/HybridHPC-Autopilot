"""Offline checks of actual source functions. No live cluster, DB or AI requests."""
import ast
import datetime as dt
import importlib.util
import json
import re
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ROOT / "hpc-backend" / "app" / "services"


def load_functions(filename, names, namespace=None):
    # Extract only named definitions so imports do not initialize a live service,
    # or read private settings. These are the actual definitions in the repository.
    path = SERVICES / filename
    tree = ast.parse(path.read_text())
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in nodes} != set(names):
        raise AssertionError(f"Missing tested function(s): {filename}")
    scope = dict(namespace or {})
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), scope)
    return scope


policy = load_functions("anomaly_worker.py", {"sustained", "classify"})
confirmed = load_functions("lifecycle.py", {"confirmed"})["confirmed"]

spec = importlib.util.spec_from_file_location("offline_recovery", SERVICES / "recovery.py")
recovery = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = recovery
spec.loader.exec_module(recovery)


def sample(ts=1000, **overrides):
    return {
        "sample": ts, "scheduler": "idle", "load1": 0.8,
        "disk_used_pct": 40, "mem_used_pct": 30, "cpu_used_pct": 12,
        **overrides,
    }


def classify(current, history=(), host="local-node1"):
    return policy["classify"](host, current, list(history))[0]


class DetectionTests(unittest.TestCase):
    def test_normal_not_incident(self):
        self.assertIsNone(classify(sample()))

    def test_disk_boundary(self):
        self.assertIsNone(classify(sample(disk_used_pct=85)))
        self.assertEqual(classify(sample(disk_used_pct=86)), "DISK_SPACE_CRITICAL")

    def test_memory_boundary(self):
        self.assertIsNone(classify(sample(mem_used_pct=90)))
        self.assertEqual(classify(sample(mem_used_pct=91)), "MEMORY_PRESSURE_OOM_RISK")

    def test_worker_requires_sustained_unavailable(self):
        current = sample(scheduler="down*")
        self.assertIsNone(classify(current, [sample(990, scheduler="down*")]))
        self.assertEqual(classify(current, [sample(970, scheduler="down*")]),
                         "SLURM_NODE_UNAVAILABLE")

    def test_controller_not_treated_as_worker(self):
        self.assertIsNone(classify(sample(scheduler="down*"),
                                   [sample(970, scheduler="down*")], "cloud-master"))

    def test_load_requires_ninety_seconds(self):
        current = sample(load1=6)
        self.assertIsNone(classify(current, [sample(970, load1=6)]))
        self.assertEqual(classify(current, [sample(t, load1=6) for t in (970, 940, 910)]),
                         "COMPUTE_OVERLOAD_ANOMALY")

    def test_gap_or_recovered_sample_breaks_continuity(self):
        current = sample(load1=6)
        self.assertIsNone(classify(current, [sample(900, load1=6)]))
        self.assertIsNone(classify(current, [sample(970, load1=1), sample(910, load1=6)]))

    def test_future_history_rejected(self):
        self.assertIsNone(classify(sample(load1=6), [sample(1010, load1=6)]))

    def test_stalled_job_requires_unchanged_progress(self):
        progress = ["42|local-node1|time", "42.batch|0|0|0"]
        args = dict(cpu_used_pct=1, scheduler="alloc", progress=progress)
        history = [sample(t, **args) for t in range(970, 699, -30)]
        self.assertEqual(classify(sample(**args), history), "ZOMBIE_HUNG_JOB")
        changed = dict(args, progress=["42|local-node1|time", "42.batch|1|0|0"])
        self.assertIsNone(classify(sample(**changed), history))

    def test_low_cpu_without_progress_is_not_stall(self):
        args = dict(cpu_used_pct=1, scheduler="alloc", progress=None)
        self.assertIsNone(classify(sample(**args), [sample(t, **args) for t in range(970, 699, -30)]))


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 28, 12, 5, tzinfo=dt.timezone.utc)
        self.updated = self.now - dt.timedelta(minutes=3)
        self.completed = self.now - dt.timedelta(minutes=2)
        self.a = self.make(90)
        self.b = self.make(45)
        self.evidence = dict(queue_clear=True, approvals_clear=True, outcome="SUCCESS",
                             completed=self.completed, samples=[self.a, self.b])

    def make(self, age, node=2, name="local-node1", state="IDLE", slurm="idle"):
        stamp = self.now - dt.timedelta(seconds=age)
        return recovery.Sample(node, name, stamp, stamp, state, slurm)

    def verify(self, **changes):
        return recovery.verify(dict(self.evidence, **changes), 2, "local-node1",
                               self.updated, self.now, "REMEDIATING")

    def test_two_fresh_samples_accept_recovery(self):
        self.assertIsNone(self.verify())

    def test_pending_work_refuses_recovery(self):
        self.assertEqual(self.verify(queue_clear=False), "workflow pending or unknown")

    def test_no_confirmed_action_refuses_recovery(self):
        self.assertEqual(self.verify(outcome="FAILED"), "no confirmed recovery")

    def test_wrong_host_refuses_recovery(self):
        self.assertEqual(self.verify(samples=[self.a, self.make(45, node=3)]), "target mismatch")

    def test_unavailable_worker_refuses_recovery(self):
        self.assertEqual(self.verify(samples=[self.a, self.make(45, slurm="down")]), "worker not idle")

    def test_old_sample_is_rejected(self):
        self.assertEqual(self.verify(samples=[self.make(181), self.b]), "stale or invalid evidence")

    def test_duplicate_samples_do_not_prove_recovery(self):
        self.assertEqual(self.verify(samples=[self.b, self.b]), "repeat verification required")

    def test_investigating_requires_manual_verification(self):
        self.assertEqual(recovery.verify(self.evidence, 2, "local-node1",
                                        self.updated, self.now, "INVESTIGATING"),
                         "manual review required")


class NaturalRecoveryTests(unittest.TestCase):
    def case(self, first, last, node="local-node1", kind="COMPUTE_OVERLOAD_ANOMALY"):
        return dict(first=first, last=last, node=node, kind=kind, value=2)

    def test_independent_fresh_samples(self):
        self.assertTrue(confirmed(self.case(900, 901), self.case(940, 941), 890, 960))

    def test_wrong_node(self):
        self.assertFalse(confirmed(self.case(900, 901), self.case(940, 941, node="local-node2"), 890, 960))

    def test_preincident_and_stale(self):
        self.assertFalse(confirmed(self.case(900, 901), self.case(940, 941), 905, 960))
        self.assertFalse(confirmed(self.case(900, 901), self.case(940, 941), 890, 980))

    def test_repeated_or_too_early(self):
        self.assertFalse(confirmed(self.case(900, 901), self.case(910, 911), 890, 920))


class DiagnosticAdapterTests(unittest.TestCase):
    def diagnose(self, output, description="test"):
        # Emulated provider result; no real API call and no credential.
        def respond(**kwargs):
            if isinstance(output, Exception):
                raise output
            return types.SimpleNamespace(text=output)
        fake = types.SimpleNamespace(Client=lambda **kw: types.SimpleNamespace(
            models=types.SimpleNamespace(generate_content=respond)))
        env = dict(genai=fake, settings=types.SimpleNamespace(gemini_api_key="offline-test"),
                   json=json, re=re, RcaState=dict,
                   ALLOWED_PLAYBOOKS=["clean_tmp_disk.yml", "restart_slurmd.yml",
                                      "cancel_zombie_job.yml", "drain_and_burst_cloud.yml"])
        fn = load_functions("rca_agent.py", {"diagnose_llm"}, env)["diagnose_llm"]
        return fn(dict(node_name="local-node1", description=description, logs="", past_rcas=""))["diagnosis"]

    def payload(self, action="restart_slurmd.yml", confidence=.8):
        return json.dumps(dict(root_cause="test cause", playbook=action, confidence=confidence, risk_level="LOW"))

    def test_supported_output_requires_high_risk_review(self):
        result = self.diagnose(self.payload())
        self.assertEqual(result["playbook"], "restart_slurmd.yml")
        self.assertEqual(result["risk_level"], "HIGH")

    def test_unknown_action_maps_to_manual_review(self):
        self.assertEqual(self.diagnose(self.payload("arbitrary"))["playbook"], "manual_review")

    def test_malformed_and_provider_failure_map_to_manual_review(self):
        for payload in ("not JSON", RuntimeError("mock unavailable")):
            with self.subTest(payload=type(payload).__name__):
                self.assertEqual(self.diagnose(payload)["playbook"], "manual_review")

    def test_invalid_confidence_maps_to_manual_review(self):
        for score in (-1, 1.1, True, "0.8"):
            with self.subTest(score=score):
                self.assertEqual(self.diagnose(self.payload(confidence=score))["playbook"], "manual_review")

    def test_inode_issue_does_not_trigger_tmp_cleanup(self):
        self.assertEqual(self.diagnose(self.payload("clean_tmp_disk.yml"),
                                      "inodes exhausted")["playbook"], "manual_review")


class SourceChecks(unittest.TestCase):
    def test_python_syntax(self):
        paths = list((ROOT / "hpc-backend").rglob("*.py")) + list((ROOT / "hpc-ansible").rglob("*.py"))
        for p in paths:
            if ".venv" in p.parts:
                continue
            with self.subTest(path=str(p.relative_to(ROOT))):
                ast.parse(p.read_text(), filename=str(p))

    def test_document_links(self):
        files = [ROOT / "README.md", ROOT / "SECURITY.md", ROOT / "hpc-dashboard/README.md",
                 ROOT / "examples/README.md", ROOT / "tests/README.md"] + list((ROOT / "docs").glob("*.md"))
        for f in files:
            for link in re.findall(r"\]\(([^)]+)\)", f.read_text()):
                if "://" in link or link.startswith("#"):
                    continue
                with self.subTest(file=f.name, link=link):
                    self.assertTrue((f.parent / link.split("#")[0]).exists())


if __name__ == "__main__":
    unittest.main()
