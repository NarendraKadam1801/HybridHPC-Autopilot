# Hybrid HPC Autopilot: Deployment and Operations Overview

This document describes the academic four-node hybrid HPC cluster and its monitoring and recovery workflow. It is an overview of the team project, not a claim that one contributor implemented every component.

## Architecture

| Node role | Deployment | Responsibility |
|---|---|---|
| Cloud master | AWS EC2 / Linux | Slurm controller, shared services, monitoring, application and recovery orchestration |
| Cloud worker | AWS EC2 / Linux | Executes scheduled jobs |
| Two local workers | Ubuntu | Execute scheduled jobs on local infrastructure |

Tailscale provides private connectivity between the cloud and local nodes. SSH provides administrative access. MUNGE authenticates Slurm communications; Chrony synchronizes clocks; NFS provides shared job files. Slurm schedules computation across the available workers.

## Monitoring and incident workflow

1. Prometheus collects node and service metrics. Grafana displays dashboards for cluster health.
2. Loki collects system logs, which provide evidence for troubleshooting.
3. The anomaly detector combines Isolation Forest scores with rule-based and scheduler checks. An unusual score alone is not necessarily a confirmed incident.
4. The diagnostic workflow coordinates relevant metrics and logs with LangGraph; Gemini suggests likely causes and remediation.
5. The custom dashboard presents incidents, diagnoses, approvals and recovery status. Eligible automated recovery actions require administrator approval.
6. Ansible runs the selected approved playbook. Verification checks determine whether recovery succeeded, and incident records remain available for review.

PostgreSQL stores incident, anomaly, approval and repair history. Logs remain in Loki. The database is containerized independently of the complete application. Alertmanager supports notification channels.

## Repository components

- `hpc-backend/`: API, models, migrations, detection, diagnosis and recovery.
- `hpc-dashboard/`: web dashboard and frontend build configuration.
- `hpc-ansible/`: cluster health and remediation playbooks.

The live deployment may include newer modules than the repository's initial snapshot. Review, test and publish source changes through a separate branch; do not copy the production home directory or runtime data into Git.

## Deployment checklist

- Provision the four Linux nodes and configure private networking, SSH authorization and time synchronization.
- Configure MUNGE, Slurm and shared NFS; verify the worker nodes can register and run a small test job.
- Configure PostgreSQL using protected environment configuration, and apply the application migrations according to the selected release.
- Configure node exporters, Prometheus, Grafana, Loki and Alertmanager.
- Install backend and frontend dependencies from the release's documented dependency specifications; configure the approved notification and diagnostic providers.
- Review Ansible inventory templates and playbooks for the target environment. Keep live host addresses and credentials out of Git.
- Run a read-only health check and verify a test incident before enabling approved recovery actions.

## Read-only health checks

From an authorized controller session:

```bash
sinfo
squeue
systemctl --failed
systemctl is-active slurmctld munge chrony tailscaled
systemctl is-active hpc-backend hpc-ai-worker hpc-frontend
docker ps
```

Check Prometheus target health, Grafana dashboards, application status and the latest backup verification. On worker nodes, check the status of `slurmd`, MUNGE and time synchronization. Do not execute repair playbooks or reset incident data merely to check health.

## Incident triage runbook

Use these read-only checks when the dashboard reports an incident. Run them only from an authorized shell on the indicated host. Record timestamps in UTC and keep raw output containing addresses, identities or job arguments out of the public repository.

| Symptom | First checks | Interpretation / next step |
|---|---|---|
| Worker unavailable | Controller: `scontrol ping`, `sinfo -N -l`, `scontrol show node <node>` | A reachable controller does not establish worker health. Compare the node state and reason with a fresh worker service check. |
| Job pending | Controller: `squeue -j <job_id>`, `scontrol show job <job_id>` | Inspect the reported pending reason (resources, priority, constraints, etc.) before changing anything. |
| Job failed | Controller: `sacct -j <job_id> -o JobID,State,ExitCode,Elapsed,AllocCPUS,MaxRSS` | Distinguish allocation and step records. A nonzero exit code can be an application failure rather than a failed worker. |
| Worker reachable but not registering | Worker: `systemctl status slurmd munge --no-pager`, `journalctl -u slurmd -n 50 --no-pager` | Compare service and log evidence with Slurm's state. Check clock synchronization and identity before assuming the daemon requires a restart. |
| Shared files missing or slow | Worker: `findmnt -T /hpc_share -o TARGET,SOURCE,FSTYPE,OPTIONS`, `nfsstat -c` | The mount target should be the intended shared directory with an NFS filesystem type, not merely its parent/root filesystem. Client counters are cumulative, so a single snapshot does not measure latency. Compare recent monitoring probes. |
| Time synchronization suspect | All affected hosts: `chronyc tracking`, `chronyc sources -v`, `date -u` | Check synchronization state and offset; a running Chrony service alone does not guarantee clocks agree. |
| Private network degraded | Affected host: `tailscale status`, `tailscale ping <peer>` | Distinguish direct from relayed connectivity and compare recent round-trip measurements. A successful ping does not certify application or NFS health. |
| High CPU, memory or disk usage | Affected host: `uptime`, `free -h`, `top -b -n 1`; compare fresh exporter readings | Compare resource pressure with active Slurm jobs. High utilization while a legitimate workload runs is not automatically a failure. |
| Stale dashboard evidence | Controller: Prometheus target health and sample timestamps; compare scheduler and application timestamps | Missing or old observations must be reported as unknown/stale, not as healthy or zero. |

### From evidence to recovery

1. Identify the node, incident and affected workload; capture the initial observation and its timestamp.
2. Corroborate the condition through an independent source (scheduler, host service, monitoring or logs). Do not treat an old dashboard value as current evidence.
3. Review the diagnosis and proposed action. If an action is eligible, use the application's scoped administrator approval workflow. Never execute arbitrary model-generated shell commands.
4. After an approved execution, check new evidence against the original condition. An Ansible exit status alone is not proof of recovery. If a node recovered on its own, distinguish that from a repair performed by the application.
5. Record the observed result or leave the incident open for manual review. Do not restart a service, drain a node, unmount storage, cancel a job or reset the application simply to obtain a green dashboard.

The checks above are example operator procedures, not newly executed live tests. See [historical evaluation](EVALUATION.md) for the recorded academic results and [setup](SETUP.md) for the lab configuration prerequisites.

## Publication and security

Publish only reviewed source, documentation and sanitized configuration examples. Exclude environment files, private keys, passwords, connection tokens, real inventories, database dumps, logs, backups, generated dependencies and live demo data. Avoid committing secrets even to a temporary branch. If a credential has previously entered public Git history, rotate it and coordinate history cleanup with the repository owner.

## Current limitations and future scope

The project uses a detection-and-diagnosis workflow with administrator-controlled remediation rather than unrestricted autonomous repair. Historical feedback-based model retraining is a future improvement and should be validated against verified normal and abnormal observations before deployment.
