# Team responsibilities and integration handoffs

This is the planned subsystem ownership for the academic project. Each person is accountable for implementation, testing, integration and explanation of their subsystem; actual historical contributions should be supported by team records and commit history.

| Member | Technical ownership | Integration handoff |
|---|---|---|
| Narendra Kadam | AWS EC2, Multipass, Linux, Tailscale, SSH, Chrony, MUNGE, Slurm, NFS, cgroups, scheduling, SlurmDBD integration and infrastructure troubleshooting | Provide working node inventory, scheduler and shared storage to monitoring and application owners |
| Tushar Masane | Prometheus, Node/Slurm Exporters, Grafana, Alloy, Loki, metric freshness and deterministic rules, Alertmanager, database service administration, backup/restore | Provide validated metrics, logs and database services; distinguish service operations from application schema |
| Akanksha Rodge | Ansible, action eligibility, approval policy, expiry, authorized execution, recovery verification, audit and failure handling | Accept bounded diagnosis proposals; expose execution and verification outcomes |
| Aditya Ghodke | Feature selection, Isolation Forest, Gemini, LangGraph, contextual RCA and AI evaluation | Return structured recommendations without authority to execute |
| Falguni Deshmukh | FastAPI, React, PostgreSQL schema, SQLAlchemy, Alembic, authentication, incident persistence, APIs and integration tests | Connect validated evidence, diagnoses, approval, execution and audit records to operator views |

All members participate in end-to-end validation using a disposable test workload and can explain the full project architecture. Names refer to the team, not a claim that each public commit was authored by the named subsystem owner.
