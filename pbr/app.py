"""PBR local development web API. Do not expose this build publicly."""
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path
from urllib.parse import quote
from fastapi import FastAPI, Request, HTTPException, Depends, UploadFile, File
from fastapi.responses import FileResponse, Response, JSONResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .store import make_store, is_hosted, DatabaseUnavailable, accessible, now, SESSION_TTL
from .documents import (Layout, MAX_TEXT, MAX_UPLOAD, check_text, import_text,
                        chapter_titles, separate_dialogue, make_pdf, make_docx, working_page_ends)

from .richtext import Mark, normalize, import_docx_marks, MAX_MARKS
from .reading import ReaderCache, details, page_png
from . import chat

STATIC=Path(__file__).parent / "static"
COOKIE="pbr_session"
SAMPLE="""Chapter 1: The Golden Hour

The library was quiet except for the rain against the windows. “Have you finished your manuscript?” Mina asked. Jules smiled.

“I have. Now comes the hard part.”

Chapter 2: The Finishing Touches

They opened the book and began examining each page. A misplaced comma, a crooked margin, a small detail worth getting right.

“Much better,” said Mina. “Every story deserves a beautiful ending.”
"""

class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)

class Save(BaseModel):
    title: str = Field(min_length=1,max_length=200)
    body: str = Field(min_length=1,max_length=MAX_TEXT)
    settings: Layout
    revision: int = Field(ge=1)
    marks: list[Mark] | None = Field(default=None,max_length=MAX_MARKS)

class WorkingPages(BaseModel):
    body: str = Field(max_length=MAX_TEXT)
    settings: Layout

class Restore(BaseModel):
    revision: int = Field(ge=1)

def content_disposition(name, inline=False):
    name=Path(name.replace("\\","/")).name
    ascii_name=re.sub(r"[^A-Za-z0-9._ -]","_",name)[:150] or "manuscript"
    return ("inline" if inline else "attachment") + f'; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(name,safe="")}'

def project_data(row):
    return {"id":row["id"],"title":row["title"],"body":row["body"],"settings":json.loads(row["settings"]),"revision":row["revision"],"original_name":row["original_name"],"updated":row["updated"],"marks":json.loads(row["marks"])}

