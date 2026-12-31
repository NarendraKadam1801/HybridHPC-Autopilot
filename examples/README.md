# Sanitized configuration examples

The files here are newly constructed examples based on the academic report and the public source. They are **not** exported live settings, infrastructure-as-code automation, or production-ready configs. Do not apply them verbatim. All 192.0.2.x addresses are RFC 5737 documentation placeholders; substitute actual approved private addresses only on the lab.

| Example | Purpose |
|---|---|
| [slurm.conf.example](slurm/slurm.conf.example) | Example node roles, partitions, scheduling and accounting settings |
| [slurmdbd.conf.example](slurm/slurmdbd.conf.example) | Accounting connection placeholders |
| [cgroup.conf.example](slurm/cgroup.conf.example) | Example cgroup constraints; check version and service compatibility |
| [exports.example](nfs/exports.example) | Restricted shared directory example |
| [fstab.example](nfs/fstab.example) | Worker mount example |
| [prometheus.yml.example](monitoring/prometheus.yml.example) | Seven target inventory modeled on the report |
| [rules.yml.example](monitoring/rules.yml.example) | Selected illustrative infrastructure rules |
| [backend.env.example](backend.env.example) | Private backend settings template |

Prometheus rule and target configuration examples do not supply actual exporter binaries or a complete Alloy/Loki/Alertmanager deployment. Receiver credentials are intentionally not supplied. See [setup guide](../docs/SETUP.md). Test configurations against exact installed versions before use.
