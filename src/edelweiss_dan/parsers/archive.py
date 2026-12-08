"""Safe .osz / .mcz archive inspection, chart selection, and asset extraction."""

from __future__ import annotations

import os
import posixpath
import tempfile
import zipfile
from pathlib import Path

from edelweiss_dan.models import ArchiveChartEntry, Chart
from edelweiss_dan.parsers.mc_parser import parse_mc_bytes
from edelweiss_dan.parsers.osu_parser import parse_osu_bytes


def _normalize_member_path(name: str) -> str:
    return name.replace("\\", "/").lstrip("/")


def resolve_archive_member(
    zf: zipfile.ZipFile,
    chart_member: str,
    target_filename: str | None,
) -> str | None:
    """Resolve an audio or background path inside a ZIP, handling case & subfolder quirks."""
    if not target_filename:
        return None

    clean_target = _normalize_member_path(target_filename)
    members = [m for m in zf.namelist() if not m.endswith("/")]
    norm_map = {_normalize_member_path(m): m for m in members}
    lower_map = {_normalize_member_path(m).lower(): m for m in members}

    chart_dir = posixpath.dirname(_normalize_member_path(chart_member))

    # 1. Exact relative to chart directory
    if chart_dir:
        candidate = posixpath.normpath(posixpath.join(chart_dir, clean_target))
        if candidate in norm_map:
            return norm_map[candidate]
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]

    # 2. Exact / case-insensitive from archive root
    if clean_target in norm_map:
        return norm_map[clean_target]
    if clean_target.lower() in lower_map:
        return lower_map[clean_target.lower()]

    # 3. Basename fallback within same directory first, then whole archive
    base_lower = posixpath.basename(clean_target).lower()
    if chart_dir:
        for norm, orig in norm_map.items():
            if posixpath.dirname(norm) == chart_dir and posixpath.basename(norm).lower() == base_lower:
                return orig
    for norm, orig in norm_map.items():
        if posixpath.basename(norm).lower() == base_lower:
            return orig

    return None


def _probe_audio_from_zip(zf: zipfile.ZipFile, member: str, cache: dict[str, int]) -> int:
    """Probe audio duration in ms (cached per audio member inside the archive)."""
    if member in cache:
        return cache[member]
    from edelweiss_dan.core.audio_engine import probe_audio_duration_ms

    suffix = Path(member).suffix or ".audio"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(zf.read(member))
        tmp_path = Path(tmp.name)
    try:
        dur = probe_audio_duration_ms(tmp_path)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    cache[member] = dur
    return dur


def inspect_archive(archive_path: Path, probe_audio: bool = True) -> list[ArchiveChartEntry]:
    """List all .osu and .mc charts inside an .osz or .mcz archive.

    Valid 4K charts are returned first, sorted by version name for clear multi-rate selection.
    """
    archive_path = Path(archive_path)
    if not archive_path.is_file():
        raise FileNotFoundError(f"Archive not found: {archive_path}")

    entries: list[ArchiveChartEntry] = []
    dur_cache: dict[str, int] = {}

    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.namelist():
            if member.endswith("/") or "__MACOSX" in member:
                continue
            ext = Path(member).suffix.lower()
            if ext not in (".osu", ".mc"):
                continue

            raw = zf.read(member)
            warning: str | None = None
            try:
                if ext == ".osu":
                    chart, mode, warns = parse_osu_bytes(raw)
                    is_4k = (mode == 3) and (chart.keys == 4)
                    if not is_4k:
                        warning = f"Non-4K mania chart (Mode={mode}, Keys={chart.keys})"
                else:
                    chart, mode, warns = parse_mc_bytes(raw)
                    is_4k = (mode == 0) and (chart.keys == 4)
                    if not is_4k:
                        warning = f"Non-4K Malody chart (mode={mode}, column={chart.keys})"
                if warns and warning is None:
                    warning = "; ".join(warns[:2])
            except Exception as exc:
                entries.append(
                    ArchiveChartEntry(
                        entry_id=member,
                        source_format="osu" if ext == ".osu" else "mc",
                        title=Path(member).stem,
                        artist="",
                        creator="",
                        version=Path(member).name,
                        keys=0,
                        is_valid_4k=False,
                        audio_entry=None,
                        background_entry=None,
                        audio_duration_ms=0,
                        first_note_ms=0,
                        last_note_ms=0,
                        note_count=0,
                        ln_count=0,
                        primary_bpm=0.0,
                        bpm_min=0.0,
                        bpm_max=0.0,
                        warning=f"Parse error: {exc}",
                    )
                )
                continue

            audio_member = resolve_archive_member(zf, member, chart.audio_filename)
            bg_member = resolve_archive_member(zf, member, chart.background_filename)
            if audio_member is None:
                warning = f"Audio file not found in archive: {chart.audio_filename or '(empty)'}"

            audio_dur = 0
            if probe_audio and audio_member is not None:
                try:
                    audio_dur = _probe_audio_from_zip(zf, audio_member, dur_cache)
                except Exception as exc:
                    warning = f"Failed to probe audio duration: {exc}"

            bpm_min, bpm_max = chart.bpm_range
            entries.append(
                ArchiveChartEntry(
                    entry_id=member,
                    source_format=chart.source_format,
                    title=chart.title,
                    artist=chart.artist,
                    creator=chart.creator,
                    version=chart.version,
                    keys=chart.keys,
                    is_valid_4k=is_4k and (audio_member is not None),
                    audio_entry=audio_member,
                    background_entry=bg_member,
                    audio_duration_ms=audio_dur,
                    first_note_ms=chart.first_note_ms,
                    last_note_ms=chart.last_note_ms,
                    note_count=len(chart.hit_objects),
                    ln_count=chart.ln_count,
                    primary_bpm=chart.primary_bpm,
                    bpm_min=bpm_min,
                    bpm_max=bpm_max,
                    sound_offset_ms=chart.sound_offset_ms,
                    warning=warning,
                )
            )

    entries.sort(key=lambda e: (not e.is_valid_4k, e.version.lower(), e.entry_id.lower()))
    return entries


