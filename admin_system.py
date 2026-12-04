# admin_system.py
import sqlite3
import time
from contextlib import contextmanager

DB = "users.db"

@contextmanager
def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()

def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY,
            username TEXT,
            tier TEXT DEFAULT 'free',
            banned INTEGER DEFAULT 0,
            premium_until INTEGER DEFAULT 0,
            created INTEGER,
            last_seen INTEGER
        );
        CREATE TABLE IF NOT EXISTS jobs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            job_id TEXT,
            type TEXT,
            target TEXT,
            params TEXT,
            started INTEGER,
            ended INTEGER,
            status TEXT
        );
        """)

def touch(uid, username=None):
    now = int(time.time())
    with db() as c:
        if c.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
            c.execute("UPDATE users SET username=?, last_seen=? WHERE id=?", (username, now, uid))
        else:
            c.execute("INSERT INTO users(id,username,created,last_seen) VALUES(?,?,?,?)", (uid, username, now, now))

def get(uid):
    with db() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        return dict(r) if r else None

def is_admin(uid):
    u = get(uid)
    return bool(u and u["tier"] == "admin")

def is_premium(uid):
    u = get(uid)
    if not u or u["banned"]: return False
    if u["tier"] == "admin": return True
    if u["tier"] != "premium": return False
    if u["premium_until"] == 0: return True
    return u["premium_until"] > int(time.time())

def is_banned(uid):
    u = get(uid)
    return bool(u and u["banned"])

def grant_premium(uid, days=0):
    until = 0 if days == 0 else int(time.time()) + days * 86400
    with db() as c:
        c.execute("UPDATE users SET tier='premium', premium_until=?, banned=0 WHERE id=?", (until, uid))

def revoke_premium(uid):
    with db() as c:
        c.execute("UPDATE users SET tier='free', premium_until=0 WHERE id=?", (uid,))

def ban(uid):
    with db() as c:
        c.execute("UPDATE users SET banned=1 WHERE id=?", (uid,))

def unban(uid):
    with db() as c:
        c.execute("UPDATE users SET banned=0 WHERE id=?", (uid,))

def set_admin(uid):
    with db() as c:
        c.execute("UPDATE users SET tier='admin', banned=0 WHERE id=?", (uid,))

def log_job(uid, jid, jtype, target, params=""):
    with db() as c:
        c.execute("INSERT INTO jobs(user_id,job_id,type,target,params,started,status) VALUES(?,?,?,?,?,?,'running')", (uid, jid, jtype, target, params, int(time.time())))

def end_job(jid, status="done"):
    with db() as c:
        c.execute("UPDATE jobs SET ended=?, status=? WHERE job_id=?", (int(time.time()), status, jid))

def list_users(limit=50):
    with db() as c:
        rows = c.execute("SELECT * FROM users ORDER BY last_seen DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

def stats():
    with db() as c:
        return {
            "users": c.execute("SELECT COUNT(*) c FROM users").fetchone()["c"],
            "premium": c.execute("SELECT COUNT(*) c FROM users WHERE tier='premium'").fetchone()["c"],
            "banned": c.execute("SELECT COUNT(*) c FROM users WHERE banned=1").fetchone()["c"],
            "jobs": c.execute("SELECT COUNT(*) c FROM jobs").fetchone()["c"],
  }
