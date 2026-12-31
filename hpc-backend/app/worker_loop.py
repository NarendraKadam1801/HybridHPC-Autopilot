import time
from app.database import SessionLocal
from app.services.anomaly_worker import run_anomaly_scan
from app.services.rca_agent import process_open_incidents

from app.services.verifier import poll
from app.services.incident_delivery import dispatch
from app.services.lifecycle import reconcile

def main():
    print("Starting Hybrid HPC Two-Stage AI Worker (30s interval)...", flush=True)
    previous = {}
    evidence = {}
    while True:
        db = SessionLocal()
        try:
            previous = poll(db, previous)
        except Exception as exc:
            previous = {}
            db.rollback()
            print("[Verification held]",type(exc).__name__,flush=True)
        try:
            evidence = reconcile(db,evidence)
        except Exception as exc:
            evidence = {}
            db.rollback()
            print("[Lifecycle held]",type(exc).__name__,flush=True)
        try:
            new_incs = run_anomaly_scan(db)
            rcas = process_open_incidents(db)
            if new_incs or rcas:
                print(f"[AI CYCLE] new_incidents={len(new_incs)} diagnosed_rcas={len(rcas)}", flush=True)
        except Exception as exc:
            print(f"[AI WORKER ERROR] {exc}", flush=True)
        finally:
            db.close()
        try:
            with SessionLocal() as outbox:
                dispatch(outbox)
        except Exception as exc:
            print("[Notification held]",type(exc).__name__,flush=True)
        time.sleep(30)

if __name__ == "__main__":
    main()
