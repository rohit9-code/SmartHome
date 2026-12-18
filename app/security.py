"""HomeOS authentication, authorization and security audit storage."""
import hashlib
import hmac
import os
import secrets
import threading
import time
from contextlib import contextmanager
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, ConfigDict

SESSION_SECONDS = 8 * 60 * 60
attempts = {}
guard = threading.Lock()

def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return salt + ":" + digest.hex()

def verify(password, stored):
    try:
        salt, _ = stored.split(":")
        return hmac.compare_digest(password_hash(password, salt), stored)
    except (ValueError, TypeError):
        return False

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    password: str = Field(min_length=12, max_length=128)

class NewUser(Credentials):
    role: str = Field(pattern="^(admin|user)$")

class Security:
    def __init__(self, dbconn):
        self.db = dbconn

    def init(self):
        with self.db() as c:
            c.execute("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE COLLATE NOCASE NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1)")
            c.execute("CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires REAL NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS security_audit(id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, outcome INTEGER NOT NULL)")

    def audit(self, actor, action, outcome):
        with self.db() as c:
            c.execute("INSERT INTO security_audit(created_at,actor,action,outcome) VALUES(?,?,?,?)",
                      (time.time(), actor[:64], action[:200], outcome))

    def configured(self):
        with self.db() as c:
            return bool(c.execute("SELECT 1 FROM users LIMIT 1").fetchone())

    def current(self, request):
        token = request.cookies.get("homeos_session", "")
        if not token or len(token)>128: return None
        with self.db() as c:
            row = c.execute("SELECT u.id,u.username,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.enabled=1",
                            (token_hash(token),time.time())).fetchone()
        return dict(row) if row else None

    def session(self, response, user_id, request):
        token = secrets.token_urlsafe(32)
        with self.db() as c:
            c.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
            c.execute("INSERT INTO sessions VALUES(?,?,?)", (token_hash(token),user_id,time.time()+SESSION_SECONDS))
        secure = request.url.scheme == "https" or os.environ.get("HOMEOS_SECURE_COOKIE") == "1"
        response.set_cookie("homeos_session",token,max_age=SESSION_SECONDS,httponly=True,secure=secure,samesite="strict",path="/")

    def setup(self, payload):
        digest = password_hash(payload.password)
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise HTTPException(409,"Setup already completed")
            ident = c.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,'admin')",
                              (payload.username,digest)).lastrowid
        return ident

    def login(self, payload, ip):
        now=time.time()
        with guard:
            recent=[t for t in attempts.get(ip,[]) if now-t<60]
            if len(recent)>=8: raise HTTPException(429,"Too many attempts. Try again in a minute.")
            recent.append(now); attempts[ip]=recent
        with self.db() as c:
            row=c.execute("SELECT * FROM users WHERE username=? AND enabled=1",(payload.username,)).fetchone()
        # Run the same password derivation for unknown users.
        stored=row["password_hash"] if row else "00"*16 + ":" + "00"*64
        if not verify(payload.password,stored) or not row:
            raise HTTPException(401,"Invalid username or password")
        with guard: attempts.pop(ip,None)
        return row["id"]

    def create_user(self, payload):
        import sqlite3
        try:
            with self.db() as c:
                ident=c.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                                (payload.username,password_hash(payload.password),payload.role)).lastrowid
            return {"id":ident}
        except sqlite3.IntegrityError:
            raise HTTPException(409,"Username already exists")

    def users(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("SELECT id,username,role,enabled FROM users ORDER BY id")]

    def revoke(self, request):
        token=request.cookies.get("homeos_session","")
        with self.db() as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?",(token_hash(token),))

    def audit_list(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("SELECT * FROM security_audit ORDER BY id DESC LIMIT 500")]

