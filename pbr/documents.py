"""Text-focused manuscript imports and generated print/DOCX editions."""
import io
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape
from typing import Annotated
from pydantic import BaseModel, Field, model_validator
from docx import Document
from docx.shared import Inches, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pymupdf

MAX_UPLOAD = 20 * 1024 * 1024
MAX_TEXT = 2_000_000
CHAPTER = re.compile(r"^\s*chapter\s+(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)
FONT_DIR = Path(__file__).parent / "fonts"

class Layout(BaseModel):
    author: str = Field(default="", max_length=200)
    width: float = Field(default=6, ge=4, le=12)
    height: float = Field(default=9, ge=5, le=16)
    inside: float = Field(default=.75, ge=.25, le=3)
    outside: float = Field(default=.75, ge=.25, le=3)
    top: float = Field(default=.75, ge=.25, le=3)
    bottom: float = Field(default=.75, ge=.25, le=3)
    font_size: float = Field(default=11, ge=9, le=18)
    line_spacing: float = Field(default=1.35, ge=1, le=2)
    mirror: bool = True
    numbers: bool = True
    toc: bool = True
    chapter_break: bool = True

    @model_validator(mode="after")
    def validate_area(self):
        if self.width-self.inside-self.outside < 2 or self.height-self.top-self.bottom < 2:
            raise ValueError("Margins leave too little room for the manuscript.")
        return self

def check_text(text):
    if not text.strip():
        raise ValueError("No readable text was found. Scanned PDFs need OCR before import.")
    if len(text)>MAX_TEXT:
        raise ValueError("Manuscript exceeds the 2 million character limit.")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]",text):
        raise ValueError("The manuscript includes unsupported control characters.")
    return text.replace("\r\n","\n").replace("\r","\n")

def import_text(filename, data):
    if not 0<len(data)<=MAX_UPLOAD:
        raise ValueError("Choose a nonempty file up to 20 MB.")
    ext=Path(filename).suffix.lower()
    warnings=[]
    if ext==".docx":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            members=z.infolist()
            if len(members)>3000 or sum(x.file_size for x in members)>80*1024*1024:
                raise ValueError("The Word document expands beyond the safe import limit.")
            if any(x.flag_bits&1 for x in members):
                raise ValueError("Encrypted Word files cannot be opened.")
            if "word/document.xml" not in z.namelist():
                raise ValueError("Invalid Word document.")
        d=Document(io.BytesIO(data))
        text="\n".join(p.text for p in d.paragraphs)
        warnings.append("Word import is text-focused. Original styling, tables, images and footnotes may not appear in the editor; the original is kept.")
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif ext==".pdf":
        with pymupdf.open(stream=data,filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise ValueError("Password-protected PDFs cannot be opened.")
            if len(pdf)>1000:
                raise ValueError("PDF exceeds the 1,000-page import limit.")
            pieces=[]; size=0
            for page in pdf:
                t=page.get_text(sort=True)
                size+=len(t)
                if size>MAX_TEXT:
                    raise ValueError("Manuscript exceeds the text limit.")
                pieces.append(t)
            text="\n".join(pieces)
        warnings.append("PDF import extracts text; compare line breaks, reading order and page headers against the original. Scans need OCR.")
        mime="application/pdf"
    elif ext==".txt":
        text=data.decode("utf-8-sig")
        mime="text/plain"
    else:
        raise ValueError("Choose a .docx, .pdf or UTF-8 .txt file.")
    return check_text(text),mime,warnings

def chapter_titles(body):
    return [line.strip() for line in body.splitlines() if CHAPTER.match(line)]

def separate_dialogue(body):
    # Deliberately conservative: pairs of quotes wholly within a single line.
    pattern=re.compile(r'“[^”\n]+”|"[^"\n]+"')
    out=[]
    for line in body.split("\n"):
        matches=list(pattern.finditer(line))
        if not matches:
            out.append(line); continue
        i=0
        for m in matches:
            prefix=line[i:m.start()].strip()
            if prefix: out.append(prefix)
            out.append(m.group(0))
            i=m.end()
        suffix=line[i:].strip()
        if suffix: out.append(suffix)
    return "\n".join(out)

def make_pdf(title,body,settings):
    # ReportLab's two-pass TOC records the actual generated chapter page numbers.
    from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak
    from reportlab.platypus.tableofcontents import TableOfContents
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import threading
    with _FONT_LOCK:
        if "PBRSerif" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("PBRSerif",str(FONT_DIR/"DejaVuSerif.ttf")))
            pdfmetrics.registerFont(TTFont("PBRBold",str(FONT_DIR/"DejaVuSerif-Bold.ttf")))
    width,height=settings.width*72,settings.height*72
    inside,outside,top,bottom=[getattr(settings,k)*72 for k in ("inside","outside","top","bottom")]
    fsize=settings.font_size
    base=ParagraphStyle("Body",fontName="PBRSerif",fontSize=fsize,leading=fsize*settings.line_spacing,spaceAfter=fsize*.55,allowWidows=0,allowOrphans=0,splitLongWords=1)
    heading=ParagraphStyle("Chapter",parent=base,fontName="PBRBold",fontSize=fsize+4,leading=(fsize+4)*1.25,spaceBefore=8,spaceAfter=16,keepWithNext=True)
    toc_style=ParagraphStyle("TOCEntry",parent=base,spaceAfter=6,firstLineIndent=0,leftIndent=0,rightIndent=24)
    toc_heading=ParagraphStyle("Contents",parent=heading,fontSize=fsize+6,leading=(fsize+6)*1.3)
    out=io.BytesIO()
    class Book(BaseDocTemplate):
        def afterFlowable(self,flowable):
            if hasattr(flowable,"chapter_title"):
                key=flowable.chapter_key
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(flowable.chapter_title,key,level=0,closed=False)
                self.notify("TOCEntry",(0,escape(flowable.chapter_title),self.page,key))
    book=Book(out,pagesize=(width,height),title=title,author=settings.author)
    def footer(canvas,doc):
        canvas.setTitle(title)
        canvas.setAuthor(settings.author)
        if settings.numbers:
            canvas.setFont("PBRSerif",9)
            canvas.drawCentredString(width/2,bottom/2,str(doc.page))
    def frame(left,right,id):
        return Frame(left,bottom,width-left-right,height-top-bottom,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0,id=id)
    book.addPageTemplates([
        PageTemplate("odd",[frame(inside,outside,"odd")],onPage=footer,autoNextPageTemplate="even" if settings.mirror else "odd"),
        PageTemplate("even",[frame(outside,inside,"even")],onPage=footer,autoNextPageTemplate="odd")
    ])
    story=[]
    if settings.toc and chapter_titles(body):
        toc=TableOfContents()
        toc.levelStyles=[toc_style]
        toc.dotsMinLevel=0
        story.extend([Paragraph("Contents",toc_heading),toc,PageBreak()])
    has_body=False; ch=0
    for line in body.split("\n"):
        # Escaping prevents manuscript text from becoming ReportLab XML markup.
        if not line.strip():
            story.append(Spacer(1,fsize*.45)); continue
        if CHAPTER.match(line):
            if settings.chapter_break and has_body: story.append(PageBreak())
            ch+=1
            p=Paragraph(escape(line.strip()),heading)
            p.chapter_title=line.strip()
            p.chapter_key="chapter-"+str(ch)
            story.append(p)
        else:
            story.append(Paragraph(escape(line).replace("\t","    "),base))
        has_body=True
    book.multiBuild(story,maxPasses=12)
    return out.getvalue()

