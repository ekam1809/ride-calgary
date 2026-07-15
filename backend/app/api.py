"""FastAPI app (production server). Run: uvicorn app.api:app --reload"""
from __future__ import annotations

import os
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import service

app = FastAPI(title="Ride Calgary", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(","),
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _call(fn, *args):
    try:
        return fn(*args)
    except service.BadRequest as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(503, str(e))


@app.get("/api/health")
def health():
    return service.health()


@app.get("/api/route")
def route(origin: str = Query(..., alias="from"), dest: str = Query(..., alias="to"), profile: str = "comfortable"):
    return _call(service.plan, origin, dest, profile)


@app.get("/api/compare")
def compare(origin: str = Query(..., alias="from"), dest: str = Query(..., alias="to"), profile: str = "comfortable"):
    return _call(service.compare, origin, dest, profile)


@app.get("/api/network")
def network(bbox: Optional[str] = None):
    return _call(service.network, bbox)


_dist = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist")
if os.path.isdir(_dist):
    app.mount("/", StaticFiles(directory=_dist, html=True), name="frontend")
