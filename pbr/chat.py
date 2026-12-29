"""Optional advisory chat to Ollama on the same host, never arbitrary URLs."""
import os
import json
from collections import deque
from threading import Lock
import time
import httpx
from pydantic import BaseModel, Field
from typing import Literal

class Exchange(BaseModel):
    role: Literal["user","assistant"]
    content: str = Field(min_length=1,max_length=2000)

class Question(BaseModel):
    question: str = Field(min_length=1,max_length=1500)
    history: list[Exchange] = Field(default_factory=list,max_length=8)

SYSTEM="""You are Norbert, the friendly, concise publishing assistant in PBR.
PBR helps authors finish manuscripts. Explain tools clearly and professionally.
You are advisory, not an autonomous editor. Never claim you changed a manuscript,
saw manuscript contents, ran a tool, checked a file, or accessed private data.
You only know the typed chat messages. Do not request account secrets or whole books.
For editing suggest the user review and confirm changes in the app. If uncertain,
say so. PBR supports working pages, rich inline emphasis, chapter navigation,
print-proof reader, basic grammar checks, scoped find/replace, reviewed bulk edits,
header/footer, PDF/Word/TXT export and three previous revisions. Working pages
are estimates. Answer in plain text. Keep answers reasonably short."""

def configured_model():
    return os.getenv("PBR_OLLAMA_MODEL","").strip()[:128]

class ChatLimit:
    def __init__(self):
        self.times={};self.lock=Lock()
    def allow(self,user):
        t=time.monotonic()
        with self.lock:
            for key,values in list(self.times.items()):
                if not values or values[-1]<t-60: self.times.pop(key,None)
            q=self.times.setdefault(user,deque())
            while q and q[0]<t-60:q.popleft()
            if len(q)>=8:return False
            q.append(t);return True

def ollama_reply(model, question):
    messages=[{"role":"system","content":SYSTEM}]
    messages.extend(x.model_dump() for x in question.history)
    messages.append({"role":"user","content":question.question})
    payload={"model":model,"messages":messages,"stream":False,"options":{"num_predict":450,"temperature":.35}}
    with httpx.Client(timeout=httpx.Timeout(75,connect=3),trust_env=False) as client:
        with client.stream("POST","http://127.0.0.1:11434/api/chat",json=payload) as response:
            response.raise_for_status()
            data=bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data)>256000:raise ValueError("Chat response is too large.")
    answer=json.loads(data)["message"]["content"]
    if not isinstance(answer,str) or not answer.strip():
        raise ValueError("No response.")
    return answer.strip()[:4500]
