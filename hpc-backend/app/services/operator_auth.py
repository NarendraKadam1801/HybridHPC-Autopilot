"""One-time operator capabilities. Only the administrator terminal issues codes."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import time
from contextlib import closing
from fastapi import HTTPException
from app.models.tables import Admin, ApprovalRequest

STORE = Path.home()/'.local/state/hpc-operator'
ORIGINS = ['http://192.0.2.10:3000','http://localhost:3000','http://127.0.0.1:3000']


def connect():
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if STORE.is_symlink() or STORE.stat().st_uid != os.getuid() or STORE.stat().st_mode & 0o077:
        raise RuntimeError('Private operator directory required')
    con = sqlite3.connect(STORE/'codes.sqlite')
    con.execute('CREATE TABLE IF NOT EXISTS codes(digest TEXT PRIMARY KEY, scope TEXT, admin INTEGER, expires INTEGER)')
    return con


def issue(scope, admin):
    token = secrets.token_urlsafe(32)
    with closing(connect()) as con, con:
        now = int(time.time())
        con.execute('DELETE FROM codes WHERE expires <= ? OR (scope=? AND admin=?)',(now,scope,admin))
        con.execute('INSERT INTO codes VALUES(?,?,?,?)',
                    (hashlib.sha256(token.encode()).hexdigest(), scope, admin, now+180))
    return token


def authenticate(request, db, scope):
    origin=request.headers.get('origin')
    if origin and origin not in ORIGINS:
        raise HTTPException(403,'Untrusted dashboard origin')
    value=request.headers.get('authorization','')
    if not value.startswith('Bearer ') or len(value)!=50:
        raise HTTPException(401,'A one-time administrator code is required')
    digest=hashlib.sha256(value[7:].encode()).hexdigest()
    with closing(connect()) as con, con:
        row=con.execute('DELETE FROM codes WHERE digest=? AND scope=? AND expires>? RETURNING admin',
                        (digest,scope,int(time.time()))).fetchone()
    if not row or not db.query(Admin).filter_by(admin_id=row[0],role='ADMIN').first():
        raise HTTPException(403,'Invalid, expired or previously used code')
    return row[0]


if __name__ == '__main__':
    from app.database import SessionLocal
    from datetime import datetime, timezone
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['approve','reject','scan'])
    parser.add_argument('request_id',type=int,nargs='?')
    args=parser.parse_args()
    if not sys.stdout.isatty() or not sys.stdin.isatty():
        parser.error('Interactive terminal required')
    with SessionLocal() as db:
        admin=db.query(Admin).filter_by(admin_id=1,role='ADMIN').one()
        scope=args.action
        if scope!='scan':
            req=db.query(ApprovalRequest).filter_by(approval_id=args.request_id,approval_status='PENDING').one_or_none()
            if not req or not req.expires_at or req.expires_at<=datetime.now(timezone.utc):
                parser.error('No current pending request')
            print('Incident',req.incident_id,ascii(req.requested_action))
            scope+=f':{req.approval_id}'
        if input(f'Type {scope} to issue a single-use code: ')!=scope:
            parser.error('Cancelled')
        print(issue(scope,admin.admin_id))
