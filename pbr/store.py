"""Private local database. No manuscript is stored in a public/static folder."""
import contextlib
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from pathlib import Path

DEFAULT_DATA = Path(__file__).resolve().parent.parent / "data"
SESSION_TTL = 12 * 60 * 60
SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('owner','editor'))
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 csrf TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id),
 title TEXT NOT NULL, body TEXT NOT NULL, settings TEXT NOT NULL,
 original_name TEXT NOT NULL, original_mime TEXT NOT NULL, original BLOB NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, created INTEGER NOT NULL, updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
 project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
 settings TEXT NOT NULL, saved INTEGER NOT NULL, PRIMARY KEY(project_id,revision)
);
CREATE TABLE IF NOT EXISTS attempts (
 ip TEXT PRIMARY KEY, count INTEGER NOT NULL, window_start INTEGER NOT NULL
);
"""

def now():
    return int(time.time())

def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)
    return salt.hex() + ":" + digest.hex()

def verify_password(password, encoded):
    salt, _ = encoded.split(":")
    return hmac.compare_digest(hash_password(password,bytes.fromhex(salt)), encoded)

def digest_token(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

class DatabaseUnavailable(RuntimeError):
    """Safe database readiness error without secrets or connection details."""

def is_hosted():
    return os.getenv("VERCEL") == "1" or os.getenv("PBR_HOSTED") == "1"

def make_store(directory=None, *, hosted=None):
    if directory is not None:
        return Store(directory)
    hosted = is_hosted() if hosted is None else hosted
    url = (os.getenv("POSTGRES_URL") or os.getenv("PBR_DATABASE_URL") or "").strip()
    if url:
        from .postgres import PostgresStore
        return PostgresStore(url, hosted=hosted)
    if hosted:
        raise DatabaseUnavailable("Persistent cloud storage has not been configured.")
    return Store()

class Store:
    def __init__(self, directory=None):
        self.directory = Path(directory or os.getenv("PBR_DATA_DIR") or DEFAULT_DATA)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = self.directory / "pbr.sqlite3"
        with self.connect() as db:
            db.executescript(SCHEMA)
            # Additive migration preserves all existing manuscripts and history.
            db.execute("BEGIN IMMEDIATE")
            for table in ("projects","revisions"):
                if "marks" not in {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN marks TEXT NOT NULL DEFAULT '[]'")
            db.commit()
            db.execute("PRAGMA journal_mode=WAL")
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    @contextlib.contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def create_user(self, email, password, role="editor"):
        email = email.strip().lower()
        if not email or len(email)>254 or "@" not in email:
            raise ValueError("Enter a valid email address.")
        if not 12 <= len(password) <= 256:
            raise ValueError("Use a password between 12 and 256 characters.")
        if role not in ("owner","editor"):
            raise ValueError("Invalid account role.")
        with self.connect() as db:
            db.execute("INSERT INTO users VALUES (?,?,?,?)",
                       (secrets.token_hex(16),email,hash_password(password),role))

    def allow_attempt(self, ip):
        t=now()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM attempts WHERE ip=?",(ip,)).fetchone()
            if row and t-row["window_start"]<300:
                if row["count"]>=10:
                    return False
                db.execute("UPDATE attempts SET count=count+1 WHERE ip=?",(ip,))
            else:
                db.execute("INSERT INTO attempts VALUES (?,?,?) ON CONFLICT(ip) DO UPDATE SET count=excluded.count,window_start=excluded.window_start",(ip,1,t))
            db.execute("DELETE FROM attempts WHERE window_start<?",(t-3600,))
        return True

    def sign_in(self, email, password):
        with self.connect() as db:
            user = db.execute("SELECT * FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
            # Perform comparable work for unknown users, too.
            stored = user["password"] if user else "00"*16+":"+"00"*32
            if not verify_password(password,stored) or not user:
                return None
            token=secrets.token_urlsafe(32)
            csrf=secrets.token_urlsafe(24)
            db.execute("DELETE FROM sessions WHERE expires<?",(now(),))
            db.execute("INSERT INTO sessions VALUES (?,?,?,?)",
                       (digest_token(token),user["id"],csrf,now()+SESSION_TTL))
            return token

    def session(self, token):
        if not token or len(token)>128 or not token.isascii():
            return None
        with self.connect() as db:
            return db.execute("""SELECT users.id,users.email,users.role,sessions.csrf
                FROM sessions JOIN users ON users.id=sessions.user_id
                WHERE token_hash=? AND expires>?""",(digest_token(token),now())).fetchone()

    def sign_out(self, token):
        if token and token.isascii() and len(token)<=128:
            with self.connect() as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?",(digest_token(token),))

def accessible(db, project_id, user):
    return db.execute("SELECT * FROM projects WHERE id=? AND (owner_id=? OR ?='owner')",
                      (project_id,user["id"],user["role"])).fetchone()
