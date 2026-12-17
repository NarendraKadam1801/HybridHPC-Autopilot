import time
from app.database import SessionLocal
from app.services.anomaly_worker import run_anomaly_scan
from app.services.rca_agent import process_open_incidents

def main():
    print("Starting Hybrid HPC Two-Stage AI Worker (30s interval)...", flush=True)
    while True:
        db = SessionLocal()
        try:
            new_incs = run_anomaly_scan(db)
            rcas = process_open_incidents(db)
            if new_incs or rcas:
                print(f"[AI CYCLE] new_incidents={len(new_incs)} diagnosed_rcas={len(rcas)}", flush=True)
        except Exception as exc:
            print(f"[AI WORKER ERROR] {exc}", flush=True)
        finally:
            db.close()
        time.sleep(30)

if __name__ == "__main__":
    main()
