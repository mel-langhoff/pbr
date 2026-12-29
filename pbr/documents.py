"""Text-focused manuscript imports and generated print/DOCX editions."""
import io
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape
from typing import Annotated, Literal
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
    header_text: str = Field(default="", max_length=160)
    footer_text: str = Field(default="", max_length=160)
    header_align: Literal["left","center","right"] = "center"
    footer_align: Literal["left","center","right"] = "center"

    @model_validator(mode="after")
    def validate_area(self):
        if self.width-self.inside-self.outside < 2 or self.height-self.top-self.bottom < 2:
            raise ValueError("Margins leave too little room for the manuscript.")
        if any(re.search(r"[\x00-\x1f\ud800-\udfff]", t) for t in (self.header_text,self.footer_text)):
            raise ValueError("Header and footer must be single lines of text.")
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

def make_pdf(title,body,settings,marks=None):
    # ReportLab's two-pass TOC records the actual generated chapter page numbers.
    from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak
    from reportlab.platypus.tableofcontents import TableOfContents
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    _register_print_fonts()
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
    def running_text(canvas,text,left,right,y,align):
        if not text: return
        available=max(1,right-left)
        natural=pdfmetrics.stringWidth(text,"PBRSerif",9)
        scaled=min(9,9*available/max(1,natural))
        canvas.setFont("PBRSerif",scaled)
        if align=="left": canvas.drawString(left,y,text)
        elif align=="right": canvas.drawRightString(right,y,text)
        else: canvas.drawCentredString((left+right)/2,y,text)
    def footer(canvas,doc):
        canvas.setTitle(title)
        canvas.setAuthor(settings.author)
        left=outside if settings.mirror and doc.page%2==0 else inside
        right=width-(inside if settings.mirror and doc.page%2==0 else outside)
        header=settings.header_text.strip()
        foot=settings.footer_text.strip()
        running_text(canvas,header,left,right,height-top/2-3,settings.header_align)
        y=bottom/2-3
        if settings.numbers and foot:
            number=str(doc.page)
            canvas.setFont("PBRSerif",9)
            reserve=pdfmetrics.stringWidth(number,"PBRSerif",9)+12
            if settings.footer_align=="right":
                canvas.drawString(left,y,number)
                running_text(canvas,foot,left+reserve,right,y,"right")
            else:
                canvas.drawRightString(right,y,number)
                running_text(canvas,foot,left,right-reserve,y,settings.footer_align)
        else:
            running_text(canvas,foot,left,right,y,settings.footer_align)
            if settings.numbers:
                canvas.setFont("PBRSerif",9)
                canvas.drawCentredString(width/2,y,str(doc.page))
    def frame(left,right,id):
        return Frame(left,bottom,width-left-right,height-top-bottom,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0,id=id)
    book.addPageTemplates([
        PageTemplate("odd",[frame(inside,outside,"odd")],onPage=footer,autoNextPageTemplate="even" if settings.mirror else "odd"),
        PageTemplate("even",[frame(outside,inside,"even")],onPage=footer,autoNextPageTemplate="odd")
    ])
    from .richtext import Segments
    segments=Segments(body,marks)
    def markup(a,b):
        result=[]
        for text,mark in segments.get(a,b):
            value=escape(text).replace("\t","    ")
            for flag,tag in (("bold","b"),("italic","i"),("underline","u")):
                if mark.get(flag): value=f"<{tag}>{value}</{tag}>"
            result.append(value)
        return "".join(result)
    story=[]
    if settings.toc and chapter_titles(body):
        toc=TableOfContents()
        toc.levelStyles=[toc_style]
        toc.dotsMinLevel=0
        story.extend([Paragraph("Contents",toc_heading),toc,PageBreak()])
    has_body=False; ch=0; offset=0
    for line in body.split("\n"):
        start=offset; end=start+len(line); offset=end+1
        # Escaping prevents manuscript text from becoming ReportLab XML markup.
        if not line.strip():
            story.append(Spacer(1,fsize*.45)); continue
        if CHAPTER.match(line):
            if settings.chapter_break and has_body: story.append(PageBreak())
            ch+=1
            p=Paragraph(markup(start+len(line)-len(line.lstrip()),start+len(line.rstrip())),heading)
            p.chapter_title=line.strip()
            p.chapter_key="chapter-"+str(ch)
            story.append(p)
        else:
            story.append(Paragraph(markup(start,end),base))
        has_body=True
    book.multiBuild(story,maxPasses=12)
    return out.getvalue()

import threading
_FONT_LOCK=threading.Lock()

def _register_print_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    with _FONT_LOCK:
        if "PBRSerif" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("PBRSerif",str(FONT_DIR/"DejaVuSerif.ttf")))
        if "PBRBold" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("PBRBold",str(FONT_DIR/"DejaVuSerif-Bold.ttf")))
        for name,file in (("PBRItalic","DejaVuSerif-Italic.ttf"),("PBRBoldItalic","DejaVuSerif-BoldItalic.ttf")):
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name,str(FONT_DIR/file)))
        pdfmetrics.registerFontFamily("PBRSerif",normal="PBRSerif",bold="PBRBold",italic="PBRItalic",boldItalic="PBRBoldItalic")
        pdfmetrics.registerFontFamily("PBRBold",normal="PBRBold",bold="PBRBold",italic="PBRBoldItalic",boldItalic="PBRBoldItalic")

