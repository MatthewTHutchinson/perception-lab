"""Local-only API. Serves immutable frames and starts fixed, reviewed workers.

Paths are resolved inside the recording or job directory before serving files.
Browser mutations require our own origin and JSON, so an unrelated website cannot
silently start jobs or register local folders through a form submission.
"""

import io
import json
from pathlib import Path
import numpy as np
from PIL import Image
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from .store import Catalog, DATA, safe_child, timeline
from .jobs import Jobs, BINARY, VISION

app = FastAPI(title="Perception Lab desktop")
catalog = Catalog()
jobs = Jobs(catalog)


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.url.hostname not in ["127.0.0.1", "localhost", "testserver"]:
        return JSONResponse({"detail": "Local access only"}, status_code=403)
    if request.method not in ["GET", "HEAD", "OPTIONS"]:
        origin = request.headers.get("origin")
        if origin and origin not in [str(request.base_url).rstrip("/")]:
            return JSONResponse(
                {"detail": "Cross-origin request rejected"}, status_code=403
            )
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"detail": "JSON required"}, status_code=415)
    return await call_next(request)


@app.exception_handler(ValueError)
async def bad_input(request, error):
    return JSONResponse({"detail": str(error)}, status_code=400)


@app.get("/api/library")
def library():
    return dict(
        runs=catalog.listing(),
        errors=catalog.errors,
        jobs=list(jobs.records.values()),
        workers=dict(openvins=BINARY.is_file(), vision=VISION.is_file()),
    )


class Import(BaseModel):
    path: str


@app.post("/api/import")
def import_run(body: Import):
    r = catalog.add(body.path)
    return {k: v for k, v in r.items() if k != "frames"}


@app.post("/api/refresh")
def refresh():
    catalog.refresh()
    return library()


@app.get("/api/runs/{rid}")
def run(rid: str):
    r = catalog.get(rid)
    return dict(meta={k: v for k, v in r.items() if k != "frames"}, frames=timeline(r))


@app.get("/api/runs/{rid}/frames/{index}/{kind}")
def frame(rid: str, index: int, kind: str):
    record = catalog.get(rid)
    if not 0 <= index < record["count"]:
        raise HTTPException(404)
    r = record["frames"][index]
    if kind == "image":
        return FileResponse(safe_child(record["path"], r["image"]))
    if kind not in ["depth", "neural"] or kind not in r:
        raise HTTPException(404, "This frame has no depth map")
    shape = r[kind + "_shape"]
    values = np.fromfile(safe_child(record["path"], r[kind]), dtype="<f4").reshape(
        shape
    )
    valid = np.isfinite(values)
    if kind == "depth":
        brightness = 1 - values / 4
        valid &= values > 0
    else:
        lo, hi = np.percentile(values[valid], [2, 98]) if valid.any() else (0, 1)
        brightness = (values - lo) / max(float(hi - lo), 1e-6)
    pixels = np.uint8(np.clip(np.where(valid, brightness, 0), 0, 1) * 255)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, format="PNG")
    return Response(stream.getvalue(), media_type="image/png")


class JobRequest(BaseModel):
    run: str
    kind: str
    start: int = 0
    stop: int
    stride: int = 1
    calibration: str = ""


@app.post("/api/jobs")
def create_job(body: JobRequest):
    record = catalog.get(body.run)
    return jobs.create(record, body.model_dump())


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in jobs.records:
        raise HTTPException(404)
    return dict(job=jobs.records[jid], **jobs.results(jid))


@app.post("/api/jobs/{jid}/cancel")
def cancel(jid: str):
    jobs.cancel(jid)
    return {"ok": True}


@app.get("/api/jobs/{jid}/assets/{name}")
def artifact(jid: str, name: str):
    if jid not in jobs.records:
        raise HTTPException(404)
    # Files are named by workers; clients cannot select arbitrary filesystem paths.
    base = jobs.root / jid
    if name in ["worker.log", "trajectory.csv", "job.json"]:
        path = base / name
    else:
        path = safe_child(base / "visual", name)
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


web = Path(__file__).resolve().parents[3] / "desktop/web/dist"
if web.exists():
    app.mount("/", StaticFiles(directory=web, html=True), name="web")
