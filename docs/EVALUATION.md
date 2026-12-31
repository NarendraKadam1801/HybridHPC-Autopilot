# Evaluation and evidence

The academic project report records the following exercises on December 27–28, 2026. This document summarizes the team's historical reported results. The original logs and screenshots are not included in the public snapshot; the new repository tests are separate and do not reproduce these measurements.

| Exercise | Recorded observation | Interpretation |
|---|---|---|
| Rule benchmark | 14 constructed scenarios repeated across three worker identities: 42 expected classifications | Not 42 independent incidents or a field accuracy estimate |
| Diagnostic adapter | Initial development 2/10 expected actions; revised 9/10; separate synthetic examples 5/5 | Small examples, not production performance |
| Supervised retry | Job 119 failed at 12:02:16 UTC; approval at 12:03:10; job 120 exit 0 at 12:03:11 | 55 seconds including review; this particular exercise used direct scheduler evidence, not Gemini or Ansible |
| Freshness | 36 historical backend cases and 20 client assertions | Recorded prior results, separate from current repository CI |
| Backup restoration | 13 PostgreSQL tables, 110 job IDs, 24 incident IDs, 120 audit IDs compared | Isolated restore. Later records belong to a different time window |
| Accounting restore | 31 tables, 40 jobs by count, six controller files by byte comparison | Not a full system replacement test |

## Network and storage

| Worker | Three-ping mean (ms) | One-hour NFS lookup p95 (ms) | Peak of 12 lookups (ms) |
|---|---:|---:|---:|
| cloud-worker1 | 0.37 | 0.92 | 0.66 |
| local-node1 | 299 | 4,561 | 7,600.64 |
| local-node2 | 283 | 4,737 | 13,458.30 |

The ping and p95 results and the short-series maxima come from different measurement windows. They are not directly comparable percentiles. Metadata lookup is not the same as bulk throughput. Geographical latency and storage behavior merit further investigation.

The application held 114 attempts (77 local, 36 cloud and 1 mixed). Mean wait among started local jobs was 409 seconds and among cloud jobs 10 seconds. Different arrival times and workloads prevent interpreting this as a 40.9x hardware speedup.

## Evidence to add

- Record dated and redacted screenshots and corresponding original outputs (see [checklist](SCREENSHOTS.md)).
- For a repeatable benchmark, use identical inputs, CPU count and memory limits, alternate placement order, distinguish queue wait from execution, report sample count, median and tail latency.
- Keep independent model validation, test inputs, actual approvals and post-action observations separate.

## Scope of repository testing

Run the [offline checks](../tests/README.md). They exercise present source functions against fixed synthetic evidence and check syntax and links. They do not require a live cluster and do not represent live integration, security penetration testing, operational availability or AI accuracy.

## Current public-source verification (31 December 2026)

On an isolated checkout, Python 3.12 ran 29 source/policy tests, Node.js ran six freshness tests, 23 playbook/example YAML files parsed, and the locked React/Vite frontend built successfully. The inferred backend direct dependencies resolved in a fresh virtual environment and pip reported no broken requirements. The additional FastAPI smoke test verified missing private enrollment fails closed, generated disposable synthetic enrollment, registered 24 OpenAPI paths and rejected three unauthenticated in-process requests. No cluster service, database, AI provider or repair was invoked.

These are local source and build checks. The GitHub Actions workflow records independent results for the published commits.