def working_page_ends(body, settings):
    """Layout-aware working pages; exact UTF-16 source offsets, not PDF page numbers.

    Preserve every character, including line endings, blanks and long unbroken
    words. Pages start with manuscript text, excluding generated front matter.
    """
    from functools import lru_cache
    from reportlab.pdfbase import pdfmetrics
    _register_print_fonts()
    width=(settings.width-settings.inside-settings.outside)*72
    height=(settings.height-settings.top-settings.bottom)*72
    size=settings.font_size
    @lru_cache(maxsize=8192)
    def advance(ch, bold):
        return pdfmetrics.stringWidth("    " if ch=="\t" else ch,
                                      "PBRBold" if bold else "PBRSerif",size+4 if bold else size)
    def wrapped(text, bold):
        if not text: return
        pos=0
        while pos<len(text):
            i=pos; used=0; last_space=pos
            while i<len(text):
                w=advance(text[i],bold)
                if i>pos and used+w>width:
                    break
                used+=w;i+=1
                if text[i-1].isspace(): last_space=i
            end=last_space if i<len(text) and last_space>pos else i
            if end<=pos: end=pos+1
            yield pos,end
            pos=end
    ends=[]; page_start=0; used=0; has_body=False; offset=0
    def new_page(at):
        nonlocal page_start,used
        if at>page_start:
            ends.append(at)
            if len(ends)>=10000: raise ValueError("This layout exceeds 10,000 working pages. Try a larger page or smaller font.")
            page_start=at
        used=0
    def place(start, cost):
        nonlocal used
        if used+cost>height and start>page_start: new_page(start)
        used+=cost
    # split only on LF, just like the export renderer.
    lines=body.split("\n")
    for n,line in enumerate(lines):
        has_newline=n<len(lines)-1
        end=offset+len(line)+int(has_newline)
        if not line.strip():
            if end>offset: place(offset,size*.45)
        else:
            heading=bool(CHAPTER.match(line))
            if heading and has_body and settings.chapter_break and offset>page_start:
                new_page(offset)
            leading=(size+4)*1.25 if heading else size*settings.line_spacing
            for start,stop in wrapped(line,heading):
                cost=leading
                if heading and start==0: cost+=8
                if stop==len(line): cost+=16 if heading else size*.55
                place(offset+start,cost)
            has_body=True
        offset=end
    if not ends or ends[-1]!=len(body): ends.append(len(body))
    # JavaScript textarea/slice offsets count UTF-16 code units, not code points.
    result=[]; prev=0; total=0
    for end in ends:
        total+=len(body[prev:end].encode("utf-16-le"))//2
        result.append(total);prev=end
    return result


def _field(paragraph,code):
    element=OxmlElement("w:fldSimple")
    element.set(qn("w:instr"),code)
    paragraph._p.append(element)

def make_docx(title,body,settings,marks=None):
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
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    alignments={"left":WD_ALIGN_PARAGRAPH.LEFT,"center":WD_ALIGN_PARAGRAPH.CENTER,"right":WD_ALIGN_PARAGRAPH.RIGHT}
    sec.header_distance=Inches(max(.05,settings.top/2-.08))
    sec.footer_distance=Inches(max(.05,settings.bottom/2-.08))
    span=settings.width-settings.inside-settings.outside
    header=settings.header_text.strip(); footer=settings.footer_text.strip()
    def format_running(p):
        p.paragraph_format.space_after=Pt(0)
        p.paragraph_format.space_before=Pt(0)
        p.paragraph_format.line_spacing=1
        p.style=doc.styles["Normal"]
    if header:
        p=sec.header.paragraphs[0];format_running(p)
        p.alignment=alignments[settings.header_align]
        p.add_run(header).font.size=Pt(9)
    if footer or settings.numbers:
        p=sec.footer.paragraphs[0];format_running(p)
        if footer and settings.numbers:
            p.alignment=WD_ALIGN_PARAGRAPH.LEFT
            stops=p.paragraph_format.tab_stops
            stops.add_tab_stop(Inches(span),WD_TAB_ALIGNMENT.RIGHT)
            if settings.footer_align=="right":
                _field(p,"PAGE");p.add_run("\t"+footer).font.size=Pt(9)
            else:
                if settings.footer_align=="center":
                    stops.add_tab_stop(Inches(span/2),WD_TAB_ALIGNMENT.CENTER)
                    p.add_run("\t").font.size=Pt(9)
                p.add_run(footer+"\t").font.size=Pt(9);_field(p,"PAGE")
        else:
            p.alignment=alignments[settings.footer_align] if footer else WD_ALIGN_PARAGRAPH.CENTER
            if footer: p.add_run(footer).font.size=Pt(9)
            if settings.numbers: _field(p,"PAGE")
    if settings.toc and chapter_titles(body):
        doc.add_heading("Contents",0)
        _field(doc.add_paragraph(),r'TOC \o "1-1" \h')
        doc.add_page_break()
        update=OxmlElement("w:updateFields"); update.set(qn("w:val"),"true")
        doc.settings.element.append(update)
    from .richtext import Segments
    segments=Segments(body,marks)
    has_body=False;offset=0
    for line in body.split("\n"):
        start=offset;end=start+len(line);offset=end+1
        is_heading=bool(CHAPTER.match(line))
        if is_heading:
            p=doc.add_paragraph(style="Heading 1")
            if settings.chapter_break and has_body: p.paragraph_format.page_break_before=True
        else:
            p=doc.add_paragraph()
        for value,mark in segments.get(start,end):
            run=p.add_run(value)
            if mark.get("bold"): run.bold=True
            if mark.get("italic"): run.italic=True
            if mark.get("underline"): run.underline=True
        has_body=has_body or bool(line.strip())
    out=io.BytesIO(); doc.save(out); return out.getvalue()
