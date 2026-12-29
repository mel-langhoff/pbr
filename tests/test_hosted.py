"""Hosted safety checks and optional real PostgreSQL integration tests.

Install pgserver on a supported Linux test machine to run the database suite.
It creates a throwaway local cluster; this never connects to production.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from pbr.app import create_app
from pbr.store import DatabaseUnavailable
from pbr.postgres import PostgresStore
import test_pbr

try:
    import pgserver
except ImportError:
    pgserver = None

class HostedSetup(unittest.TestCase):
    def test_no_cloud_database_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,{
            "PBR_DATABASE_URL":"","PBR_DATA_DIR":str(Path(folder)/"must-not-exist")}), TestClient(create_app(hosted=True)) as client:
            page=client.get("/")
            self.assertEqual(page.status_code,200)
            self.assertIn("Database setup required",page.text)
            self.assertEqual(client.get("/api/health").status_code,503)
            self.assertEqual(client.post("/api/login",json={"email":"fake@example.test","password":"wrong"}).status_code,503)
            self.assertFalse((Path(folder)/"must-not-exist").exists())

    def test_invalid_connection_configuration_fails_closed(self):
        with patch.dict(os.environ, {"PBR_DATABASE_URL":"https://example.test"}):
            self.assertEqual(TestClient(create_app(hosted=True)).get("/api/health").status_code,503)
        with self.assertRaises(DatabaseUnavailable):
            PostgresStore("postgresql://user@localhost/test?sslmode=disable",hosted=True)

    def test_root_entrypoint(self):
        import subprocess, sys
        result=subprocess.run([sys.executable,"-c",
            "from app import app; from fastapi.testclient import TestClient; "
            "c=TestClient(app); assert c.get('/').status_code==200; "
            "assert c.get('/api/health').status_code==503"],
            env={**os.environ,"PBR_DATABASE_URL":"","PBR_HOSTED":"1"},capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

@unittest.skipUnless(pgserver, "Optional pgserver test dependency not installed")
class PostgreSQLStudio(test_pbr.TestStudio):
    @classmethod
    def setUpClass(cls):
        # TCP loopback only: also works in environments that disable AF_UNIX.
        import secrets, socket, subprocess
        cls.cluster=tempfile.TemporaryDirectory()
        base=Path(cls.cluster.name)
        cls.pgdata=base/"data"
        cls.bin=Path(pgserver.__file__).parent/"pginstall"/"bin"
        secret=secrets.token_hex(24)
        password_file=base/"pw"
        password_file.write_text(secret+"\n")
        password_file.chmod(0o600)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            cls.port=sock.getsockname()[1]
        subprocess.run([str(cls.bin/"initdb"),"-D",str(cls.pgdata),"-U","pbrtest",
            "--auth=scram-sha-256","--pwfile",str(password_file),"--no-locale","--encoding=UTF8"],
            check=True,capture_output=True)
        password_file.unlink()
        subprocess.run([str(cls.bin/"pg_ctl"),"-D",str(cls.pgdata),"-l",str(base/"postgres.log"),
            "-o",f"-h 127.0.0.1 -p {cls.port} -c unix_socket_directories=''","-w","start"],
            check=True,capture_output=True)
        cls.base_url=f"postgresql://pbrtest:{secret}@127.0.0.1:{cls.port}"
    
    @classmethod
    def tearDownClass(cls):
        import subprocess
        subprocess.run([str(cls.bin/"pg_ctl"),"-D",str(cls.pgdata),"-m","fast","-w","stop"],capture_output=True)
        cls.cluster.cleanup()

    def setUp(self):
        import psycopg
        import uuid
        main=self.base_url+"/postgres?sslmode=disable"
        dbname="pbr_test_"+uuid.uuid4().hex
        with psycopg.connect(main,autocommit=True) as db:
            db.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(dbname)))
        url=self.base_url+"/"+dbname+"?sslmode=disable"
        self.store=PostgresStore(url)
        self.store.initialize()
        self.store.initialize() # Idempotent schema migration.
        with patch("pbr.app.make_store",return_value=self.store):
            self.app=create_app(hosted=True)
        self.clients=[]
        for email,role in [("mel@example.test","owner"),("author@example.test","editor"),("other@example.test","editor")]:
            self.store.create_user(email,"Not a real passphrase 123",role)
        self.owner=self.login("mel@example.test")
        self.author=self.login("author@example.test")
        self.other=self.login("other@example.test")

    def login(self,email):
        client=TestClient(self.app,base_url="https://testserver");self.clients.append(client)
        r=client.post("/api/login",json={"email":email,"password":"Not a real passphrase 123"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn("Secure",r.headers["set-cookie"])
        self.assertIn("HttpOnly",r.headers["set-cookie"])
        client.headers["X-CSRF-Token"]=r.json()["csrf"]
        return client

    def tearDown(self):
        for client in self.clients:client.close()

    def test_chat_is_optional_authenticated_and_bounded(self):
        # Hosted workers deliberately don't point at the developer's PC.
        with patch.dict(os.environ,{"PBR_OLLAMA_MODEL":"test-local"}):
            self.assertFalse(self.author.get("/api/norbert/status").json()["configured"])
            self.assertEqual(self.author.post("/api/norbert/chat",json={"question":"Hello"}).status_code,503)

    def test_persistence_across_instances_and_private_schema(self):
        project=self.sample(self.author)
        with patch("pbr.app.make_store",return_value=self.store):
            second=create_app(hosted=True)
        with TestClient(second,base_url="https://testserver",cookies=self.author.cookies) as client:
            self.assertEqual(client.get("/api/health").json(),{"status":"ready"})
            self.assertEqual(client.get("/api/projects/"+project).status_code,200)
        with self.store.raw_connect() as db:
            self.assertFalse(db.execute("SELECT EXISTS(SELECT 1 FROM pg_namespace, LATERAL aclexplode(nspacl) WHERE nspname='pbr_private' AND grantee=0 AND privilege_type='USAGE') AS access").fetchone()["access"])
        self.assertEqual(self.owner.get("/api/config").json()["upload_max"],3*1024*1024)

if __name__=="__main__": unittest.main()
