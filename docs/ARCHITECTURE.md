# Architecture and data flow

The recorded implementation has four Linux hosts and three compute workers. The cloud controller runs the application, Slurm controller, shared storage, accounting and monitoring services; two local workers share one physical Mac host. The cloud worker is pre-provisioned. There is no redundant control plane.

## Workload path

```mermaid
flowchart LR
    U["User"] --> SB["sbatch"]
    SB --> C["slurmctld"]
    C --> W["slurmd on assigned worker"]
    W --> CG["Linux cgroup / job step"]
    CG --> F[("NFS input and output")]
    C --> A["slurmdbd"]
    A --> M[("MariaDB")]
    M --> SA["sacct / historical accounting"]
```

Scheduler state and application exit status are distinct. Read both the allocation and step records. One serial job does not become distributed merely because multiple CPUs or nodes are reserved.

## Evidence and decision path

```mermaid
flowchart TD
    NE["Node Exporter"] --> PM["Prometheus"]
    SE["Slurm Exporter / sinfo"] --> PM
    AL["Alloy journals"] --> LK["Loki"]
    PM --> VC["Validate identity, timestamps, features"]
    VC --> IF["Isolation Forest score"]
    VC --> RULE["Time-aware detection rules"]
    IF --> DS[("Anomaly observations")]
    RULE --> DS
    RULE --> IN["Supported incident"]
    IN --> CT["Gather context"]
    LK --> CT
    DS --> CT
    CT --> LLM["Gemini diagnosis (LangGraph)"]
    LLM --> AP["Review eligibility / approval"]
    AP --> EX["Restricted operation"]
    EX --> VF["Verify with new evidence"]
    VF --> AUD[("Persistent audit history")]
```

Metrics describe resource behavior, logs provide context, and scheduler/accounting evidence identifies the workload. A stale metric or missing log cannot independently establish recovery. A language-model score is advisory, not a measurement of accuracy.

## Application record relationships

```mermaid
flowchart TD
    N["cluster_nodes"] --> D["anomaly_detections"]
    N --> JN["job_nodes"]
    J["slurm_jobs"] --> JN
    D --> I["incidents"]
    I --> R["rca_reports"]
    I --> P["approval_requests"]
    P --> E["playbook_executions"]
    E --> V["verification_results"]
    I --> A["audit_logs"]
```

This is a conceptual tracing map, not a literal ERD. The deployed [migration](../hpc-backend/alembic/versions/bbb57e428180_baseline_11_tables.py) defines actual keys, constraints and indexes. MariaDB accounting and PostgreSQL application history remain separate.

## Trust and failure boundaries

- The controller is a common point of failure for scheduling, storage and observation; the local guests share a physical host.
- Private networking does not substitute for identity checks, least privilege or verified firewall rules.
- The application records the decision, execution and independent verification separately. An expired or rejected approval cannot initiate a new repair.
- Data sent to an external model must be limited to necessary, redacted incident context.
- Backups on the controller volume do not protect against its loss. Independent encrypted recovery sets and failover testing remain necessary.
