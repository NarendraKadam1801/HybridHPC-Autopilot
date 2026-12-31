# Setup and safe reproduction

## Scope

The repository is a reviewed source snapshot, not a ready-made production image. Infrastructure and service examples in [examples](../examples/) are newly reconstructed from the project description and intentionally contain placeholders. You must use an isolated lab with authorized access. No real credentials or live enrollment files are included.

## 1. Prepare four Linux systems

The academic cluster used Ubuntu 24.04 on ARM64, 2 vCPUs and 2 GB RAM per declared machine: two AWS instances and two Multipass guests. The controller is not a worker. Verify actual host resources and capacity before configuring Slurm. Use an approved private Tailscale network, unique host names and consistent UID/GID for the execution account. Establish SSH trust and synchronize clocks through Chrony. Generate and distribute the shared MUNGE key only through a protected administrator workflow.

## 2. Scheduler, storage and accounting

Install matching Slurm components on all relevant hosts. Review the [Slurm examples](../examples/slurm/) against the installed package version, hardware, paths and permissions. Configure SlurmDBD and MariaDB using a locally created service account and protected settings. Register the cluster using the appropriate Slurm accounting procedure. Export /hpc_share only to approved workers and review the [NFS examples](../examples/nfs/). Verify the intended mount on each worker before any workload writes to it.

Read-only verification from an authorized controller or worker:
```sh
scontrol ping
sinfo -N -l
squeue
sacct -S today -o JobID,Partition,State,Elapsed,AllocCPUS,MaxRSS
findmnt -T /hpc_share
```
After a separate review, submit a small disposable job to both partitions. Capture identities, output and UTC timestamps. Never use a production job to generate a demonstration failure.

## 3. Monitoring services

Install Node Exporter on each host, the compatible Slurm Exporter and the approval exporter on the controller. Use the [Prometheus target and rule examples](../examples/monitoring/) as starting points. The recorded seven targets comprise four node exporters and one each for Slurm, Alertmanager and approval health. Validate target labels and series required by the application, including scheduler state and NFS probe metrics, with real read-only queries. Configure Grafana, Alloy, Loki and notification receivers privately. The examples do not install these services, supply all project-specific exporters or reproduce the entire deployed rule set.

## 4. Backend

Use Python 3.12 and a dedicated virtual environment. Install from the [direct dependency specification](../hpc-backend/requirements.txt); it is an inferred compatibility range, not an exact historical dependency lock.

```sh
cd hpc-backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Create a dedicated, disposable PostgreSQL 16 database and least-privilege application credentials. Copy the [backend environment template](../examples/backend.env.example) to a private .env file and replace placeholders (never commit it). Inspect the Alembic migration against the intended empty database. Apply it only after verifying the target; do not run a downgrade against live data.

```sh
alembic upgrade head
alembic current
```

The deployed application has controller-specific paths, a home-directory hpc-console helper, private login enrollment, permitted origins and hosts; source files use documentation addresses. Configure those paths and addresses privately in an approved lab. Some dashboard fault-lab routes refer to excluded live-demo utilities, and the application expects deployment-specific job-health/telemetry inputs. They cannot be reliably exercised on a clean checkout. Do not disable authentication, fake a healthy metric or publish demo credentials to make a test pass. The API and worker should remain restricted to the intended network. A real Gemini request is optional for offline tests and requires approved, redacted context and a protected API key.

## 5. Frontend

Use the existing package lock with a compatible Node.js version (Node 24 is used for repository testing).

```sh
cd hpc-dashboard
npm ci
npm run build
```

Review the dashboard/API origin and deployment settings before serving the built assets. The browser makes authenticated calls to the configured API; a successful frontend build does not prove the backend or private session is functioning.

## 6. Verification

From the repository root, run the [offline tests](../tests/README.md). They do not require any production dependency or credentials. To validate backend dependency resolution and OpenAPI route registration without live infrastructure, also use the isolated `python tests/smoke_backend.py` described in the [test guide](../tests/README.md) (from repository root with the backend virtual environment active). After reviewing your lab-specific configuration, verify actual scheduler state, freshness of metrics, storage, authentication and read-only health before trying any approved repair. See [guarded operation guidance](../hpc-ansible/guarded/OPERATIONS.md) and [deployment overview](DEPLOYMENT_AND_OPERATIONS.md). Test administrator review, expiry, refusal and post-action verification separately.

## Reproducibility gaps

The full exported software environment, private enrollment format, lab scripts, service units, original monitoring rules, production backup scripts and real inventory must be supplied by the team for a complete clean deployment. No live actions are performed by the repository CI.
