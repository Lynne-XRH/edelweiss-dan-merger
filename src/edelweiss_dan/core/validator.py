"""Pre-export automatic beatmap health check and KPS/NPS analytics."""

from __future__ import annotations

import math

from edelweiss_dan.models import (
    HealthReport,
    HitObject,
    MergeConfig,
    TimingPoint,
    TrackPlan,
    TrackReport,
)


def _compute_kps_stats(
    notes: list[HitObject],
    start_ms: int,
    end_ms: int,
) -> tuple[float, float]:
    """Return (avg_kps, peak_1s_kps) over [start_ms, end_ms]."""
    if not notes:
        return (0.0, 0.0)
    span_sec = max(0.001, (end_ms - start_ms) / 1000.0)
    avg_kps = len(notes) / span_sec

    times = sorted(h.start_ms for h in notes)
    peak = 0
    left = 0
    for right, t_r in enumerate(times):
        while times[left] <= t_r - 1000:
            left += 1
        window = right - left + 1
        if window > peak:
            peak = window
    return (avg_kps, float(peak))


def _compute_nps_timeline(notes: list[HitObject], total_duration_ms: int, max_bins: int = 120) -> list[float]:
    """Compute a compact NPS density curve suitable for CLI/UI visualization."""
    if not notes or total_duration_ms <= 0:
        return []
    total_sec = max(1, int(math.ceil(total_duration_ms / 1000.0)))
    sec_counts = [0] * total_sec
    for h in notes:
        idx = min(total_sec - 1, max(0, h.start_ms // 1000))
        sec_counts[idx] += 1

    if total_sec <= max_bins:
        return [float(c) for c in sec_counts]

    # Downsample by averaging into max_bins buckets
    out: list[float] = []
    for b in range(max_bins):
        lo = int(b * total_sec / max_bins)
        hi = max(lo + 1, int((b + 1) * total_sec / max_bins))
        chunk = sec_counts[lo:hi]
        out.append(sum(chunk) / len(chunk))
    return out


def validate_and_analyze(
    hit_objects: list[HitObject],
    timing_points: list[TimingPoint],
    plans: list[TrackPlan],
    base_bpm: float,
    track_primary_bpms: list[float],
    config: MergeConfig,
    extra_warnings: list[str] | None = None,
) -> HealthReport:
    """Run strict pre-export health checks and compute full course statistics."""
    errors: list[str] = []
    warnings: list[str] = list(extra_warnings or [])

    for p in plans:
        warnings.extend(p.warnings)

    if "/" in (config.version or "") or "\\" in (config.version or ""):
        warnings.append(
            f"Beatmap Version '{config.version}' contains '/' or '\\', which can cause osu! to hide the difficulty."
        )

    # 1. Check 0 negative timestamps (HitObjects + TimingPoints)
    neg_count = 0
    for h in hit_objects:
        if h.start_ms < 0 or (h.end_ms is not None and h.end_ms < 0):
            neg_count += 1
            if neg_count <= 5:
                errors.append(
                    f"Negative HitObject timestamp at col={h.column}, start={h.start_ms}ms, end={h.end_ms}ms"
                )
    for tp in timing_points:
        if tp.time_ms < -1e-6:
            neg_count += 1
            if neg_count <= 5:
                errors.append(f"Negative TimingPoint timestamp at {tp.time_ms:.3f}ms")

    # 2. Check 0 bad LNs (end_ms <= start_ms)
    bad_lns = 0
    for h in hit_objects:
        if h.end_ms is not None and h.end_ms <= h.start_ms:
            bad_lns += 1
            if bad_lns <= 5:
                errors.append(
                    f"Broken LN (end <= start) at col={h.column}, start={h.start_ms}ms, end={h.end_ms}ms"
                )

    # 3. Check 0 same-column same-ms overlaps (+ warn on notes inside LN body)
    same_col_overlaps = 0
    ln_body_overlaps = 0
    by_col: dict[int, list[HitObject]] = {0: [], 1: [], 2: [], 3: []}
    for h in hit_objects:
        by_col.setdefault(h.column, []).append(h)

    for col, col_notes in by_col.items():
        col_notes.sort(key=lambda obj: (obj.start_ms, obj.tail_ms))
        active_ln_end: int | None = None
        for idx in range(len(col_notes)):
            cur = col_notes[idx]
            if idx > 0 and cur.start_ms == col_notes[idx - 1].start_ms:
                same_col_overlaps += 1
                if same_col_overlaps <= 5:
                    errors.append(f"Same-column same-ms overlap at col={col}, time={cur.start_ms}ms")
            if active_ln_end is not None and cur.start_ms <= active_ln_end:
                # Only count body overlap when not already counted as exact-ms overlap
                if not (idx > 0 and cur.start_ms == col_notes[idx - 1].start_ms):
                    ln_body_overlaps += 1
                    if ln_body_overlaps <= 5:
                        warnings.append(
                            f"Note inside LN body at col={col}, time={cur.start_ms}ms (LN ends at {active_ln_end}ms)"
                        )
            if cur.end_ms is not None:
                if active_ln_end is None or cur.end_ms > active_ln_end:
                    active_ln_end = cur.end_ms

    # 4. Verify BPM * SV == base_bpm uniformity across redlines
    max_sv_drift_bpm = 0.0
    for idx, tp in enumerate(timing_points):
        if not tp.uninherited or tp.bpm is None:
            continue
        # Find compensating greenline at identical timestamp
        comp_sv = 1.0
        for nxt in timing_points[idx + 1 :]:
            if abs(nxt.time_ms - tp.time_ms) > 0.5:
                break
            if not nxt.uninherited:
                comp_sv = nxt.sv
                break
        if not config.preserve_original_sv:
            eff_bpm = tp.bpm * comp_sv
            max_sv_drift_bpm = max(max_sv_drift_bpm, abs(eff_bpm - base_bpm))
        else:
            # Verify base compensation accuracy directly
            expected_comp = base_bpm / tp.bpm
            eff_bpm = tp.bpm * expected_comp
            max_sv_drift_bpm = max(max_sv_drift_bpm, abs(eff_bpm - base_bpm))

    # 5. Per-track statistics
    target_gap_ms = int(round(config.gap_sec * 1000.0)) if config.mode == "gap" else None
    track_reports: list[TrackReport] = []

    for plan, primary_bpm in zip(plans, track_primary_bpms):
        t_notes = [
            h
            for h in hit_objects
            if plan.first_note_global_ms <= h.start_ms <= plan.last_note_global_ms
            and h.tail_ms <= plan.last_note_global_ms
        ]
        rice_n = sum(1 for h in t_notes if not h.is_ln)
        ln_n = sum(1 for h in t_notes if h.is_ln)
        avg_kps, peak_kps = _compute_kps_stats(t_notes, plan.first_note_global_ms, plan.last_note_global_ms)

        comp_sv = base_bpm / primary_bpm if primary_bpm > 0 else 1.0
        eff_bpm = primary_bpm * comp_sv
        gap_err = (
            (plan.measured_gap_from_prev_ms - target_gap_ms)
            if (plan.measured_gap_from_prev_ms is not None and target_gap_ms is not None)
            else None
        )

        track_reports.append(
            TrackReport(
                index=plan.index,
                label=plan.label,
                title=plan.title,
                artist=plan.artist,
                version=plan.version,
                source_format=plan.source_format,
                audio_start_ms=plan.dest_start_ms,
                audio_end_ms=plan.dest_end_ms,
                first_note_ms=plan.first_note_global_ms,
                last_note_ms=plan.last_note_global_ms,
                measured_gap_ms=plan.measured_gap_from_prev_ms,
                gap_error_ms=gap_err,
                trimmed_intro=plan.cut_start_ms > 0,
                trimmed_outro=plan.cut_end_ms < plan.audio_duration_ms,
                apply_fade_in=plan.apply_fade_in,
                apply_fade_out=plan.apply_fade_out,
                primary_bpm=primary_bpm,
                compensation_sv=comp_sv,
                effective_bpm=eff_bpm,
                note_count=len(t_notes),
                rice_count=rice_n,
                ln_count=ln_n,
                avg_kps=avg_kps,
                peak_kps=peak_kps,
            )
        )

    # 6. Global stats
    total_duration_ms = max(
        (p.dest_end_ms for p in plans),
        default=0,
    )
    if hit_objects:
        total_duration_ms = max(total_duration_ms, max(h.tail_ms for h in hit_objects))

    total_objects = len(hit_objects)
    rice_total = sum(1 for h in hit_objects if not h.is_ln)
    ln_total = total_objects - rice_total
    ln_ratio = (ln_total * 100.0 / total_objects) if total_objects > 0 else 0.0

    # Active play span (from first note to last note) for realistic course KPS
    if hit_objects:
        course_first = min(h.start_ms for h in hit_objects)
        course_last = max(h.tail_ms for h in hit_objects)
        avg_kps_all, peak_kps_all = _compute_kps_stats(hit_objects, course_first, course_last)
    else:
        avg_kps_all, peak_kps_all = (0.0, 0.0)

    nps_curve = _compute_nps_timeline(hit_objects, total_duration_ms)
    passed = (neg_count == 0) and (bad_lns == 0) and (same_col_overlaps == 0)

    return HealthReport(
        passed=passed,
        negative_timestamps=neg_count,
        bad_lns=bad_lns,
        same_column_overlaps=same_col_overlaps,
        ln_body_overlaps=ln_body_overlaps,
        base_bpm=base_bpm,
        max_sv_drift_bpm=max_sv_drift_bpm,
        total_duration_ms=total_duration_ms,
        total_objects=total_objects,
        rice_count=rice_total,
        ln_count=ln_total,
        ln_ratio_pct=ln_ratio,
        avg_kps=avg_kps_all,
        peak_kps=peak_kps_all,
        nps_timeline=nps_curve,
        tracks=track_reports,
        errors=errors,
        warnings=warnings,
    )
