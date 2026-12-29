"""Short-lived, bounded in-memory cache for private print-proof page images."""
from collections import OrderedDict
from threading import RLock
import pymupdf
from .documents import make_pdf

class ReaderCache:
    def __init__(self,limit=3,max_bytes=40*1024*1024):
        self.limit=limit;self.max_bytes=max_bytes
        self._entries=OrderedDict();self._lock=RLock()
    def get(self,id,rev,title,body,settings,marks):
        key=(id,rev)
        with self._lock:
            data=self._entries.get(key)
            if data is not None:
                self._entries.move_to_end(key)
                return data
        data=make_pdf(title,body,settings,marks)
        if len(data)<=self.max_bytes:
            with self._lock:
                self._entries[key]=data
                self._entries.move_to_end(key)
                while len(self._entries)>self.limit or sum(map(len,self._entries.values()))>self.max_bytes:
                    self._entries.popitem(last=False)
        return data
    def forget(self,id):
        with self._lock:
            for key in list(self._entries):
                if key[0]==id: del self._entries[key]

def details(data):
    with pymupdf.open(stream=data,filetype="pdf") as pdf:
        return {"count":len(pdf),"toc":[{"title":x[1],"page":x[2]} for x in pdf.get_toc() if x[2]>0]}

def page_png(data,page):
    with pymupdf.open(stream=data,filetype="pdf") as pdf:
        if not 1<=page<=len(pdf): raise IndexError("Page not found.")
        p=pdf[page-1];zoom=min(1.6,1500/max(p.rect.width,p.rect.height))
        return p.get_pixmap(matrix=pymupdf.Matrix(zoom,zoom),alpha=False).tobytes("png")
