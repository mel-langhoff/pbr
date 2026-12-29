import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import json
import sqlite3
import os
from fastapi.testclient import TestClient
from docx import Document
import pymupdf
from pbr.app import create_app, SAMPLE
from pbr.documents import Layout, make_pdf, make_docx, import_text, separate_dialogue, working_page_ends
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

    def test_working_pages_private_and_no_mutation(self):
        id=self.sample(self.author);path=f"/api/projects/{id}"
        original=self.author.get(path).json()
        body="Chapter 1\nHello 😀\n\nChapter 2\nGoodbye\n"
        payload={"body":body,"settings":Layout().model_dump()}
        self.assertEqual(self.other.post(path+"/working-pages",json=payload).status_code,404)
        response=self.author.post(path+"/working-pages",json=payload)
        self.assertEqual(response.status_code,200,response.text)
        ends=response.json()["ends"]
        encoded=body.encode("utf-16-le")
        self.assertEqual(ends[-1],len(encoded)//2)
        self.assertEqual(encoded[:2*ends[0]].decode("utf-16-le"),"Chapter 1\nHello 😀\n\n")
        self.assertEqual(original,self.author.get(path).json())
        self.assertEqual(self.author.post(path+"/working-pages",json={"body":"","settings":payload["settings"]}).json(),{"ends":[0]})

    def test_format_roundtrip_reader_and_private_access(self):
        d=Document();p=d.add_paragraph();p.add_run("Hello ").bold=True;p.add_run("world").italic=True;p.add_run("!").underline=True
        buf=io.BytesIO();d.save(buf)
        res=self.author.post("/api/projects/upload",files={"file":("Styled.docx",buf.getvalue(),"application/octet-stream")})
        self.assertEqual(res.status_code,201,res.text);id=res.json()["id"];path=f"/api/projects/{id}"
        row=self.author.get(path).json()
        self.assertEqual(row["body"],"Hello world!")
        self.assertEqual(len(row["marks"]),3)
        self.assertTrue(row["marks"][0]["bold"]);self.assertTrue(row["marks"][1]["italic"])
        self.assertTrue(row["marks"][2]["underline"])
        oldmarks=row["marks"]
        payload={k:row[k] for k in ("title","body","settings","revision","marks")}
        payload["marks"]=[{"start":0,"end":5,"italic":True}]
        save=self.author.put(path,json=payload)
        self.assertEqual(save.status_code,200,save.text)
        saved=save.json()
        self.assertTrue(saved["marks"][0]["italic"])
        self.assertEqual(self.author.put(path,json={**payload,"revision":saved["revision"],"marks":[{"start":0,"end":99,"bold":True}]}).status_code,422)
        restored=self.author.post(path+"/restore/1",json={"revision":saved["revision"]})
        self.assertEqual(restored.status_code,200,restored.text)
        self.assertEqual(restored.json()["marks"],oldmarks)
        r=self.author.get(path+"/export/docx")
        doc=Document(io.BytesIO(r.content))
        self.assertTrue(doc.paragraphs[0].runs[0].bold)
        self.assertTrue(doc.paragraphs[0].runs[1].italic)
        self.assertTrue(doc.paragraphs[0].runs[2].underline)
        meta=self.author.get(path+"/reading")
        self.assertEqual(meta.status_code,200,meta.text)
        rev=meta.json()["revision"]
        page=self.author.get(path+f"/reading/page/1?revision={rev}")
        self.assertEqual(page.status_code,200,page.text[:100] if page.status_code!=200 else "")
        self.assertTrue(page.content.startswith(b"\x89PNG"))
        self.assertEqual(self.other.get(path+"/reading").status_code,404)
        self.assertEqual(self.other.get(path+f"/reading/page/1?revision={rev}").status_code,404)
        self.assertEqual(self.author.get(path+f"/reading/page/1?revision={rev-1}").status_code,409)

    def test_chat_is_optional_authenticated_and_bounded(self):
        with patch.dict(os.environ,{"PBR_OLLAMA_MODEL":""}):
            self.assertEqual(self.author.post("/api/norbert/chat",json={"question":"Hello"}).status_code,503)
        with patch.dict(os.environ,{"PBR_OLLAMA_MODEL":"test-local"}),patch("pbr.chat.ollama_reply",return_value="A safe response.") as call:
            self.assertTrue(self.author.get("/api/norbert/status").json()["configured"])
            r=self.author.post("/api/norbert/chat",json={"question":"How can I edit a book?"})
            self.assertEqual(r.json()["answer"],"A safe response.")
            self.assertEqual(call.call_args.args[0],"test-local")
            self.assertEqual(call.call_args.args[1].question,"How can I edit a book?")
            self.assertEqual(self.author.post("/api/norbert/chat",headers={"X-CSRF-Token":"wrong"},json={"question":"Hi"}).status_code,403)
            self.assertEqual(self.author.post("/api/norbert/chat",json={"question":"x"*1501}).status_code,422)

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

    def test_bold_italic_underline_pdf(self):
        body="Bold Italic Underline"
        marks=[dict(start=0,end=4,bold=True),dict(start=5,end=11,italic=True),dict(start=12,end=21,underline=True)]
        with pymupdf.open(stream=make_pdf("Styled",body,Layout(toc=False,numbers=False),marks),filetype="pdf") as pdf:
            spans=[span for b in pdf[0].get_text("dict")["blocks"] if "lines" in b for line in b["lines"] for span in line["spans"]]
            self.assertTrue(any("Bold" in span["text"] and "Bold" in span["font"] for span in spans))
            self.assertTrue(any("Italic" in span["text"] and "Italic" in span["font"] for span in spans))
            self.assertIn("Underline",pdf[0].get_text())
            self.assertTrue(pdf[0].get_drawings())
    def test_working_pages_round_trip_layout_and_unicode(self):
        body="Chapter 1\n  A long paragraph 😀 "+("word "*500)+"\n\nChapter 2\n"+("Z"*8000)+"\n"
        standard=working_page_ends(body,Layout())
        compact=working_page_ends(body,Layout(width=5,height=6,font_size=16))
        self.assertGreater(len(compact),len(standard))
        for ends in (standard,compact):
            raw=body.encode("utf-16-le");at=0;pieces=[]
            for end in ends:
                self.assertGreater(end,at)
                pieces.append(raw[at*2:end*2].decode("utf-16-le"));at=end
            self.assertEqual("".join(pieces),body)
            self.assertEqual(at,len(raw)//2)

    def test_running_header_footer_pdf_and_word(self):
        body="Chapter 1\nA story.\nChapter 2\nThe end."
        s=Layout(toc=False,header_text="My Book",footer_text="My Author",header_align="left",footer_align="right")
        with pymupdf.open(stream=make_pdf("Book",body,s),filetype="pdf") as pdf:
            self.assertEqual(len(pdf),2)
            for i,page in enumerate(pdf,1):
                text=page.get_text()
                self.assertIn("My Book",text);self.assertIn("My Author",text)
                self.assertIn(str(i),text.splitlines())
        doc=Document(io.BytesIO(make_docx("Book",body,s)))
        self.assertIn("My Book",doc.sections[0].header.paragraphs[0].text)
        self.assertIn("My Author",doc.sections[0].footer.paragraphs[0].text)
        self.assertIn("PAGE",doc.sections[0].footer.paragraphs[0]._element.xml)
        s=Layout(toc=False,header_text="Top",footer_text="Bottom",numbers=False)
        with pymupdf.open(stream=make_pdf("Book","Text",s),filetype="pdf") as pdf:
            self.assertEqual(set(pdf[0].get_text().splitlines()),{"Top","Bottom","Text"})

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
