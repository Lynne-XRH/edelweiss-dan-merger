"""Command-line interface for Edelweiss 4K Dan Merger."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from pathlib import Path

from edelweiss_dan import __version__
from edelweiss_dan.core.merger import merge_dan_course, plan_dan_course
from edelweiss_dan.models import HealthReport, MergeConfig, TrackInput
from edelweiss_dan.parsers.archive import inspect_archive


def _fmt_ms(ms: int) -> str:
    sign = "-" if ms < 0 else ""
    ms = abs(ms)
    mins = ms // 60000
    secs = (ms % 60000) / 1000.0
    return f"{sign}{mins:02d}:{secs:06.3f}"


def _parse_track_spec(spec: str) -> TrackInput:
    """Parse 'path/to/pack.osz' or 'path/to/pack.osz::1.05x'."""
    if "::" in spec:
        raw_path, selector = spec.split("::", 1)
        return TrackInput(archive_path=Path(raw_path).expanduser(), chart_entry=selector.strip() or None)
    return TrackInput(archive_path=Path(spec).expanduser(), chart_entry=None)


def _print_health_report(report: HealthReport) -> None:
    status = "PASS" if report.passed else "FAILED"
    print(f"\n=== Edelweiss 4K Dan Health Check: [{status}] ===")
    print(
        f"  Negative Timestamps: {report.negative_timestamps}  |  "
        f"Bad LNs: {report.bad_lns}  |  "
        f"Same-Col Overlaps: {report.same_column_overlaps}  |  "
        f"LN-Body Warnings: {report.ln_body_overlaps}"
    )
    print(
        f"  Base BPM: {report.base_bpm:.3f}  |  "
        f"Max SV Drift: {report.max_sv_drift_bpm:.6f} BPM  |  "
        f"Duration: {_fmt_ms(report.total_duration_ms)}"
    )
    print(
        f"  Total Objects: {report.total_objects:,} "
        f"(Rice {report.rice_count:,} / LN {report.ln_count:,} [{report.ln_ratio_pct:.1f}%])  |  "
        f"Avg KPS: {report.avg_kps:.2f}  |  Peak 1s KPS: {report.peak_kps:.1f}"
    )

    print("\n  Track Timeline & SV Summary:")
    header = (
        f"  {'Slot':<8} {'Format':<5} {'Start -> End':<23} {'Gap (Err)':<15} "
        f"{'BPM -> SV':<19} {'Eff BPM':<9} {'KPS':<6} {'Fade In/Out'}"
    )
    print(header)
    print("  " + "-" * (len(header) - 2))
    for t in report.tracks:
        span = f"{_fmt_ms(t.audio_start_ms)}->{_fmt_ms(t.audio_end_ms)}"
        if t.measured_gap_ms is None:
            gap_str = "-"
        else:
            err_s = f"{t.gap_error_ms:+d}ms" if t.gap_error_ms is not None else "manual"
            gap_str = f"{t.measured_gap_ms / 1000:.3f}s ({err_s})"
        sv_str = f"{t.primary_bpm:.1f} x {t.compensation_sv:.4f}"
        fade_str = f"{'Yes' if t.apply_fade_in else 'No'}/{'Yes' if t.apply_fade_out else 'No'}"
        print(
            f"  {t.label:<8} {t.source_format.upper():<5} {span:<23} {gap_str:<15} "
            f"{sv_str:<19} {t.effective_bpm:<9.2f} {t.avg_kps:<6.2f} {fade_str}"
        )

    if report.warnings:
        print("\n  Warnings:")
        for w in report.warnings:
            print(f"    [!] {w}")
    if report.errors:
        print("\n  Errors:")
        for e in report.errors:
            print(f"    [X] {e}")


def _cmd_inspect(args: argparse.Namespace) -> int:
    results = []
    for raw_path in args.archives:
        p = Path(raw_path).expanduser()
        entries = inspect_archive(p, probe_audio=not args.no_probe)
        if args.json:
            results.append(
                {
                    "archive": str(p.resolve()),
                    "filename": p.name,
                    "entries": [e.to_dict() for e in entries],
                }
            )
            continue
        print(f"\nArchive: {p} ({len(entries)} chart(s))")
        for idx, e in enumerate(entries, start=1):
            flag = "4K OK" if e.is_valid_4k else "SKIP "
            dur = _fmt_ms(e.audio_duration_ms) if e.audio_duration_ms > 0 else "n/a"
            bpm = f"{e.primary_bpm:.1f} BPM" if e.bpm_min == e.bpm_max else f"{e.bpm_min:.1f}-{e.bpm_max:.1f} BPM"
            print(
                f"  [{idx}] [{flag}] ({e.source_format.upper()}) {e.version}\n"
                f"      entry={e.entry_id} | audio={e.audio_entry} ({dur})\n"
                f"      {e.artist} - {e.title} ({e.creator}) | {bpm} | "
                f"notes={e.note_count} (LN {e.ln_count}) | first={e.first_note_ms}ms last={e.last_note_ms}ms"
            )
            if e.warning:
                print(f"      warning: {e.warning}")
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_merge(args: argparse.Namespace) -> int:
    if args.config_json:
        cfg_data = json.loads(Path(args.config_json).read_text(encoding="utf-8"))
        tracks = [
            TrackInput(
                archive_path=Path(t["archive_path"]).expanduser(),
                chart_entry=t.get("chart_entry"),
                label=t.get("label"),
                cut_start_ms=t.get("cut_start_ms"),
                cut_end_ms=t.get("cut_end_ms"),
                fade_in_ms=t.get("fade_in_ms"),
                fade_out_ms=t.get("fade_out_ms"),
                wind_after_ms=t.get("wind_after_ms"),
                audio_offset_ms=int(t.get("audio_offset_ms", 0)),
            )
            for t in cfg_data["tracks"]
        ]
        config = MergeConfig(
            tracks=tracks,
            mode=cfg_data.get("mode", "gap"),
            gap_sec=float(cfg_data.get("gap_sec", 5.0)),
            max_intro_sec=float(cfg_data.get("max_intro_sec", 3.0)),
            keep_intro_sec=float(cfg_data.get("keep_intro_sec", 2.0)),
            keep_outro_sec=float(cfg_data.get("keep_outro_sec", 2.0)),
            fade_in_sec=float(cfg_data.get("fade_in_sec", 1.5)),
            fade_out_sec=float(cfg_data.get("fade_out_sec", 1.5)),
            wind_enabled=bool(cfg_data.get("wind_enabled", True)),
            wind_path=Path(cfg_data["wind_path"]).expanduser() if cfg_data.get("wind_path") else None,
            wind_overlap_sec=float(cfg_data.get("wind_overlap_sec", 0.7)),
            wind_gain_db=float(cfg_data.get("wind_gain_db", -6.0)),
            base_bpm=float(cfg_data["base_bpm"]) if cfg_data.get("base_bpm") else None,
            preserve_original_sv=bool(cfg_data.get("preserve_original_sv", True)),
            cover_path=Path(cfg_data["cover_path"]).expanduser() if cfg_data.get("cover_path") else None,
            cover_desaturate=float(cfg_data.get("cover_desaturate", 0.0)),
            cover_brightness=float(cfg_data.get("cover_brightness", 1.0)),
            title=cfg_data.get("title", "Edelweiss 4K Dan Course"),
            artist=cfg_data.get("artist", "Various Artists"),
            creator=cfg_data.get("creator", "Edelweiss"),
            version=cfg_data.get("version", "4K Dan (Marathon)"),
            source=cfg_data.get("source", ""),
            tags=cfg_data.get("tags", "4k dan marathon edelweiss"),
            od=float(cfg_data.get("od", 8.0)),
            hp=float(cfg_data.get("hp", 8.0)),
            audio_format=cfg_data.get("audio_format", "mp3"),
            audio_bitrate_kbps=int(cfg_data.get("audio_bitrate_kbps", 192)),
            normalize_loudness=bool(cfg_data.get("normalize_loudness", True)),
            target_lufs=float(cfg_data.get("target_lufs", -12.0)),
            include_breaks=bool(cfg_data.get("include_breaks", False)),
        )
    else:
        if not args.track:
            print("Error: specify at least one --track <archive[::selector]> or --config-json.", file=sys.stderr)
            return 2
        tracks = [_parse_track_spec(s) for s in args.track]
        config = MergeConfig(
            tracks=tracks,
            mode=args.mode,
            gap_sec=args.gap,
            max_intro_sec=args.max_intro,
            keep_intro_sec=args.keep_intro,
            keep_outro_sec=args.keep_outro,
            fade_in_sec=args.fade_in,
            fade_out_sec=args.fade_out,
            wind_enabled=not args.no_wind,
            wind_path=Path(args.wind).expanduser() if args.wind else None,
            wind_overlap_sec=args.wind_overlap,
            wind_gain_db=args.wind_gain_db,
            base_bpm=args.base_bpm,
            preserve_original_sv=not args.strip_sv,
            cover_path=Path(args.cover).expanduser() if args.cover else None,
            cover_desaturate=args.desaturate,
            cover_brightness=args.brightness,
            title=args.title,
            artist=args.artist,
            creator=args.creator,
            version=args.version,
            od=args.od,
            hp=args.hp,
            audio_format=args.format,
            audio_bitrate_kbps=args.bitrate,
            normalize_loudness=not args.no_normalize,
            target_lufs=args.target_lufs,
            include_breaks=args.breaks,
        )

    if args.dry_run:
        _, report = plan_dan_course(config)
        _print_health_report(report)
        if args.report_json:
            Path(args.report_json).write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return 0 if report.passed else 1

    out_path = Path(args.output).expanduser()
    result = merge_dan_course(config, out_path, strict=not args.allow_errors)
    _print_health_report(result.report)
    print(f"\nExported .osz -> {result.osz_path.resolve()} ({result.osz_path.stat().st_size:,} bytes)")
    if args.report_json:
        Path(args.report_json).write_text(
            json.dumps(result.report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    import uvicorn

    url = f"http://{args.host}:{args.port}"
    print(f"Starting Edelweiss 4K Dan Merger Web UI at {url}")
    if not args.no_browser:
        def _open() -> None:
            time.sleep(0.9)
            webbrowser.open(url)

        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run("edelweiss_dan.web.app:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="edelweiss-dan",
        description="Edelweiss 4K Dan Merger — 0ms sample-exact 4K Dan course auto-merger.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # inspect
    p_ins = sub.add_parser("inspect", help="Inspect 4K charts & rate versions inside .osz / .mcz files")
    p_ins.add_argument("archives", nargs="+", help="Path(s) to .osz or .mcz files")
    p_ins.add_argument("--no-probe", action="store_true", help="Skip FFmpeg audio duration probing")
    p_ins.add_argument("--json", action="store_true", help="Output structured JSON (recommended for AI Agents & scripts)")
    p_ins.set_defaults(func=_cmd_inspect)

    # merge
    p_m = sub.add_parser("merge", help="Merge 4K charts into a standard .osz Dan course")
    p_m.add_argument(
        "-t",
        "--track",
        action="append",
        help="Track archive path, optionally with '::selector' (e.g. 'song.osz::1.05x'). Repeat in order.",
    )
    p_m.add_argument("--config-json", help="Load full merge config from a JSON file")
    p_m.add_argument("-o", "--output", default="Edelweiss_4K_Dan.osz", help="Output .osz file path")
    p_m.add_argument("--mode", choices=["gap", "manual"], default="gap", help="Rest-gap alignment mode")
    p_m.add_argument("--gap", type=float, default=5.0, help="Target inter-note rest gap in seconds (default: 5.0)")
    p_m.add_argument("--max-intro", type=float, default=3.0, help="Trim pure intro longer than N seconds (default: 3.0)")
    p_m.add_argument("--keep-intro", type=float, default=2.0, help="Lead-in kept when trimming intro (default: 2.0)")
    p_m.add_argument("--keep-outro", type=float, default=2.0, help="Tail kept after last note when trimming (default: 2.0)")
    p_m.add_argument("--fade-in", type=float, default=1.5, help="Fade-in duration when intro is cut (default: 1.5)")
    p_m.add_argument("--fade-out", type=float, default=1.5, help="Fade-out duration when outro is cut (default: 1.5)")
    p_m.add_argument("--no-wind", action="store_true", help="Disable Reform inter-track wind sound")
    p_m.add_argument("--wind", help="Custom wind audio file path (.ogg/.mp3/.wav)")
    p_m.add_argument("--wind-overlap", type=float, default=0.7, help="Wind crossfade overlap in seconds (default: 0.7)")
    p_m.add_argument("--wind-gain-db", type=float, default=-6.0, help="Wind volume gain in dB (default: -6.0)")
    p_m.add_argument("--base-bpm", type=float, default=None, help="Override auto-selected longest-duration base BPM")
    p_m.add_argument("--strip-sv", action="store_true", help="Strip original greenline SVs instead of multiplying")
    p_m.add_argument("--cover", help="Custom cover image path (.jpg/.png/.webp)")
    p_m.add_argument("--desaturate", type=float, default=0.0, help="Cover desaturation 0.0..1.0 (default: 0.0)")
    p_m.add_argument("--brightness", type=float, default=1.0, help="Cover brightness multiplier (default: 1.0)")
    p_m.add_argument("--title", default="Edelweiss 4K Dan Course", help="Beatmap Title")
    p_m.add_argument("--artist", default="Various Artists", help="Beatmap Artist")
    p_m.add_argument("--creator", default="Edelweiss", help="Beatmap Creator")
    p_m.add_argument("--version", default="4K Dan (Marathon)", help="Beatmap Version / Difficulty name")
    p_m.add_argument("--od", type=float, default=8.0, help="Overall Difficulty (default: 8.0)")
    p_m.add_argument("--hp", type=float, default=8.0, help="HP Drain Rate (default: 8.0)")
    p_m.add_argument("--format", choices=["mp3", "ogg"], default="mp3", help="Output audio codec (default: mp3)")
    p_m.add_argument("--bitrate", type=int, default=192, help="Output audio bitrate in kbps (192/256/320, default: 192)")
    p_m.add_argument("--no-normalize", action="store_true", help="Disable per-track BS.1770 LUFS loudness normalization")
    p_m.add_argument("--target-lufs", type=float, default=-12.0, help="Target integrated loudness in LUFS (default: -12.0)")
    p_m.add_argument("--breaks", action="store_true", help="Write osu! [Events] break markers in rest gaps")
    p_m.add_argument("--dry-run", action="store_true", help="Run timeline planning & health check without encoding")
    p_m.add_argument("--allow-errors", action="store_true", help="Export even if pre-export health check finds errors")
    p_m.add_argument("--report-json", help="Write full JSON health report to path")
    p_m.set_defaults(func=_cmd_merge)

    # web
    p_w = sub.add_parser("web", help="Launch local Edelweiss 4K Dan Merger Web UI")
    p_w.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_w.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    p_w.add_argument("--no-browser", action="store_true", help="Do not auto-open browser window")
    p_w.add_argument("--reload", action="store_true", help="Enable Uvicorn auto-reload for development")
    p_w.set_defaults(func=_cmd_web)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
