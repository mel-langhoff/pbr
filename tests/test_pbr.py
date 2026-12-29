import io
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from docx import Document
import pymupdf
from pbr.app import create_app, SAMPLE
from pbr.documents import Layout, make_pdf, make_docx, import_text, separate_dialogue
from pbr.store import Store

class TestStudio(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.app=create_app(self.tmp.name)
        self.clients=[]
        for email,role in [("mel@example.test","owner"),("author@example.test","editor"),("other@example.test","editor")]:
            self.app.state.store.create_user(email,"Not a real passphrase 123",role)
        self.owner=self.login("mel@example.test")
        self.author=self.login("author@example.test")
        self.other=self.login("other@example.test")

    def tearDown(self):
        for c in self.clients:c.close()
        self.tmp.cleanup()

    def login(self,email):
        client=TestClient(self.app);self.clients.append(client)
        response=client.post("/api/login",json={"email":email,"password":"Not a real passphrase 123"})
        self.assertEqual(response.status_code,200,response.text)
        self.assertIn("HttpOnly",response.headers["set-cookie"])
        client.headers["X-CSRF-Token"]=response.json()["csrf"]
        return client

    def sample(self,client):
        r=client.post("/api/projects/sample")
        self.assertEqual(r.status_code,201,r.text)
        return r.json()["id"]

    def test_auth_and_isolation(self):
        public=TestClient(self.app)
        self.assertEqual(public.get("/api/projects").status_code,401)
        self.assertEqual(public.post("/api/projects/sample").status_code,401)
        id=self.sample(self.author)
        self.assertEqual(self.other.get(f"/api/projects/{id}").status_code,404)
        self.assertEqual(self.other.get(f"/api/projects/{id}/original").status_code,404)
        self.assertEqual(self.other.get(f"/api/projects/{id}/export/pdf").status_code,404)
        self.assertEqual(self.other.get("/api/projects").json(),[])
        self.assertEqual(self.owner.get(f"/api/projects/{id}").status_code,200)
        self.assertEqual(self.other.delete(f"/api/projects/{id}").status_code,404)
        self.assertEqual(self.author.post("/api/projects/sample",headers={"X-CSRF-Token":"wrong"}).status_code,403)

    def test_backup_original_conflict_and_export(self):
        id=self.sample(self.author)
        endpoint=f"/api/projects/{id}"
        original=self.author.get(endpoint+"/original").content
        row=self.author.get(endpoint).json()
        for i in range(4):
            data={k:row[k] for k in ("title","body","settings","revision")}
            data["body"]+=f"\nRevision {i}"
            r=self.owner.put(endpoint,json=data)
            self.assertEqual(r.status_code,200,r.text)
            row=r.json()
        self.assertEqual(self.author.get(endpoint+"/original").content,original)
        self.assertEqual(len(self.owner.get(endpoint+"/revisions").json()),3)
        self.assertEqual(self.author.put(endpoint,json={**data,"revision":1}).status_code,409)
        old=self.author.get(endpoint+"/revisions").json()[-1]["revision"]
        r=self.author.post(endpoint+f"/restore/{old}",json={"revision":row["revision"]})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["revision"],row["revision"]+1)
        for kind in ("pdf","docx","txt"):
            r=self.author.get(endpoint+"/export/"+kind)
            self.assertEqual(r.status_code,200,r.text[:300])
            self.assertIn("attachment",r.headers["content-disposition"])
            if kind=="pdf":
                with pymupdf.open(stream=r.content,filetype="pdf") as pdf:
                    self.assertIn("Chapter 1", "".join(p.get_text() for p in pdf))
                    self.assertEqual(pdf[0].rect.width,432)
        self.assertEqual(self.author.delete(endpoint).status_code,200)
        self.assertEqual(self.author.get(endpoint).status_code,404)

    def test_upload_validation(self):
        d=Document();d.add_paragraph("Chapter 1");d.add_paragraph("My book.")
        buf=io.BytesIO();d.save(buf)
        res=self.author.post("/api/projects/upload",files={"file":("Finished.docx",buf.getvalue(),"application/octet-stream")})
        self.assertEqual(res.status_code,201,res.text)
        self.assertTrue(res.json()["warnings"])
        self.assertEqual(self.author.get("/api/projects/"+res.json()["id"]+"/original").content,buf.getvalue())
        for name,data in [("fake.pdf",b"bad"),("macro.docm",b"bad"),("empty.txt",b""),("blank.txt",b"   ")]:
            self.assertEqual(self.author.post("/api/projects/upload",files={"file":(name,data)}).status_code,400)
        self.assertEqual(self.author.post("/api/projects/upload",files={"file":("book.txt",b"Hello!")}).status_code,201)

    def test_logout(self):
        self.assertEqual(self.author.post("/api/logout").status_code,200)
        self.assertEqual(self.author.get("/api/projects").status_code,401)

class TestDocuments(unittest.TestCase):
    def test_pdf_contents_mirror_and_text(self):
        text="Chapter 1: The beginning\n"+("A story about the ocean. "*30+"\n")*25+"Chapter 2: Another page\nThe final words."
        s=Layout(inside=1,outside=.5,top=.8,bottom=1,mirror=True)
        pdf=make_pdf("Una historia",text,s)
        with pymupdf.open(stream=pdf,filetype="pdf") as d:
            self.assertGreater(len(d),3)
            self.assertIn("Contents",d[0].get_text())
            self.assertIn("Chapter 2",d[0].get_text())
            self.assertIn("The final words",d[-1].get_text())
            headings=d.get_toc()
            self.assertEqual(len(headings),2)
            self.assertEqual(headings[0][2],2)
            # Content page 2 is even: left outer margin 0.5in.
            words=[w for w in d[1].get_text("words") if len(w[4])>1]
            self.assertAlmostEqual(min(w[0] for w in words),36,delta=2)
            words=[w for w in d[2].get_text("words") if len(w[4])>1]
            self.assertAlmostEqual(min(w[0] for w in words),72,delta=2)

    def test_word_and_quote_preview(self):
        s=Layout()
        b=make_docx("Book","Chapter 1\nHello <&> world.",s)
        d=Document(io.BytesIO(b))
        self.assertAlmostEqual(d.sections[0].page_width.inches,6)
        self.assertIn("TOC",d._element.xml)
        self.assertIn("PAGE",d.sections[0].footer._element.xml)
        self.assertEqual(separate_dialogue('She said “Hello.” Then left.'),'She said\n“Hello.”\nThen left.')
        self.assertEqual(separate_dialogue('Not a quote: 5" wide.'),'Not a quote: 5" wide.')

if __name__=="__main__":unittest.main()
