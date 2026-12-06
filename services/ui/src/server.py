import os
from pathlib import Path

import httpx
import streamlit as st
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route


async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


async def ready(_: Request) -> JSONResponse:
    gateway = os.getenv("GATEWAY_URL", "").rstrip("/")
    if not gateway:
        return JSONResponse({"status": "unavailable", "reason": "GATEWAY_URL is missing"}, status_code=503)
    try:
        async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
            reply = await client.get(gateway + "/ready")
            reply.raise_for_status()
    except httpx.HTTPError:
        return JSONResponse({"status": "unavailable", "reason": "Gateway is unavailable"}, status_code=503)
    return JSONResponse({"status": "ready"})


app = st.App(str(Path(__file__).with_name("app.py")), routes=[Route("/health", health), Route("/ready", ready)])
