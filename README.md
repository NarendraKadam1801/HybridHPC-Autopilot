# HybridHPC Autopilot

[![Repository validation](https://github.com/NarendraKadam1801/HybridHPC-Autopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/NarendraKadam1801/HybridHPC-Autopilot/actions/workflows/ci.yml)

**AI-Driven Hybrid Cluster Monitoring and Automated Troubleshooting System**

An academic HPC operations platform developed for the Advanced Certification Course in High Performance Computing – Artificial Intelligence (ACC HPC-AI), C-DAC ACTS, Pune. It connects a small hybrid Slurm cluster to an observability and AI-assisted incident management platform. It is designed to help operators identify failures, decide on a bounded response and verify recovery without granting an AI model unrestricted administrative access.

## Project at a glance

- Four Ubuntu ARM64 hosts: an AWS EC2 controller, an AWS EC2 worker and two local Multipass workers.
- Private connectivity through Tailscale; SSH, Chrony and MUNGE for administration, synchronized time and scheduler identity.
- Slurm resource allocation, local and cloud partitions, Linux cgroups, NFS shared storage and historical accounting.
- Prometheus metrics, Grafana dashboards, Alloy/Loki logs, Alertmanager notifications and a custom React operator dashboard.
- Isolation Forest anomaly scores combined with deterministic, time-aware rules.
- LangGraph and Gemini-based diagnostic recommendations; administrator approval for eligible repair actions, restricted Ansible execution and independent recovery checks.
- PostgreSQL incident and audit records, SlurmDBD/MariaDB accounting and tested local backup restoration.

## Problem statement

A cluster node can be reachable on the network while its scheduler daemon is unavailable. A job can fail on a healthy node because of input, memory or time limits. In a hybrid cluster, remote storage delays and stale monitoring samples further complicate diagnosis. Traditional administration requires correlating several independent tools manually.

HybridHPC Autopilot brings scheduler state, metrics, logs and job history into an evidence-based workflow. A numerical anomaly score does not by itself authorize a repair. Decisions and observed recovery are recorded separately.

## Architecture

```mermaid
flowchart TD
    User["Operator / job submitter"] --> UI["React dashboard / terminal"]
    UI --> API["FastAPI API and authenticated review"]
    UI --> S["Slurm controller + SlurmDBD"]
    subgraph Master["AWS controller (cloud-master)"]
      API --> PG[("PostgreSQL")]
      S --> MA[("MariaDB accounting")]
      S --> NFS["NFS shared storage"]
      M["Prometheus / Alertmanager"]
      L["Loki / Grafana"]
      ML["Rule checks + Isolation Forest"]
      RCA["LangGraph + Gemini diagnosis"]
      M --> ML --> PG
      L --> RCA
      PG --> RCA --> API
      API --> A["Guarded Ansible + verifier"]
    end
    S --> Net["Private Tailscale network"]
    NFS --> Net
    A --> Net
    Net --> CW["AWS compute worker"]
    Net --> L1["Local Multipass worker 1"]
    Net --> L2["Local Multipass worker 2"]
    CW -. metrics and logs .-> M
    L1 -. metrics and logs .-> M
    L2 -. metrics and logs .-> M
    M --> Notify["Slack / Telegram"]
```

The diagram represents the logical deployed design, not independently redundant services. The controller is a shared dependency. See [full architecture and data flow](docs/ARCHITECTURE.md).

| Host | Environment | Role |
|---|---|---|
| cloud-master | AWS EC2 | Controller, monitoring, shared files, accounting, API and data services |
| cloud-worker1 | AWS EC2 | Compute, cloud-burst partition |
| local-node1 | Multipass / local | Compute, local-compute partition |
| local-node2 | Multipass / local | Compute, local-compute partition |

The recorded environment configured 2 vCPUs and 2 GB RAM per host, giving six nominal worker CPU cores. Cloud bursting refers to routing jobs to pre-existing cloud capacity rather than automatically provisioning instances.

## Incident lifecycle

```mermaid
flowchart TD
    O["Collect and validate evidence"] --> D["Evaluate rules; store anomaly score"]
    D --> C{"Supported incident?"}
    C -- No --> O
    C -- Yes --> I["Open case and preserve evidence"]
    I --> R["Gather context and propose diagnosis"]
    R --> E{"Eligible action?"}
    E -- No --> H["Manual review"]
    E -- Yes --> P["Time-limited administrator approval"]
    P --> Q{"Valid approval and safety checks?"}
    Q -- No --> H
    Q -- Yes --> X["Scoped execution"]
    X --> V{"Independent recovery evidence?"}
    V -- No --> H
    V -- Yes --> Z["Close case and retain audit history"]
```

## Technology stack

| Area | Technologies |
|---|---|
| Infrastructure | AWS EC2, Multipass, Ubuntu Linux, Tailscale, WireGuard, OpenSSH, Chrony, MUNGE |
| HPC | Slurm, NFS, cgroups, SlurmDBD, MariaDB |
| Observability | Prometheus, Node Exporter, Slurm Exporter, Grafana, Alloy, Loki, Alertmanager |
| AI | Python, NumPy, scikit-learn Isolation Forest, LangGraph, Google Gemini |
| Automation | Ansible, Bash, systemd |
| Application | FastAPI, SQLAlchemy, Alembic, PostgreSQL, React, Vite, Docker |

## Recorded academic evaluation

These are historical project-report observations from December 27–28, 2026, not measurements rerun by GitHub CI. They refer to different exercises.

| Validation | Recorded result |
|---|---|
| Deterministic incident classification | 42 expected outcomes across 14 constructed patterns and three worker identities |
| Revised diagnostic adapter | 9/10 expected actions on development examples; 5/5 on separate synthetic examples |
| Supervised job failure and corrected retry | 55 seconds including administrator review (not an AI/Ansible repair timing) |
| Application storage restoration | 13 PostgreSQL tables restored and historical job, incident and audit identities compared |
| Scheduler accounting restoration | 31 MariaDB tables and 40 jobs matched by count |
| Job-attempt history | 114 attempts: 77 local, 36 cloud, 1 mixed |

The recorded one-hour NFS lookup p95 was 0.92 ms on the cloud worker and 4,561/4,737 ms on the local workers. The tests show a practical shared-storage latency problem, but not hardware speedup or general field accuracy. See [evaluation notes and limitations](docs/EVALUATION.md).

## Repository layout

| Path | Purpose |
|---|---|
| [hpc-backend/](hpc-backend/) | API, data models, migration, anomaly detection, diagnosis, approval and recovery |
| [hpc-dashboard/](hpc-dashboard/) | React operational dashboard and telemetry presentation |
| [hpc-ansible/](hpc-ansible/) | Health and remediation playbooks; guarded candidates |
| [hpc-console](hpc-console) | Terminal console helper |
| [examples/](examples/) | Sanitized illustrative infrastructure and monitoring examples, not live exports |
| [tests/](tests/) | Offline tests for existing detection, recovery and freshness logic |
| [docs/](docs/) | Architecture, deployment, validation and screenshot checklist |

## Reproduce safely

The public source is a **sanitized deployment snapshot**, not a one-command production installer. Documentation-only addresses and deployment-specific paths must be replaced privately; the live demo utilities and private enrollment are intentionally absent.

1. Read [deployment and operations](docs/DEPLOYMENT_AND_OPERATIONS.md) and [setup guide](docs/SETUP.md).
2. Prepare a disposable four-host lab, private networking, a consistent execution identity, Slurm and NFS using the example configurations as a starting point.
3. Provision PostgreSQL and MariaDB separately, create a protected backend environment file, and review the Alembic migration against an empty test database.
4. Configure monitoring targets, log collection and private authentication. Install dependencies from the documented specifications.
5. Run [offline tests](tests/README.md) before any live integration. Do not run the repair or reset actions on a production system.

```sh
python3 -m unittest discover -s tests -v
node --test tests/freshness.test.mjs
```

These tests use synthetic samples and no live nodes, credentials, network calls or AI provider. The GitHub workflow also validates YAML, builds the frontend and checks backend dependency resolution and fail-closed API access. See [repository CI](.github/workflows/ci.yml).

## Team subsystem responsibilities

The following is the team's planned subsystem ownership for the academic project, not a quantified attribution of every historical commit. See [responsibilities and handoffs](docs/TEAM.md).

| Member | Responsibility |
|---|---|
| Narendra Kadam | HPC infrastructure, cluster administration, Slurm, NFS and networking |
| Tushar Masane | Observability, monitoring, database service reliability and backups |
| Akanksha Rodge | Ansible automation, approval-based remediation and verification |
| Aditya Ghodke | Anomaly intelligence, Isolation Forest, LangGraph and Gemini diagnosis |
| Falguni Deshmukh | Full-stack platform, database schema, authentication and integration |

**Project guide:** Mr. Roshan Gami.

## Screenshots and demo

Actual screenshots of the deployed environment will be included once available and redacted. See the [evidence capture checklist](docs/SCREENSHOTS.md). The diagrams above describe architecture and workflow; they are not screenshots.

## Safety and limitations

The model recommends; the authorization layer decides whether an action may run. The public snapshot does not include deployment credentials, live inventory or unrestricted demo commands. Never publish live database dumps, operator tokens, private addresses or webhook secrets. See [security guidance](SECURITY.md) and the [source snapshot note](docs/PUBLIC_SOURCE_SNAPSHOT.md).

This is an academic prototype. It has not been certified for production security or high availability. The controller is a common failure point, remote NFS performance needs further controlled benchmarking, the synthetic evaluation does not establish real-world diagnostic accuracy, and off-site recovery has not been demonstrated.

## References

- [Slurm workload manager](https://slurm.schedmd.com/documentation.html)
- [Prometheus](https://prometheus.io/docs/introduction/overview/)
- [Grafana Loki](https://grafana.com/docs/loki/latest/)
- [Isolation Forest paper](https://doi.org/10.1109/ICDM.2008.17)
- [scikit-learn IsolationForest](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html)
- [LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview)
- [Ansible documentation](https://docs.ansible.com/)
