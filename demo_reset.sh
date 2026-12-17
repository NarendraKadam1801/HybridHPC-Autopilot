#!/bin/bash
echo 'HybridHPC2026!' | sudo -S docker exec -i hpc-postgres psql -U hpc_user -d hybrid_hpc_db -c "
DELETE FROM verification_results WHERE execution_id IN (SELECT execution_id FROM playbook_executions WHERE incident_id >= 5);
DELETE FROM playbook_executions WHERE incident_id >= 5;
DELETE FROM rca_reports WHERE incident_id >= 5;
DELETE FROM approval_requests WHERE incident_id >= 5;
DELETE FROM incidents WHERE incident_id >= 5;
" > /dev/null
echo 'HybridHPC2026!' | sudo -S scontrol update NodeName=cloud-worker1,local-node1,local-node2 State=RESUME 2>/dev/null || true
curl -s -X POST http://127.0.0.1:8000/api/v1/sync/nodes > /dev/null
echo "Dashboard reset to clean baseline (0 Pending Approvals). Current cluster state:"
sinfo
