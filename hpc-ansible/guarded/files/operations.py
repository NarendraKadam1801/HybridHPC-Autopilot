"""Worker and controller checks for the documented four-node inventory."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import time

WORKERS = ('cloud-worker1', 'local-node1', 'local-node2')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    return subprocess.run(args, check=True, timeout=15, text=True,
                          stdout=subprocess.PIPE).stdout.strip()


def wait_for(check):
    for _ in range(15):
        if check():
            return
        time.sleep(2)
    raise RuntimeError('Post-check timed out. Inspect state before retrying.')


def field(record, key):
    values = re.findall(r'(?:^|\s)' + key + r'=([^\s]+)', record)
    require(len(values) == 1, 'Missing or ambiguous field ' + key)
    return values[0]


def controller():
    require(' is UP' in run('scontrol', 'ping'), 'Controller unavailable')


def cancel(job, apply):
    require(isinstance(job, str) and re.fullmatch('[1-9][0-9]{0,9}', job), 'Invalid job ID')
    controller()

    def inspect():
        row = run('squeue', '-h', '-j', job, '-o', '%i|%u|%T|%V|%j')
        fields = row.split('|')
        require(len(fields) == 5 and fields[:2] == [job, 'acc-hpc']
                and fields[2] in ('PENDING', 'RUNNING'), 'Job missing, foreign or ineligible')
        return row

    row = inspect()
    if apply:
        require(row == inspect(), 'Job changed')
        run('scancel', job)

        def cancelled():
            record = run('scontrol', 'show', 'job', job, '-o')
            return (field(record, 'JobId') == job and field(record, 'JobState') == 'CANCELLED'
                    and job not in run('squeue', '-h', '-u', 'acc-hpc', '-o', '%i').splitlines())
        wait_for(cancelled)
    return {'job': row, 'cancelled': apply}


def node(name):
    require(name in WORKERS, 'Unknown worker')
    record = run('scontrol', 'show', 'node', name, '-o')
    require(field(record, 'NodeName') == name, 'Unexpected node')
    return field(record, 'State')


def empty(name):
    require(not run('squeue', '-h', '-w', name, '-o', '%i'), 'Worker has jobs')


def restart(name, apply):
    controller()
    require(run('timedatectl', 'show', '-p', 'NTPSynchronized', '--value') == 'yes',
            'Clock not synchronized')
    require(run('systemctl', 'is-active', 'munge') == 'active', 'MUNGE inactive')
    token = subprocess.check_output(['munge', '-n'], timeout=5)
    subprocess.run(['unmunge'], input=token, stdout=subprocess.DEVNULL, check=True, timeout=5)
    require(Path('/etc/slurm/slurm.conf').is_file(), 'Missing slurm.conf')
    require('CPUs=' in run('slurmd', '-C'), 'Hardware probe failed')
    state = node(name)
    if apply:
        require(state in ('DOWN', 'DOWN+NOT_RESPONDING'), 'Unsafe worker state')
        empty(name)
        steps = run('ps', '-eo', 'comm=,args=').splitlines()
        require(not any(s.split()[0] == 'slurmstepd' and s.split()[-1] != 'infinity'
                        for s in steps if s.strip()), 'Local steps active')
        require(node(name) == state, 'Worker changed')
        run('systemctl', 'restart', 'slurmd')
        wait_for(lambda: node(name) == 'IDLE')
        require(run('systemctl', 'is-active', 'slurmd') == 'active', 'Service inactive')
    return {'before': state, 'restarted': apply}


def drain(name, apply, enable):
    require(name in ('local-node1', 'local-node2'), 'Only local workers may drain')
    controller()

    def partition():
        row = run('scontrol', 'show', 'partition', 'cloud-burst', '-o')
        require(field(row, 'PartitionName') == 'cloud-burst' and
                field(row, 'Nodes') == 'cloud-worker1', 'Unexpected cloud membership')
        return field(row, 'State')

    def capacity():
        require(node('cloud-worker1') == 'IDLE', 'No idle cloud destination')
        require(node(name) == 'IDLE', 'Target not idle')
        empty(name)

    before = partition()
    capacity()
    if apply:
        if before != 'UP':
            require(before == 'DOWN' and enable is True, 'Separate partition approval required')
            run('scontrol', 'update', 'PartitionName=cloud-burst', 'State=UP')
        require(partition() == 'UP', 'Partition unavailable')
        capacity()
        run('scontrol', 'update', 'NodeName='+name, 'State=DRAIN', 'Reason=Approved_HPC_maintenance')
        require('DRAIN' in node(name).split('+') and partition() == 'UP'
                and node('cloud-worker1') == 'IDLE', 'Verify drain and capacity manually')
    return {'partition_before': before, 'drained': apply}


def pressure(root):
    usage = shutil.disk_usage(root)
    return 100 * usage.used / (usage.used + usage.free)


def candidates(root):
    active = set()
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            for fd in (proc/'fd').iterdir():
                try:
                    info = fd.stat()
                    active.add((info.st_dev, info.st_ino))
                except FileNotFoundError:
                    continue
        except FileNotFoundError:
            continue
    result = {}
    for path in root.glob('hpc-*.tmp'):
        if not re.fullmatch(r'hpc-[A-Za-z0-9_-]+\.tmp', path.name):
            continue
        info = path.lstat()
        if (stat.S_ISREG(info.st_mode) and info.st_uid == 1005 and info.st_nlink == 1
                and time.time()-max(info.st_atime, info.st_mtime, info.st_ctime) >= 86400
                and (info.st_dev, info.st_ino) not in active):
            identity = [path.name, info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size]
            result[hashlib.sha256(json.dumps(identity).encode()).hexdigest()] = path.name
    return result


def clean(root, apply, approved):
    require(root.is_dir() and not root.is_symlink() and root.stat().st_mode & stat.S_ISVTX,
            'Expected sticky temporary directory')
    before = pressure(root)
    found = candidates(root)
    if apply:
        require(before >= 80 and approved in found, 'Low pressure or candidate not approved')
        require(candidates(root).get(approved) == found[approved], 'Candidate changed')
        path = root/found[approved]
        os.setgroups([])
        os.setgid(1005)
        os.setuid(1005)
        path.unlink()
        require(not os.path.lexists(path), 'File still present')
    return {'used_pct': before, 'level': 'critical' if before >= 95 else 'warning' if before >= 80 else 'normal',
            'preview': found, 'removed': found.get(approved) if apply else None, 'after_pct': pressure(root)}


def main(data):
    action, target = data['action'], data['target']
    expected = 'cloud-master' if action in ('cancel','drain') else target
    require(socket.gethostname().split('.')[0] == expected, 'Unexpected execution host')
    if action != 'cancel':
        require(target in WORKERS, 'Unknown target')
    apply = data['apply'] is True
    if apply:
        require(data['confirmation'] == action + ':' + target, 'Target confirmation required')
        print('Starting approved', action, target, flush=True, file=sys.stderr)
    if action == 'cancel':
        return cancel(target, apply)
    if action == 'restart':
        return restart(target, apply)
    if action == 'drain':
        return drain(target, apply, data['enable'])
    require(action == 'clean' and (not apply or data['cleanup_confirm'] is True), 'Cleanup not confirmed')
    return clean(Path('/tmp'), apply, data['candidate'])


if __name__ == '__main__':
    print(json.dumps(main(json.load(sys.stdin))))
