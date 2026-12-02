"""uvicorn triage.api:app  ->  POST /triage"""
from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI

from .graph import TriageAgent
from .models import Alarm, TriageResult

app = FastAPI(title="RAG on-call triage agent", version="0.1.0")


@lru_cache(maxsize=1)
def _agent() -> TriageAgent:
    return TriageAgent()


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@app.post("/triage", response_model=TriageResult)
def triage(alarm: Alarm) -> TriageResult:
    return _agent().run(alarm)
