"""Backend recovery policy. All timestamps are timezone-aware UTC datetimes."""
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Sample:
    node_id: int
    node_name: str
    synced: datetime
    observed: datetime
    api_state: str
    slurm_state: str


def reconcile(db, incident_id, now, *, history, record, postgres=True):
    """Use a dedicated DB-API connection. history and record run in this transaction.
    history(cursor, incident_id, node_id) returns authoritative workflow evidence.
    record(cursor, incident_id, evidence, now) persists verification and audit.
    """
    def sql(statement):
        return statement.replace('?', '%s') if postgres else statement

    cur = db.cursor()
    try:
        cur.execute(sql('SELECT i.node_id,n.node_name,i.updated_at,i.status FROM incidents i '
                        'JOIN cluster_nodes n ON i.node_id=n.node_id WHERE i.incident_id=? '
                        "AND i.incident_type='SLURM_NODE_UNAVAILABLE' AND i.resolved_at IS NULL "
                        "AND i.status IN ('INVESTIGATING','REMEDIATING')" +
                        (' FOR UPDATE OF i,n' if postgres else '')), (incident_id,))
        row = cur.fetchone()
        if not row:
            db.rollback()
            return 'ineligible'
        node, name, updated, status = row
        evidence = history(cur, incident_id, node)
        reason = verify(evidence, node, name, updated, now, status)
        if reason:
            db.rollback()
            return reason
        cur.execute(sql("UPDATE incidents SET status='RESOLVED',resolved_at=?,updated_at=? "
                        "WHERE incident_id=? AND updated_at=? AND status=? AND node_id=?"),
                    (now, now, incident_id, updated, status, node))
        if cur.rowcount != 1:
            db.rollback()
            return 'changed'
        if record(cur, incident_id, evidence, now) is not True:
            raise RuntimeError('Verification and audit writes required')
        db.commit()
        return 'resolved'
    except Exception:
        db.rollback()
        raise
    finally:
        cur.close()


def verify(e, node, name, updated, now, status):
    if not e or e.get('queue_clear') is not True or e.get('approvals_clear') is not True:
        return 'workflow pending or unknown'
    if e.get('outcome') not in ('SUCCESS', 'MANUAL_RECOVERY_VERIFIED'):
        return 'no confirmed recovery'
    if status == 'INVESTIGATING' and e['outcome'] != 'MANUAL_RECOVERY_VERIFIED':
        return 'manual review required'
    completed = e.get('completed')
    samples = e.get('samples') or []
    if not completed or not updated or len(samples) < 2:
        return 'insufficient evidence'
    a, b = samples[-2:]
    for s in (a, b):
        if (s.node_id, s.node_name) != (node, name):
            return 'target mismatch'
        if s.api_state != 'IDLE' or s.slurm_state.lower() != 'idle':
            return 'worker not idle'
        for t in (s.synced, s.observed):
            if not t or t <= max(updated, completed) or not timedelta(0) <= now-t <= timedelta(minutes=5):
                return 'stale or invalid evidence'
        if abs(s.synced-s.observed) > timedelta(seconds=45):
            return 'inconsistent sample times'
    if min(b.synced,b.observed)-max(a.synced,a.observed) < timedelta(seconds=30):
        return 'repeat verification required'
    return None
