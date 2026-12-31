# Actual screenshot capture checklist

Screenshots are pending from the running academic cluster. Do not substitute artificial dashboard images for evidence. Capture the actual state, record UTC date/time and redact account IDs, private network addresses, login details, access keys, tokens, webhooks, private logs and personal data.

| ID | Evidence |
|---|---|
| S01 | EC2 controller and worker running |
| S02 | Multipass VM inventory |
| S03 | Four Tailscale hosts connected (redacted) |
| S04 | Slurm nodes and partitions |
| S05 | Job submission, queue and accounting |
| S06 | NFS mount and cross-worker disposable-file verification |
| S07 | Prometheus target health |
| S08 | Grafana resource dashboard |
| S09 | Loki query for a relevant system event |
| S10 | Redacted Slack or Telegram incident notification |
| S11 | Database tables and backup/restore verification |
| S12 | Sustained anomaly and relevant metrics |
| S13 | AI diagnosis with supporting evidence |
| S14 | Pending administrator approval |
| S15 | Recorded approved execution |
| S16 | Independent verification or successful controlled retry |
| S17 | Four-host application overview |
| S18 | Job, incident and audit history |

Capture a single controlled, authorized failure-to-recovery sequence in a disposable lab where possible. Do not stop active services or cancel real jobs merely to create a screenshot. The public README should link to the captures only after they exist and have been reviewed.
