"""Verify a single owner's paired device against a private Tailscale enrollment record."""
import json,os,stat,time,subprocess,threading
from pathlib import Path
from ipaddress import IPv4Address,IPv4Network
record=Path.home()/'.config/hpc-android.json'
lock=threading.Lock()
cached=(None,0)

def match(data,name,address,device=None):
    if IPv4Address(address) not in IPv4Network('100.64.0.0/10'):return None
    peers=[p for p in data['Peer'].values() if p.get('OS','').lower()=='android' and p.get('HostName')==name and address in p.get('TailscaleIPs',[]) and p.get('Online') and not p.get('Expired')]
    if len(peers)!=1 or not peers[0].get('ID'):return None
    identifier=peers[0]['ID']
    return identifier if device is None or identifier==device else None

def status():
    return json.loads(subprocess.check_output(['/usr/bin/tailscale','status','--json'],timeout=2,stderr=subprocess.DEVNULL))

def allowed(address):
    global cached
    try:
        st=record.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:return False
        info=json.loads(record.read_text())
        if address!=info['address'] or not info['device']:return False
        key=(address,info['device'],info['name'])
        with lock:
            if cached[0]==key and cached[1]>time.monotonic():return True
            if match(status(),info['name'],address,info['device']):
                cached=(key,time.monotonic()+10)
                return True
    except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
        pass
    return False
