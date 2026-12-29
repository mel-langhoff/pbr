"""Vercel's root ASGI entrypoint. Use python -m pbr serve for desktop/local work."""
import os
os.environ.setdefault("PBR_HOSTED", "1")
from pbr.app import create_app
app = create_app(hosted=True)
