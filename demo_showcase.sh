#!/bin/bash
set -e

echo "=================================================================="
echo "   HybridHPC Autopilot — Live Presentation Chaos & Demo Runner"
echo "=================================================================="
echo "Open Dashboard: http://100.111.65.96:3000"
echo ""

# Pause background worker briefly so we control the exact presentation pacing
echo 'HybridHPC2026!' | sudo -S systemctl stop hpc-ai-worker

echo "[STAGE 1 / T+0s] Injecting LOW-RISK Fault (Slurm Daemon Drop on cloud-worker1)..."
ssh -n acc-hpc@cloud-worker1 "echo 'HybridHPC2026!' | sudo -S systemctl stop slurmd"
sleep 8
echo "  -> Triggering AI Diagnostic Cycle (Watch LOW-RISK Auto-Heal execute automatically)..."
curl -s -X POST http://127.0.0.1:8000/api/v1/ai/run-cycle | python3 -c 'import sys,json; d=json.load(sys.stdin); print("  -> New Incidents:", len(d["new_incidents"]), "| Auto-Remediated:", len(d["auto_remediations"]))'

echo ""
echo "Waiting 15 seconds so panel can observe Stage 1 auto-recovery on the dashboard..."
sleep 15

echo "[STAGE 2 / T+23s] Injecting HIGH-RISK Fault #1 (Cloud Worker Thermal / Memory Overload)..."
echo 'HybridHPC2026!' | sudo -S docker exec -i hpc-postgres psql -U hpc_user -d hybrid_hpc_db -c "
INSERT INTO incidents (node_id, incident_type, severity, status, source, description)
SELECT node_id, 'MEMORY_PRESSURE_OOM_RISK', 'HIGH', 'OPEN', 'ML_ENGINE',
       'Sustained 94.2% physical RAM utilization and cgroup OOM pressure on cloud-worker1 during multi-node MPI batch execution.'
FROM cluster_nodes WHERE node_name = 'cloud-worker1';
" > /dev/null
curl -s -X POST http://127.0.0.1:8000/api/v1/ai/run-cycle > /dev/null
echo "  -> HIGH-RISK Card #1 pushed to Remediation Authorization Queue!"

echo ""
echo "Waiting 12 seconds before injecting second HIGH-RISK scenario..."
sleep 12

echo "[STAGE 3 / T+35s] Injecting HIGH-RISK Fault #2 (Compute Partition Load Saturation)..."
echo 'HybridHPC2026!' | sudo -S docker exec -i hpc-postgres psql -U hpc_user -d hybrid_hpc_db -c "
INSERT INTO incidents (node_id, incident_type, severity, status, source, description)
SELECT node_id, 'COMPUTE_OVERLOAD_ANOMALY', 'HIGH', 'OPEN', 'ML_ENGINE',
       'Isolation Forest anomaly score -0.24: Runaway kernel load spike (load1=6.80) detected on primary compute node.'
FROM cluster_nodes WHERE node_name = 'cloud-worker1';
" > /dev/null
curl -s -X POST http://127.0.0.1:8000/api/v1/ai/run-cycle > /dev/null
echo "  -> HIGH-RISK Card #2 pushed to Remediation Authorization Queue!"

# Resume background daemon
echo 'HybridHPC2026!' | sudo -S systemctl start hpc-ai-worker

echo ""
echo "=================================================================="
echo "   DEMO READY ON DASHBOARD (http://100.111.65.96:3000)"
echo "   1. Point out Stage 1 auto-remediated SUCCESS row in Audit Log"
echo "   2. Click [Approve & Execute] on High-Risk Card #1"
echo "   3. Click [Dismiss] on High-Risk Card #2"
echo "=================================================================="