def setup_required():
    """Deployable, safe setup screen. No fallback to ephemeral cloud storage."""
    pending = FastAPI(title="PBR setup", docs_url=None, redoc_url=None, openapi_url=None)
    @pending.get("/", response_class=HTMLResponse)
    def setup():
        return HTMLResponse(
            """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PBR | Server setup</title>
            <body><main><h1>PBR Publishing Studio</h1><h2>Server connected. Database setup required.</h2>
            <p>The application is deployed, but private persistent storage is not configured. Editing is disabled to protect your manuscripts.</p>
            <p>The studio administrator must finish the database configuration before anyone signs in.</p></main></body></html>""",
            headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'; base-uri 'none'"})
    @pending.get("/api/health")
    def health():
        return JSONResponse({"status":"database_setup_required"},status_code=503,headers={"Cache-Control":"no-store"})
    @pending.api_route("/api/{path:path}",methods=["GET","POST","PUT","PATCH","DELETE"])
    def disabled(path:str):
        return JSONResponse({"detail":"Private database setup is required."},status_code=503,headers={"Cache-Control":"no-store"})
    return pending

def create_app(directory=None, *, hosted=None):
    hosted = (is_hosted() if directory is None else False) if hosted is None else hosted
    try:
        dbstore=make_store(directory,hosted=hosted)
    except DatabaseUnavailable as exc:
        print("PBR DATABASE SETUP:", str(exc), flush=True)
        return setup_required()
    secure_cookie=hosted or os.getenv("PBR_SECURE_COOKIE","0")=="1"
    upload_max=3*1024*1024 if hosted else MAX_UPLOAD
    request_max=4_000_000 if hosted else MAX_UPLOAD+1024*1024
    app=FastAPI(title="PBR Studio",docs_url=None,redoc_url=None,openapi_url=None)
    app.state.store=dbstore
    reader_cache=ReaderCache();chat_limit=chat.ChatLimit()

    @app.exception_handler(DatabaseUnavailable)
    def unavailable(request, exc):
        return JSONResponse({"detail":"The studio database is unavailable. Please contact the administrator."},status_code=503)

    @app.get("/api/health")
    def health():
        with dbstore.connect() as db:
            db.execute("SELECT 1 FROM users LIMIT 1")
        return {"status":"ready"}

    @app.get("/api/config")
    def config():
        return {"upload_max":upload_max}

    def check_hosted_size(title,body,settings,marks):
        if hosted and len(json.dumps({"title":title,"body":body,"settings":settings,"marks":marks},
                                     ensure_ascii=False).encode("utf-8"))>3_800_000:
            raise HTTPException(413,"This manuscript is too large for the hosted beta. Try a smaller document or the local app.")

    def download_response(data,mime,headers):
        if hosted and len(data)>2_000_000:
            def chunks():
                for offset in range(0,len(data),128*1024):
                    yield data[offset:offset+128*1024]
            return StreamingResponse(chunks(),media_type=mime,headers=headers)
        return Response(data,media_type=mime,headers=headers)

    @app.middleware("http")
    async def protections(request,call_next):
        if request.method in {"POST","PUT","PATCH","DELETE"}:
            length=request.headers.get("content-length")
            if request.headers.get("transfer-encoding") or (length and (not length.isdigit() or int(length)>request_max)):
                return JSONResponse({"detail":"Request exceeds the allowed size."},status_code=413)
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["X-Frame-Options"]="SAMEORIGIN"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-src 'self' blob:; object-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'"
        response.headers["Cache-Control"]="no-store"
        return response

    def user(request:Request):
        result=dbstore.session(request.cookies.get(COOKIE))
        if not result:
            raise HTTPException(401,"Sign in to open your private studio.")
        return result

    def write_user(request:Request,u=Depends(user)):
        candidate=request.headers.get("X-CSRF-Token","")
        if not candidate.isascii() or not hmac.compare_digest(candidate,u["csrf"]):
            raise HTTPException(403,"Your session token is missing. Reload and try again.")
        return u

    @app.get("/")
    def home():
        return FileResponse(STATIC/"index.html")

    @app.post("/api/login")
    def login(data:Login,request:Request):
        if not dbstore.allow_attempt(request.client.host if request.client else "unknown"):
            raise HTTPException(429,"Too many attempts. Wait five minutes before retrying.")
        token=dbstore.sign_in(data.email,data.password)
        if token is None:
            raise HTTPException(401,"Email or password is incorrect.")
        result=dbstore.session(token)
        response=JSONResponse({"email":result["email"],"role":result["role"],"csrf":result["csrf"]})
        response.set_cookie(COOKIE,token,httponly=True,secure=secure_cookie,samesite="strict",max_age=SESSION_TTL,path="/")
        return response

    @app.get("/api/session")
    def session(u=Depends(user)):
        return {k:u[k] for k in ("email","role","csrf")}

    @app.post("/api/logout")
    def logout(request:Request,u=Depends(write_user)):
        dbstore.sign_out(request.cookies.get(COOKIE))
        response=JSONResponse({"ok":True})
        response.delete_cookie(COOKIE,path="/",samesite="strict",secure=secure_cookie,httponly=True)
        return response

    @app.get("/api/projects")
    def projects(u=Depends(user)):
        with dbstore.connect() as db:
            rows=db.execute("""SELECT projects.id,title,original_name,revision,updated,users.email AS owner
                FROM projects JOIN users ON users.id=projects.owner_id
                WHERE owner_id=? OR ?='owner' ORDER BY updated DESC""",(u["id"],u["role"])).fetchall()
        return [dict(row) for row in rows]

    def create_project(u,name,raw,body,mime,warnings,marks=None):
        project_id=secrets.token_hex(16)
        title=Path(name.replace("\\","/")).stem[:200] or "Untitled book"
        check_hosted_size(title,body,Layout().model_dump(),marks or [])
        with dbstore.connect() as db:
            db.execute("INSERT INTO projects (id,owner_id,title,body,settings,original_name,original_mime,original,revision,created,updated,marks) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (project_id,u["id"],title,body,Layout().model_dump_json(),name,mime,raw,1,now(),now(),json.dumps(marks or [])))
        return {"id":project_id,"warnings":warnings}

    @app.post("/api/projects/upload",status_code=201)
    def upload(file:UploadFile=File(...),u=Depends(write_user)):
        name=Path((file.filename or "").replace("\\","/")).name[:240]
        raw=file.file.read(upload_max+1)
        if len(raw)>upload_max:
            raise HTTPException(413,f"Choose a file up to {upload_max//(1024*1024)} MB.")
        try:
            body,mime,warnings=import_text(name,raw)
        except Exception:
            # Keep explicit, safe validation messages below; never disclose server paths.
            try:
                if not name.lower().endswith((".docx",".pdf",".txt")):
                    raise ValueError("Choose a .docx, .pdf or UTF-8 .txt file.")
                if len(raw)>MAX_UPLOAD: raise ValueError("The file is too large (20 MB maximum).")
                if not raw: raise ValueError("The file is empty.")
            except ValueError as exc:
                raise HTTPException(400,str(exc)) from None
            raise HTTPException(400,"Could not import readable text from this file. Check its format or try the original Word document.") from None
        marks=[]
        if name.lower().endswith(".docx"):
            try:
                from docx import Document
                marks=import_docx_marks(Document(io.BytesIO(raw)),body)
                warnings.append("Basic direct bold, italic and underline are preserved where run text matches. Check complex styling against the original.")
            except Exception:
                warnings.append("Could not preserve all inline styles; the original file remains available.")
        return create_project(u,name,raw,body,mime,warnings,marks)

    @app.post("/api/projects/sample",status_code=201)
    def sample(u=Depends(write_user)):
        return create_project(u,"Practice book.txt",SAMPLE.encode(),SAMPLE,"text/plain",[])

    def require_project(db,id,u):
        row=accessible(db,id,u)
        if row is None: raise HTTPException(404,"Book not found.")
        return row

    @app.get("/api/projects/{id}")
    def get(id:str,u=Depends(user)):
        with dbstore.connect() as db:
            return project_data(require_project(db,id,u))

    @app.post("/api/projects/{id}/working-pages")
    def working_pages(id:str,data:WorkingPages,u=Depends(write_user)):
        with dbstore.connect() as db:
            require_project(db,id,u)
        try:
            if data.body and data.body.strip(): check_text(data.body)
            if "\r" in data.body: raise ValueError("Use standard line breaks.")
            return {"ends":working_page_ends(data.body,data.settings)}
        except (ValueError,UnicodeError) as exc:
            raise HTTPException(422,"Could not calculate working pages. Check the manuscript and page layout, or use Full manuscript.") from None

    def backup(db,row):
        db.execute("INSERT INTO revisions (project_id,revision,title,body,settings,saved,marks) VALUES (?,?,?,?,?,?,?)",
            (row["id"],row["revision"],row["title"],row["body"],row["settings"],row["updated"],row["marks"]))
        db.execute("""DELETE FROM revisions WHERE project_id=? AND revision NOT IN
            (SELECT revision FROM revisions WHERE project_id=? ORDER BY revision DESC LIMIT 3)""",(row["id"],row["id"]))

    @app.put("/api/projects/{id}")
    def save(id:str,data:Save,u=Depends(write_user)):
        try: body=check_text(data.body)
        except ValueError as exc: raise HTTPException(422,str(exc)) from None
        title=data.title.strip()
        if not title: raise HTTPException(422,"Enter a book title.")
        settings=data.settings.model_dump_json()
        with dbstore.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=require_project(db,id,u)
            if row["revision"]!=data.revision:
                raise HTTPException(409,"This book was edited elsewhere. Copy your unsaved text before reloading.")
            try:
                if data.marks is None:
                    if body!=row["body"] and json.loads(row["marks"]):
                        raise ValueError("Older editor cannot safely edit a formatted book. Reload the updated app.")
                    marks=row["marks"]
                else:
                    if body!=data.body: raise ValueError("Use standard LF line breaks with inline formatting.")
                    marks=json.dumps(normalize(body,data.marks))
            except ValueError as exc:
                raise HTTPException(422,str(exc)) from None
            check_hosted_size(title,body,json.loads(settings),json.loads(marks))
            if (title,body,settings,marks)!=(row["title"],row["body"],row["settings"],row["marks"]):
                backup(db,row)
                db.execute("UPDATE projects SET title=?,body=?,settings=?,marks=?,revision=revision+1,updated=? WHERE id=?",(title,body,settings,marks,now(),id))
            return project_data(require_project(db,id,u))

    @app.get("/api/projects/{id}/revisions")
    def revisions(id:str,u=Depends(user)):
        with dbstore.connect() as db:
            require_project(db,id,u)
            rows=db.execute("SELECT revision,title,saved FROM revisions WHERE project_id=? ORDER BY revision DESC",(id,)).fetchall()
            return [dict(row) for row in rows]

    @app.post("/api/projects/{id}/restore/{revision}")
    def restore(id:str,revision:int,data:Restore,u=Depends(write_user)):
        with dbstore.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=require_project(db,id,u)
            if row["revision"]!=data.revision:
                raise HTTPException(409,"The book changed elsewhere. Reload before restoring.")
            older=db.execute("SELECT * FROM revisions WHERE project_id=? AND revision=?",(id,revision)).fetchone()
            if older is None: raise HTTPException(404,"Revision not found.")
            backup(db,row)
            db.execute("UPDATE projects SET title=?,body=?,settings=?,marks=?,revision=revision+1,updated=? WHERE id=?",
                       (older["title"],older["body"],older["settings"],older["marks"],now(),id))
            return project_data(require_project(db,id,u))

    @app.get("/api/projects/{id}/original")
    def original(id:str,u=Depends(user)):
        with dbstore.connect() as db:
            row=require_project(db,id,u)
            return download_response(row["original"],mime=row["original_mime"],
                headers={"Content-Disposition":content_disposition(row["original_name"])})

    @app.get("/api/projects/{id}/export/{kind}")
    def export(id:str,kind:str,preview:bool=False,u=Depends(user)):
        with dbstore.connect() as db:
            row=require_project(db,id,u)
            title,body,layout,marks=row["title"],row["body"],Layout.model_validate_json(row["settings"]),json.loads(row["marks"])
        if kind not in {"pdf","docx","txt"}:
            raise HTTPException(404,"Unsupported export format.")
        try:
            if kind=="pdf": data=make_pdf(title,body,layout,marks); mime="application/pdf"
            elif kind=="docx": data=make_docx(title,body,layout,marks); mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            else: data=body.encode("utf-8"); mime="text/plain"
        except Exception:
            raise HTTPException(422,"Could not generate the export. Check the page layout and manuscript text.") from None
        return download_response(data,mime=mime,headers={"Content-Disposition":content_disposition(title+" - formatted."+kind,preview and kind=="pdf")})

    def reading_pdf(id,u,revision=None):
        with dbstore.connect() as db:
            row=require_project(db,id,u)
            rev=row["revision"]
            if revision is not None and rev!=revision:
                raise HTTPException(409,"This book changed. Refresh the reading view.")
            args=(id,rev,row["title"],row["body"],Layout.model_validate_json(row["settings"]),json.loads(row["marks"]))
        try:
            return reader_cache.get(*args),rev
        except Exception:
            raise HTTPException(422,"Could not generate the reading proof. Check layout and text.") from None

    @app.get("/api/projects/{id}/reading")
    def reading(id:str,u=Depends(user)):
        data,rev=reading_pdf(id,u)
        return {**details(data),"revision":rev}

    @app.get("/api/projects/{id}/reading/page/{page}")
    def read_page(id:str,page:int,revision:int,u=Depends(user)):
        if not 1<=page<=10000:raise HTTPException(404,"Page not found.")
        data,_=reading_pdf(id,u,revision)
        try: return Response(page_png(data,page),media_type="image/png")
        except IndexError: raise HTTPException(404,"Page not found.") from None
        except Exception: raise HTTPException(422,"Could not render the proof page.") from None

    @app.get("/api/norbert/status")
    def norbert_status(u=Depends(user)):
        return {"configured":not hosted and bool(chat.configured_model())}

    @app.post("/api/norbert/chat")
    def norbert_chat(data:chat.Question,u=Depends(write_user)):
        model=chat.configured_model()
        if hosted or not model: raise HTTPException(503,"Optional AI chat is not configured on this server.")
        if not chat_limit.allow(u["id"]): raise HTTPException(429,"Please wait before asking another AI question.")
        try: return {"answer":chat.ollama_reply(model,data)}
        except Exception: raise HTTPException(503,"Norbert could not reach the configured local model. Built-in tools still work.") from None

    @app.delete("/api/projects/{id}")
    def delete(id:str,u=Depends(write_user)):
        with dbstore.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            require_project(db,id,u)
            db.execute("DELETE FROM projects WHERE id=?",(id,))
        reader_cache.forget(id)
        return {"ok":True}

    app.mount("/static",StaticFiles(directory=STATIC),name="static")
    return app

app=create_app()
