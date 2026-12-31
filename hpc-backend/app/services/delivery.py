"""Only read local aggregate delivery counters. Never request receiver settings."""
import re
import httpx

def counters(body):
    result={}
    for channel in ('slack','telegram'):
        row={}
        for key,metric in [('attempts','notifications_total'),('failed','notifications_failed_total'),('request_errors','notification_requests_failed_total')]:
            values=re.findall(r'^alertmanager_'+metric+r'\{integration="'+channel+r'"[^}]*\}\s+([\d.eE+]+)',body,re.M)
            if not values:return None
            row[key]=sum(int(float(v)) for v in values)
        result[channel]=row
    return result

def read():
    try:
        r=httpx.get('http://127.0.0.1:9093/metrics',timeout=2,trust_env=False)
        return counters(r.raise_for_status().text)
    except (httpx.HTTPError,ValueError,OverflowError):
        return None

def submit(client,body,sleep=None):
    import time
    wait=sleep or time.sleep
    for i in range(3):
        try:
            r=client.post('http://127.0.0.1:9093/api/v2/alerts',json=[body],timeout=2)
            r.raise_for_status()
            return
        except httpx.HTTPStatusError as exc:
            if i==2 or (exc.response.status_code<500 and exc.response.status_code not in (408,429)):raise
        except httpx.TransportError:
            if i==2:raise
        wait(2**i)
