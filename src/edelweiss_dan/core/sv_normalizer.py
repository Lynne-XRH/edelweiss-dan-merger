"""Exact coordinate shifting, integer-beat redline alignment, and 100% BPM*SV unification."""

from __future__ import annotations

import math
from dataclasses import dataclass

from edelweiss_dan.models import Chart, HitObject, MergeConfig, TimingPoint, TrackPlan
from edelweiss_dan.core.timeline import filter_notes_in_window


@dataclass
class _TrackTimingExtract:
    track_index: int
    redlines: list[TimingPoint]  # Already shifted to global timeline
    greenlines: list[TimingPoint]  # Already shifted to global timeline (original SV preserved)
    initial_orig_sv: float  # Active original greenline SV carried onto the first redline
    primary_bpm: float


def _extract_track_timings(
    chart: Chart,
    plan: TrackPlan,
    prev_last_note_global_ms: int | None,
    preserve_original_sv: bool,
) -> _TrackTimingExtract:
    """Shift a track's redlines & greenlines to global timeline, advancing cut redlines by integer beats."""
    orig_reds = chart.redlines
    orig_greens = chart.greenlines if preserve_original_sv else []

    if not orig_reds:
        orig_reds = [TimingPoint(time_ms=float(plan.cut_start_ms), beat_length=500.0, uninherited=True)]

    cut_start = float(plan.cut_start_ms)
    cut_end = float(plan.cut_end_ms)
    shift = float(plan.shift_ms)

    before_or_at = [r for r in orig_reds if r.time_ms <= cut_start + 1e-6]
    after = [r for r in orig_reds if cut_start + 1e-6 < r.time_ms <= cut_end + 1e-6]

    selected_reds: list[TimingPoint] = []
    initial_orig_sv = 1.0
    first_red_orig_source_time = cut_start

    if before_or_at:
        active_red = before_or_at[-1]
        first_red_orig_source_time = active_red.time_ms

        # Find any original greenline active at cut_start that belongs to active_red
        if preserve_original_sv:
            for g in orig_greens:
                if active_red.time_ms - 1e-6 <= g.time_ms <= cut_start + 1e-6:
                    initial_orig_sv = g.sv

        # Minimum global time must be >= dest_start_ms and >= 0
        min_orig_target = max(cut_start, -shift)
        if active_red.time_ms < min_orig_target - 1e-6:
            # Advance by exact integer number of beats to preserve exact beat/barline phase!
            k = math.ceil((min_orig_target - active_red.time_ms - 1e-9) / active_red.beat_length)
            new_orig_time = active_red.time_ms + max(0, k) * active_red.beat_length

            # If in manual mode a kept note occurs before new_orig_time, try stepping back 1 beat safely
            if new_orig_time > plan.first_note_orig_ms + 1e-6 and k > 0:
                candidate = active_red.time_ms + (k - 1) * active_red.beat_length
                cand_global = candidate + shift
                min_safe = 0.0 if prev_last_note_global_ms is None else float(prev_last_note_global_ms + 1)
                if cand_global >= min_safe:
                    new_orig_time = candidate
        else:
            new_orig_time = active_red.time_ms

        # Avoid jumping past the next redline if one exists right after cut_start
        if after and new_orig_time >= after[0].time_ms - 1e-6:
            # Only emit active_red if there are kept notes before after[0]
            if plan.first_note_orig_ms < after[0].time_ms - 1e-6:
                new_orig_time = min_orig_target
                selected_reds.append(
                    TimingPoint(
                        time_ms=new_orig_time + shift,
                        beat_length=active_red.beat_length,
                        meter=active_red.meter,
                        sample_set=active_red.sample_set,
                        sample_index=active_red.sample_index,
                        volume=active_red.volume,
                        uninherited=True,
                        effects=active_red.effects,
                    )
                )
        else:
            selected_reds.append(
                TimingPoint(
                    time_ms=new_orig_time + shift,
                    beat_length=active_red.beat_length,
                    meter=active_red.meter,
                    sample_set=active_red.sample_set,
                    sample_index=active_red.sample_index,
                    volume=active_red.volume,
                    uninherited=True,
                    effects=active_red.effects,
                )
            )
    elif after:
        # All redlines start after cut_start; if Track > 0 and notes exist before after[0], step back integer beats
        first_after = after[0]
        if plan.index > 0 and plan.first_note_orig_ms < first_after.time_ms - 1e-6:
            k = math.ceil((first_after.time_ms - plan.first_note_orig_ms) / first_after.beat_length)
            back_orig = first_after.time_ms - k * first_after.beat_length
            min_safe = 0.0 if prev_last_note_global_ms is None else float(prev_last_note_global_ms + 1)
            if back_orig + shift >= min_safe:
                selected_reds.append(
                    TimingPoint(
                        time_ms=back_orig + shift,
                        beat_length=first_after.beat_length,
                        meter=first_after.meter,
                        sample_set=first_after.sample_set,
                        sample_index=first_after.sample_index,
                        volume=first_after.volume,
                        uninherited=True,
                        effects=first_after.effects,
                    )
                )

    for r in after:
        g_time = r.time_ms + shift
        if g_time < 0:
            k = math.ceil((-g_time - 1e-9) / r.beat_length)
            g_time += max(0, k) * r.beat_length
        selected_reds.append(
            TimingPoint(
                time_ms=g_time,
                beat_length=r.beat_length,
                meter=r.meter,
                sample_set=r.sample_set,
                sample_index=r.sample_index,
                volume=r.volume,
                uninherited=True,
                effects=r.effects,
            )
        )

    if not selected_reds:
        # Safety fallback
        r0 = orig_reds[0]
        selected_reds.append(
            TimingPoint(
                time_ms=float(plan.dest_start_ms),
                beat_length=r0.beat_length,
                meter=r0.meter,
                sample_set=r0.sample_set,
                sample_index=r0.sample_index,
                volume=r0.volume,
                uninherited=True,
                effects=r0.effects,
            )
        )

    selected_reds.sort(key=lambda tp: tp.time_ms)
    first_global_red_time = selected_reds[0].time_ms

    # Keep original greenlines inside (cut_start, cut_end] that occur >= first_global_red_time
    kept_greens: list[TimingPoint] = []
    if preserve_original_sv:
        for g in orig_greens:
            if g.time_ms < cut_start - 1e-6 or g.time_ms > cut_end + 1e-6:
                continue
            g_global = g.time_ms + shift
            if g_global < first_global_red_time - 0.5:
                # Before the shifted first redline -> already folded into initial_orig_sv if <= cut_start
                if g.time_ms >= first_red_orig_source_time - 1e-6:
                    initial_orig_sv = g.sv
                continue
            kept_greens.append(
                TimingPoint(
                    time_ms=g_global,
                    beat_length=g.beat_length,
                    meter=g.meter,
                    sample_set=g.sample_set,
                    sample_index=g.sample_index,
                    volume=g.volume,
                    uninherited=False,
                    effects=g.effects,
                )
            )
    kept_greens.sort(key=lambda tp: tp.time_ms)

    # Track's own primary BPM (longest active duration within this track)
    bpm_durs: dict[float, tuple[float, float]] = {}
    end_bound = float(max(plan.dest_end_ms, plan.last_note_global_ms))
    for idx, r in enumerate(selected_reds):
        bpm = r.bpm or 120.0
        key = round(bpm, 4)
        seg_end = selected_reds[idx + 1].time_ms if idx + 1 < len(selected_reds) else end_bound
        seg_start = max(r.time_ms, float(plan.dest_start_ms))
        dur = max(0.0, seg_end - seg_start)
        prev_dur, rep_bpm = bpm_durs.get(key, (0.0, bpm))
        bpm_durs[key] = (prev_dur + dur, rep_bpm)
    primary_bpm = max(bpm_durs.values(), key=lambda x: x[0])[1]

    return _TrackTimingExtract(
        track_index=plan.index,
        redlines=selected_reds,
        greenlines=kept_greens,
        initial_orig_sv=initial_orig_sv,
        primary_bpm=primary_bpm,
    )