import threading
_FONT_LOCK=threading.Lock()

def _field(paragraph,code):
    element=OxmlElement("w:fldSimple")
    element.set(qn("w:instr"),code)
    paragraph._p.append(element)

def make_docx(title,body,settings):
    doc=Document()
    doc.core_properties.title=title
    doc.core_properties.author=settings.author
    sec=doc.sections[0]
    for attr,val in [("page_width",settings.width),("page_height",settings.height),("left_margin",settings.inside),("right_margin",settings.outside),("top_margin",settings.top),("bottom_margin",settings.bottom)]:
        setattr(sec,attr,Inches(val))
    if settings.mirror:
        doc.settings.element.append(OxmlElement("w:mirrorMargins"))
    normal=doc.styles["Normal"]
    normal.font.name="Georgia"
    normal.font.size=Pt(settings.font_size)
    normal.paragraph_format.line_spacing=settings.line_spacing
    normal.paragraph_format.space_after=Pt(settings.font_size*.55)
    if settings.numbers:
        sec.footer_distance=Inches(settings.bottom/2)
        p=sec.footer.paragraphs[0]
        p.alignment=1
        _field(p,"PAGE")
    if settings.toc and chapter_titles(body):
        doc.add_heading("Contents",0)
        _field(doc.add_paragraph(),r'TOC \o "1-1" \h')
        doc.add_page_break()
        update=OxmlElement("w:updateFields"); update.set(qn("w:val"),"true")
        doc.settings.element.append(update)
    has_body=False
    for line in body.split("\n"):
        if CHAPTER.match(line):
            p=doc.add_heading(line.strip(),1)
            if settings.chapter_break and has_body:
                p.paragraph_format.page_break_before=True
        else:
            doc.add_paragraph(line)
        has_body=has_body or bool(line.strip())
    out=io.BytesIO(); doc.save(out); return out.getvalue()
