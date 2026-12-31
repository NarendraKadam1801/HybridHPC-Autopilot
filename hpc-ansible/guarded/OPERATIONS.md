# Operational playbook candidates

These are independent replacements based on the handover. Compare them with the controller originals before installation. Keep files/operations.py beside the YAML files in the same relative location. Use the existing head and workers inventory and a trusted controller account. Tested locally with ansible-core 2.21. The command module needs expand_argument_vars support. Use sudo prompting (-K) where required. Only pass trusted operator inputs. A confirmation string is an accident guard, not an authorization mechanism.

## Preview first

Run from this directory. Replace the sample job ID with an actual disposable job. Preview can read metadata and run controller and authentication checks.

```sh
ansible-playbook cancel_zombie_job.yml -e '{"target_job_id":"123"}'
ansible-playbook clean_tmp_disk.yml -K
ansible-playbook restart_slurmd.yml -K -e '{"target_node":"local-node1"}'
ansible-playbook drain_and_burst_cloud.yml -K -e '{"target_node":"local-node1"}'
```

Use JSON extra variables for booleans. Default mode and --check never request changes. Only after independent team approval, pass apply_change true and confirm_target matching the operation and target below. Preserve the preview inputs. No playbook reads approval records or provisions EC2 instances.

| Operation | Confirmation example | Conditions |
|---|---|---|
| Cancel | cancel:123 | Only a specific running or pending acc-hpc job. Confirm owner, name, submission time and ID before applying. Plain scancel must result in CANCELLED. |
| Clean | clean:cloud-worker1 | Default cloud-worker1. Set cleanup_confirm true and candidate_id to one reviewed preview digest. Requires 80% usage. Critical at 95%. |
| Restart | restart:local-node1 | Only DOWN or DOWN+NOT_RESPONDING without jobs or local steps. Confirm no administrative hold and a maintenance window. Requires synchronized time, MUNGE and controller response. slurmd -C probes hardware and does not validate the complete configuration. |
| Drain | drain:local-node1 | Only idle local targets with idle cloud-worker1. An initially DOWN partition additionally needs enable_partition true. Other unavailable states stop the operation. |

## Boundaries and recovery

- Cleanup assumes the unconfirmed hpc-*.tmp naming convention, UID 1005 and an age of at least one day including metadata changes. It skips open descriptors, links and nonregular files. It cannot guarantee no concurrent opens or detect all memory mappings. Quiesce the producer and check recoverability first. Deletion and job cancellation cannot be undone.
- Slurm checks are snapshots. Coordinate scheduling during maintenance. A command timeout or failed post-check can follow a real state change. Reinspect squeue, sinfo and scontrol before retrying. A partition enabled before a later failure may remain UP. Restore its prior state only after checking allocations and approval. Resume a drained worker only after validating its health and confirming the drain reason belongs to this operation.
- Run sh tests/run.sh from the workspace with the Ansible environment active. The wrapper tests substitute a stub and use local connections. The unit tests mock Slurm and service changes. These do not replace a controlled deployment test.
