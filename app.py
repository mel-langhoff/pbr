"""Vercel's root ASGI entrypoint. Use python -m pbr serve for desktop/local work."""
import os

from fastapi import Depends
from supabase import Client

from db import get_db

os.environ.setdefault("PBR_HOSTED", "1")
from pbr.app import create_app

app = create_app(hosted=True)


@app.get("/items")
def list_items(db: Client = Depends(get_db)):
    return db.table("items").select("*").execute().data