def select_chart_entry(
    entries: list[ArchiveChartEntry],
    selector: str | None = None,
) -> ArchiveChartEntry:
    """Choose a chart entry by exact entry_id, version match, or substring; None picks first valid 4K."""
    if not entries:
        raise ValueError("Archive contains no .osu or .mc charts.")

    valid = [e for e in entries if e.is_valid_4k]
    if selector is None or not selector.strip():
        if not valid:
            reasons = "; ".join(f"{e.entry_id}: {e.warning}" for e in entries[:3])
            raise ValueError(f"No valid 4K chart found in archive ({reasons})")
        return valid[0]

    sel = selector.strip()
    sel_lower = sel.lower()

    # 1. Exact member path match
    for e in entries:
        if e.entry_id == sel or e.entry_id.lower() == sel_lower:
            return e

    # 2. Exact version name match
    for e in valid + entries:
        if e.version.lower() == sel_lower:
            return e

    # 3. Substring match on version or entry_id (prefer valid 4K charts)
    matches = [e for e in valid if sel_lower in e.version.lower() or sel_lower in e.entry_id.lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        names = ", ".join(f"'{m.version}' ({m.entry_id})" for m in matches[:5])
        raise ValueError(f"Selector '{selector}' matched multiple 4K charts: {names}. Please specify more precisely.")

    avail = ", ".join(f"'{e.version}'" for e in valid[:6])
    raise ValueError(f"Chart selector '{selector}' not found. Available 4K charts: {avail}")


def load_chart_from_archive(
    archive_path: Path,
    chart_selector: str | None = None,
) -> tuple[Chart, ArchiveChartEntry, list[str]]:
    """Parse the selected chart from an .osz/.mcz without extracting audio to disk."""
    entries = inspect_archive(archive_path, probe_audio=False)
    chosen = select_chart_entry(entries, chart_selector)
    if not chosen.is_valid_4k:
        raise ValueError(f"Selected chart '{chosen.entry_id}' is not a valid 4K chart: {chosen.warning}")

    with zipfile.ZipFile(archive_path, "r") as zf:
        raw = zf.read(chosen.entry_id)

    if chosen.source_format == "osu":
        chart, _, warns = parse_osu_bytes(raw)
    else:
        chart, _, warns = parse_mc_bytes(raw)
    return chart, chosen, warns


def extract_chart_and_assets(
    archive_path: Path,
    dest_dir: Path,
    chart_selector: str | None = None,
) -> tuple[Chart, ArchiveChartEntry, Path, Path | None, list[str]]:
    """Parse the selected 4K chart and safely extract its audio (and optional BG) into dest_dir."""
    chart, chosen, warns = load_chart_from_archive(archive_path, chart_selector)
    if not chosen.audio_entry:
        raise ValueError(f"Audio asset missing for chart '{chosen.entry_id}' in {archive_path}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as zf:
        audio_ext = Path(chosen.audio_entry).suffix.lower() or ".audio"
        audio_out = dest_dir / f"track_audio{audio_ext}"
        audio_out.write_bytes(zf.read(chosen.audio_entry))

        bg_out: Path | None = None
        if chosen.background_entry:
            bg_ext = Path(chosen.background_entry).suffix.lower() or ".jpg"
            bg_out = dest_dir / f"track_bg{bg_ext}"
            bg_out.write_bytes(zf.read(chosen.background_entry))

    return chart, chosen, audio_out, bg_out, warns