def merge_charts_and_normalize_sv(
    charts: list[Chart],
    plans: list[TrackPlan],
    config: MergeConfig,
) -> tuple[list[HitObject], list[TimingPoint], float, list[float], list[str]]:
    """Merge all tracks' hit objects and timing points with 100% unified BPM*SV.

    Returns:
        (merged_hit_objects, merged_timing_points, base_bpm, track_primary_bpms, warnings)
    """
    warnings: list[str] = []
    merged_notes: list[HitObject] = []
    extracts: list[_TrackTimingExtract] = []

    for i, (chart, plan) in enumerate(zip(charts, plans)):
        # 1. Translate HitObjects cleanly
        if config.mode == "manual":
            kept, _ = filter_notes_in_window(chart.hit_objects, plan.cut_start_ms, plan.cut_end_ms)
        else:
            kept = chart.hit_objects

        for h in kept:
            merged_notes.append(
                HitObject(
                    column=h.column,
                    start_ms=h.start_ms + plan.shift_ms,
                    end_ms=(h.end_ms + plan.shift_ms) if h.end_ms is not None else None,
                    hitsound=h.hitsound,
                    hit_sample=h.hit_sample,
                )
            )

        # 2. Extract and align track redlines & greenlines
        prev_last = plans[i - 1].last_note_global_ms if i > 0 else None
        ext = _extract_track_timings(
            chart=chart,
            plan=plan,
            prev_last_note_global_ms=prev_last,
            preserve_original_sv=config.preserve_original_sv,
        )
        extracts.append(ext)

    merged_notes.sort(key=lambda h: (h.start_ms, h.column, h.tail_ms))

    # 3. Choose base_bpm = longest-duration redline BPM across the entire merged course
    if config.base_bpm is not None and config.base_bpm > 0:
        base_bpm = float(config.base_bpm)
    else:
        global_bpm_durs: dict[float, tuple[float, float]] = {}
        for ext, plan in zip(extracts, plans):
            end_bound = float(max(plan.dest_end_ms, plan.last_note_global_ms))
            for idx, r in enumerate(ext.redlines):
                bpm = r.bpm or 120.0
                key = round(bpm, 4)
                seg_end = ext.redlines[idx + 1].time_ms if idx + 1 < len(ext.redlines) else end_bound
                seg_start = max(r.time_ms, float(plan.dest_start_ms))
                dur = max(0.0, seg_end - seg_start)
                prev_dur, rep_bpm = global_bpm_durs.get(key, (0.0, bpm))
                global_bpm_durs[key] = (prev_dur + dur, rep_bpm)
        base_bpm = max(global_bpm_durs.values(), key=lambda x: x[0])[1]

    # 4. Write redlines + compensating greenlines: sv = base_bpm / section_bpm, beatLength = -100 / sv
    merged_tps: list[TimingPoint] = []
    sv_out_of_range_count = 0

    for ext in extracts:
        reds = ext.redlines
        greens = ext.greenlines
        g_idx = 0

        for r_idx, r in enumerate(reds):
            section_bpm = r.bpm or 120.0
            comp_sv = base_bpm / section_bpm
            next_r_time = reds[r_idx + 1].time_ms if r_idx + 1 < len(reds) else float("inf")

            # Emit the redline
            merged_tps.append(r)

            # Check if an original greenline coincides with this redline's timestamp (within 0.5ms)
            orig_sv_at_red = ext.initial_orig_sv if r_idx == 0 else 1.0
            while g_idx < len(greens) and greens[g_idx].time_ms <= r.time_ms + 0.5:
                if greens[g_idx].time_ms >= r.time_ms - 0.5:
                    orig_sv_at_red = greens[g_idx].sv
                g_idx += 1

            final_sv = comp_sv * orig_sv_at_red
            if final_sv < 0.1 or final_sv > 10.0:
                sv_out_of_range_count += 1

            # Emit compensating greenline immediately after the redline at identical timestamp
            merged_tps.append(
                TimingPoint(
                    time_ms=r.time_ms,
                    beat_length=-100.0 / final_sv,
                    meter=r.meter,
                    sample_set=r.sample_set,
                    sample_index=r.sample_index,
                    volume=r.volume,
                    uninherited=False,
                    effects=r.effects,
                )
            )

            # Emit all subsequent original greenlines inside this redline's section, multiplied by comp_sv
            while g_idx < len(greens) and greens[g_idx].time_ms < next_r_time - 0.5:
                g = greens[g_idx]
                g_idx += 1
                g_final_sv = comp_sv * g.sv
                if g_final_sv < 0.1 or g_final_sv > 10.0:
                    sv_out_of_range_count += 1
                merged_tps.append(
                    TimingPoint(
                        time_ms=g.time_ms,
                        beat_length=-100.0 / g_final_sv,
                        meter=g.meter,
                        sample_set=g.sample_set,
                        sample_index=g.sample_index,
                        volume=g.volume,
                        uninherited=False,
                        effects=g.effects,
                    )
                )

    if sv_out_of_range_count > 0:
        warnings.append(
            f"{sv_out_of_range_count} compensated SV point(s) fall outside osu!stable's [0.1x, 10.0x] clamp range "
            "(usually from extreme gimmick SVs or ultra-low BPM pauses)."
        )

    merged_tps.sort(key=lambda tp: (tp.time_ms, 0 if tp.uninherited else 1))
    track_primary_bpms = [ext.primary_bpm for ext in extracts]
    return merged_notes, merged_tps, base_bpm, track_primary_bpms, warnings
