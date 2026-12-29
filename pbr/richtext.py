"""Small, strict inline-format model. Offsets are UTF-16 code units (browser selections)."""
from bisect import bisect_right
from pydantic import BaseModel, Field

MAX_MARKS = 20000

class Mark(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    bold: bool = False
    italic: bool = False
    underline: bool = False

def length(text):
    return len(text.encode("utf-16-le"))//2

def flags(mark):
    return tuple(bool(mark.get(k)) for k in ("bold","italic","underline"))

def normalize(text, marks):
    raw=text.encode("utf-16-le"); size=len(raw)//2
    if len(marks)>MAX_MARKS: raise ValueError("Too many formatted text runs.")
    clean=[]; previous=0
    def boundary(i):
        if i==0 or i==size: return True
        return not 0xdc00 <= int.from_bytes(raw[i*2:i*2+2],"little") <= 0xdfff
    for mark in marks:
        m=mark.model_dump() if isinstance(mark,Mark) else Mark.model_validate(mark).model_dump()
        a,b=m["start"],m["end"]
        if a<previous or b<=a or b>size or not boundary(a) or not boundary(b):
            raise ValueError("Invalid formatting range. Reload the document or remove the conflicting format.")
        previous=b
        if not any(flags(m)): continue
        if clean and clean[-1]["end"]==a and flags(clean[-1])==flags(m): clean[-1]["end"]=b
        else: clean.append(m)
    return clean

def import_docx_marks(document, body):
    """Only direct bold, italic and underline in ordinary body runs; original retained."""
    marks=[]; at=0
    for i,p in enumerate(document.paragraphs):
        # Hyperlinks and unusual nested objects may not be represented by p.runs.
        if "".join(run.text for run in p.runs)==p.text:
            offset=at
            for run in p.runs:
                end=offset+length(run.text)
                if end>offset and (run.bold or run.italic or run.underline):
                    marks.append(dict(start=offset,end=end,bold=bool(run.bold),italic=bool(run.italic),underline=bool(run.underline)))
                offset=end
        at+=length(p.text)+int(i<len(document.paragraphs)-1)
    if at!=length(body): return []
    return normalize(body,marks)

class Segments:
    """Convert marks once to source-codepoint offsets for Python exporters."""
    def __init__(self,body,marks):
        marks=normalize(body,marks or [])
        self.body=body
        self.marks=[]
        if marks:
            positions={m[k] for m in marks for k in ("start","end")}
            lookup={0:0};offset=0
            for i,char in enumerate(body,1):
                offset+=2 if ord(char)>0xffff else 1
                if offset in positions: lookup[offset]=i
            self.marks=[(lookup[m["start"]],lookup[m["end"]],m) for m in marks]
        self.ends=[b for _,b,_ in self.marks]
    def get(self,start,end):
        pos=start
        for i in range(bisect_right(self.ends,start),len(self.marks)):
            a,b,m=self.marks[i]
            if a>=end: break
            if a>pos: yield self.body[pos:min(a,end)],{}
            x,y=max(pos,a),min(end,b)
            if x<y: yield self.body[x:y],m
            pos=max(pos,y)
        if pos<end: yield self.body[pos:end],{}
