"""FastAPI backend powering both local Web UI and edelweissstore.com deployment."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from edelweiss_dan import __version__
from edelweiss_dan.core.audio_engine import find_ffmpeg
from edelweiss_dan.core.cover import process_cover_image
from edelweiss_dan.core.merger import merge_dan_course, plan_dan_course
from edelweiss_dan.core.osu_writer import sanitize_filename
from edelweiss_dan.models import MergeConfig, TrackInput
from edelweiss_dan.parsers.archive import inspect_archive

STATIC_DIR = Path(__file__).resolve().parent / "static"
WORK_ROOT = Path(os.environ.get("EDELWEISS_WORK_DIR") or (Path(tempfile.gettempdir()) / "edelweiss_dan_sessions"))
MAX_UPLOAD_MB = float(os.environ.get("EDELWEISS_MAX_UPLOAD_MB", "250"))
MAX_UPLOAD_BYTES = int(MAX_UPLOAD_MB * 1024 * 1024)
SESSION_TTL_SEC = int(os.environ.get("EDELWEISS_SESSION_TTL_SEC", "7200"))

_ID_RE = re.compile(r"^[a-f0-9]{16,36}$")

app = FastAPI(
    title="Edelweiss 4K Dan Merger API",
    version=__version__,
    description="0ms sample-exact 4K rhythm game Dan course auto-merger.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _cleanup_expired_sessions() -> None:
    if not WORK_ROOT.exists():
        return
    now = time.time()
    for child in WORK_ROOT.iterdir():
        if not child.is_dir():
            continue
        try:
            mtime = child.stat().st_mtime
            if now - mtime > SESSION_TTL_SEC:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            continue


def _session_dir(sid: str, create: bool = False) -> Path:
    if not _ID_RE.match(sid):
        raise HTTPException(status_code=400, detail="Invalid session ID.")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    path = WORK_ROOT / sid
    if create:
        path.mkdir(parents=True, exist_ok=True)
    elif not path.is_dir():
        raise HTTPException(status_code=404, detail="Session expired or not found. Please reload and re-upload.")
    # Touch directory mtime to keep active session alive
    try:
        os.utime(path, None)
    except OSError:
        pass
    return path


async def _save_upload(upload: UploadFile, dest: Path, max_bytes: int = MAX_UPLOAD_BYTES) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    chunk_size = 1024 * 1024
    with dest.open("wb") as fh:
        while True:
            chunk = await upload.read(chunk_size)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                fh.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"File exceeds maximum allowed size ({MAX_UPLOAD_MB:.0f} MB).",
                )
            fh.write(chunk)
    return written


class TrackPayload(BaseModel):
    track_id: str
    chart_entry: str | None = None
    label: str | None = None
    cut_start_ms: int | None = None
    cut_end_ms: int | None = None
    fade_in_ms: int | None = None
    fade_out_ms: int | None = None
    wind_after_ms: int | None = None
    audio_offset_ms: int = 0


class MergePayload(BaseModel):
    tracks: list[TrackPayload] = Field(..., min_length=1)
    mode: Literal["gap", "manual"] = "gap"
    gap_sec: float = Field(5.0, ge=0.0, le=30.0)
    max_intro_sec: float = Field(3.0, ge=0.0, le=60.0)
    keep_intro_sec: float = Field(2.0, ge=0.0, le=30.0)
    keep_outro_sec: float = Field(2.0, ge=0.0, le=30.0)
    fade_in_sec: float = Field(1.5, ge=0.0, le=10.0)
    fade_out_sec: float = Field(1.5, ge=0.0, le=10.0)
    wind_enabled: bool = True
    wind_overlap_sec: float = Field(0.7, ge=0.0, le=3.0)
    wind_gain_db: float = Field(-6.0, ge=-30.0, le=6.0)
    base_bpm: float | None = Field(None, gt=0.0, le=2000.0)
    preserve_original_sv: bool = True
    cover_desaturate: float = Field(0.0, ge=0.0, le=1.0)
    cover_brightness: float = Field(1.0, ge=0.15, le=1.8)
    title: str = "Edelweiss 4K Dan Course"
    artist: str = "Various Artists"
    creator: str = "Edelweiss"
    version: str = "4K Dan (Marathon)"
    source: str = ""
    tags: str = "4k dan marathon edelweiss"
    od: float = Field(8.0, ge=0.0, le=10.0)
    hp: float = Field(8.0, ge=0.0, le=10.0)
    audio_format: Literal["mp3", "ogg"] = "mp3"
    audio_bitrate_kbps: int = Field(192, ge=96, le=320)
    normalize_loudness: bool = True
    target_lufs: float = Field(-12.0, ge=-24.0, le=-6.0)
    include_breaks: bool = False
    allow_errors: bool = False


def _find_session_file(directory: Path, prefix: str) -> Path | None:
    if not directory.is_dir():
        return None
    for p in directory.iterdir():
        if p.is_file() and p.stem == prefix:
            return p
    return None


def _build_merge_config(sdir: Path, payload: MergePayload) -> MergeConfig:
    tracks_dir = sdir / "tracks"
    track_inputs: list[TrackInput] = []
    for t in payload.tracks:
        if not _ID_RE.match(t.track_id):
            raise HTTPException(status_code=400, detail=f"Invalid track_id: {t.track_id}")
        archive_path = _find_session_file(tracks_dir, t.track_id)
        if archive_path is None:
            raise HTTPException(status_code=404, detail=f"Uploaded track '{t.track_id}' not found in session.")
        track_inputs.append(
            TrackInput(
                archive_path=archive_path,
                chart_entry=t.chart_entry,
                label=t.label,
                cut_start_ms=t.cut_start_ms,
                cut_end_ms=t.cut_end_ms,
                fade_in_ms=t.fade_in_ms,
                fade_out_ms=t.fade_out_ms,
                wind_after_ms=t.wind_after_ms,
                audio_offset_ms=t.audio_offset_ms,
            )
        )

    wind_path = _find_session_file(sdir / "wind", "custom_wind")
    cover_path = _find_session_file(sdir / "cover", "custom_cover")

    return MergeConfig(
        tracks=track_inputs,
        mode=payload.mode,
        gap_sec=payload.gap_sec,
        max_intro_sec=payload.max_intro_sec,
        keep_intro_sec=payload.keep_intro_sec,
        keep_outro_sec=payload.keep_outro_sec,
        fade_in_sec=payload.fade_in_sec,
        fade_out_sec=payload.fade_out_sec,
        wind_enabled=payload.wind_enabled,
        wind_path=wind_path,
        wind_overlap_sec=payload.wind_overlap_sec,
        wind_gain_db=payload.wind_gain_db,
        base_bpm=payload.base_bpm,
        preserve_original_sv=payload.preserve_original_sv,
        cover_path=cover_path,
        cover_desaturate=payload.cover_desaturate,
        cover_brightness=payload.cover_brightness,
        title=payload.title.strip() or "Edelweiss 4K Dan Course",
        artist=payload.artist.strip() or "Various Artists",
        creator=payload.creator.strip() or "Edelweiss",
        version=payload.version.strip() or "4K Dan (Marathon)",
        source=payload.source.strip(),
        tags=payload.tags.strip(),
        od=payload.od,
        hp=payload.hp,
        audio_format=payload.audio_format,
        audio_bitrate_kbps=payload.audio_bitrate_kbps,
        normalize_loudness=payload.normalize_loudness,
        target_lufs=payload.target_lufs,
        include_breaks=payload.include_breaks,
    )


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/favicon.svg")
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/health")
def health() -> dict:
    try:
        ffmpeg_bin = find_ffmpeg()
        ffmpeg_ok = True
    except RuntimeError as exc:
        ffmpeg_bin = str(exc)
        ffmpeg_ok = False
    return {
        "status": "ok" if ffmpeg_ok else "degraded",
        "version": __version__,
        "ffmpeg_available": ffmpeg_ok,
        "ffmpeg_binary": Path(ffmpeg_bin).name if ffmpeg_ok else ffmpeg_bin,
        "max_upload_mb": MAX_UPLOAD_MB,
    }


@app.post("/api/sessions")
def create_session() -> dict:
    _cleanup_expired_sessions()
    sid = uuid.uuid4().hex
    _session_dir(sid, create=True)
    return {"session_id": sid}


@app.post("/api/sessions/{sid}/tracks")
async def upload_track(sid: str, file: UploadFile = File(...)) -> dict:
    sdir = _session_dir(sid)
    orig_name = Path(file.filename or "chart.osz").name
    ext = Path(orig_name).suffix.lower()
    if ext not in (".osz", ".mcz", ".zip"):
        raise HTTPException(status_code=400, detail="Only .osz and .mcz archives are supported.")

    tid = uuid.uuid4().hex[:20]
    dest = sdir / "tracks" / f"{tid}{ext}"
    size = await _save_upload(file, dest)

    try:
        entries = inspect_archive(dest, probe_audio=True)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Failed to parse archive '{orig_name}': {exc}") from exc

    if not entries:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"No .osu or .mc charts found inside '{orig_name}'.")

    valid_entries = [e for e in entries if e.is_valid_4k]
    default_entry = valid_entries[0].entry_id if valid_entries else entries[0].entry_id

    return {
        "track_id": tid,
        "filename": orig_name,
        "size_bytes": size,
        "default_entry": default_entry,
        "has_valid_4k": len(valid_entries) > 0,
        "entries": [e.to_dict() for e in entries],
    }


@app.delete("/api/sessions/{sid}/tracks/{tid}")
def delete_track(sid: str, tid: str) -> dict:
    sdir = _session_dir(sid)
    if not _ID_RE.match(tid):
        raise HTTPException(status_code=400, detail="Invalid track_id.")
    p = _find_session_file(sdir / "tracks", tid)
    if p is not None:
        p.unlink(missing_ok=True)
    return {"deleted": True}


@app.post("/api/sessions/{sid}/wind")
async def upload_wind(sid: str, file: UploadFile = File(...)) -> dict:
    sdir = _session_dir(sid)
    orig_name = Path(file.filename or "wind.ogg").name
    ext = Path(orig_name).suffix.lower()
    if ext not in (".ogg", ".mp3", ".wav", ".flac", ".m4a"):
        raise HTTPException(status_code=400, detail="Unsupported wind audio format.")

    wind_dir = sdir / "wind"
    shutil.rmtree(wind_dir, ignore_errors=True)
    dest = wind_dir / f"custom_wind{ext}"
    size = await _save_upload(file, dest)
    return {"filename": orig_name, "size_bytes": size}


@app.delete("/api/sessions/{sid}/wind")
def delete_wind(sid: str) -> dict:
    sdir = _session_dir(sid)
    shutil.rmtree(sdir / "wind", ignore_errors=True)
    return {"reset_to_default": True}


@app.post("/api/sessions/{sid}/cover")
async def upload_cover(sid: str, file: UploadFile = File(...)) -> dict:
    sdir = _session_dir(sid)
    orig_name = Path(file.filename or "cover.jpg").name
    ext = Path(orig_name).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
        raise HTTPException(status_code=400, detail="Unsupported cover image format.")

    cover_dir = sdir / "cover"
    shutil.rmtree(cover_dir, ignore_errors=True)
    dest = cover_dir / f"custom_cover{ext}"
    size = await _save_upload(file, dest)
    # Validate image can be opened by Pillow immediately
    try:
        process_cover_image(dest, desaturate=0.0, brightness=1.0, max_width=640, quality=80)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Invalid image file: {exc}") from exc

    return {"filename": orig_name, "size_bytes": size}


@app.delete("/api/sessions/{sid}/cover")
def delete_cover(sid: str) -> dict:
    sdir = _session_dir(sid)
    shutil.rmtree(sdir / "cover", ignore_errors=True)
    return {"deleted": True}


@app.get("/api/sessions/{sid}/cover/preview")
def preview_cover(
    sid: str,
    desaturate: float = Query(0.0, ge=0.0, le=1.0),
    brightness: float = Query(1.0, ge=0.15, le=1.8),
) -> Response:
    sdir = _session_dir(sid)
    cover_path = _find_session_file(sdir / "cover", "custom_cover")
    if cover_path is None:
        raise HTTPException(status_code=404, detail="No custom cover uploaded.")
    jpg = process_cover_image(
        cover_path,
        desaturate=desaturate,
        brightness=brightness,
        max_width=960,
        quality=86,
    )
    return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/api/sessions/{sid}/plan")
def plan_course_endpoint(sid: str, payload: MergePayload) -> dict:
    sdir = _session_dir(sid)
    config = _build_merge_config(sdir, payload)
    try:
        plans, report = plan_dan_course(config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Planning failed: {exc}") from exc

    return {
        "plans": [
            {
                "index": p.index,
                "label": p.label,
                "cut_start_ms": p.cut_start_ms,
                "cut_end_ms": p.cut_end_ms,
                "dest_start_ms": p.dest_start_ms,
                "dest_end_ms": p.dest_end_ms,
                "wind_after_start_ms": p.wind_after_start_ms,
                "wind_after_end_ms": p.wind_after_end_ms,
                "dropped_notes_count": p.dropped_notes_count,
            }
            for p in plans
        ],
        "report": report.to_dict(),
    }


@app.post("/api/sessions/{sid}/merge")
def merge_course_endpoint(sid: str, payload: MergePayload) -> dict:
    sdir = _session_dir(sid)
    config = _build_merge_config(sdir, payload)

    job_id = uuid.uuid4().hex[:20]
    safe_base = sanitize_filename(f"{config.artist} - {config.title} [{config.version}]", "Edelweiss_4K_Dan")
    out_dir = sdir / "outputs" / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    out_osz = out_dir / f"{safe_base}.osz"

    try:
        result = merge_dan_course(config, out_osz, strict=not payload.allow_errors)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Merge failed: {exc}") from exc

    return {
        "job_id": job_id,
        "download_url": f"api/sessions/{sid}/download/{job_id}",
        "filename": out_osz.name,
        "osu_filename": result.osu_filename,
        "audio_filename": result.audio_filename,
        "cover_filename": result.cover_filename,
        "size_bytes": out_osz.stat().st_size,
        "report": result.report.to_dict(),
    }


@app.get("/api/sessions/{sid}/download/{job_id}")
def download_osz(sid: str, job_id: str) -> FileResponse:
    sdir = _session_dir(sid)
    if not _ID_RE.match(job_id):
        raise HTTPException(status_code=400, detail="Invalid job_id.")
    out_dir = sdir / "outputs" / job_id
    if not out_dir.is_dir():
        raise HTTPException(status_code=404, detail="Output archive not found or expired.")
    files = list(out_dir.glob("*.osz"))
    if not files:
        raise HTTPException(status_code=404, detail="Output .osz missing.")
    osz_path = files[0]
    encoded_name = quote(osz_path.name)
    return FileResponse(
        path=osz_path,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename=\"dan_course.osz\"; filename*=UTF-8''{encoded_name}"},
    )
