"""Timeline planner for Exact Inter-Note Gap Mode & Manual Range Mode.

Guarantees:
1. Exact inter-note gap in 'gap' mode:
   (next_track.first_note_global_ms - prev_track.last_note_global_ms) == round(gap_sec * 1000)
   with 0 ms drift (including LN tails!).
2. Natural start/end fade preservation:
   - Track 0 start and Track N-1 end are never forcefully cut or faded in 'gap' mode.
   - Any intermediate track whose natural intro/outro is NOT mid-cut gets NO forced fade.
"""

from __future__ import annotations

from edelweiss_dan.models import Chart, HitObject, MergeConfig, TrackInput, TrackPlan

DEFAULT_4K_DAN_LABELS = ("01 叠", "02 技", "03 乱", "04 切")


def default_track_label(index: int, total: int) -> str:
    if total == 4 and 0 <= index < 4:
        return DEFAULT_4K_DAN_LABELS[index]
    return f"{index + 1:02d}"


def filter_notes_in_window(
    hit_objects: list[HitObject],
    cut_start_ms: int,
    cut_end_ms: int,
) -> tuple[list[HitObject], int]:
    """Keep notes fully contained within [cut_start_ms, cut_end_ms]."""
    kept: list[HitObject] = []
    dropped = 0
    for h in hit_objects:
        if h.start_ms < cut_start_ms or h.tail_ms > cut_end_ms:
            dropped += 1
            continue
        kept.append(h)
    return kept, dropped


def plan_timeline(
    charts: list[Chart],
    audio_durations_ms: list[int],
    config: MergeConfig,
) -> list[TrackPlan]:
    """Compute exact integer-millisecond TrackPlans for all tracks."""
    n = len(charts)
    if n == 0:
        raise ValueError("At least one track is required to merge.")
    if len(audio_durations_ms) != n or len(config.tracks) != n:
        raise ValueError("Mismatch between charts, audio durations, and track inputs.")

    if config.mode == "gap":
        return _plan_gap_mode(charts, audio_durations_ms, config)
    elif config.mode == "manual":
        return _plan_manual_mode(charts, audio_durations_ms, config)
    else:
        raise ValueError(f"Unsupported alignment mode: {config.mode}")


def _plan_gap_mode(
    charts: list[Chart],
    durations: list[int],
    config: MergeConfig,
) -> list[TrackPlan]:
    n = len(charts)
    gap_ms = max(0, int(round(config.gap_sec * 1000.0)))
    max_intro_ms = max(0, int(round(config.max_intro_sec * 1000.0)))
    keep_intro_ms = max(0, int(round(config.keep_intro_sec * 1000.0)))
    keep_outro_ms = max(0, int(round(config.keep_outro_sec * 1000.0)))
    fade_in_cfg = max(0, int(round(config.fade_in_sec * 1000.0)))
    fade_out_cfg = max(0, int(round(config.fade_out_sec * 1000.0)))
    overlap_ms = max(0, int(round(config.wind_overlap_sec * 1000.0)))

    first_notes = [c.first_note_ms for c in charts]
    last_notes = [c.last_note_ms for c in charts]
    eff_durations = [max(d, l_ms) for d, l_ms in zip(durations, last_notes)]

    cut_starts = [0] * n
    cut_ends = list(eff_durations)
    apply_fade_in = [False] * n
    apply_fade_out = [False] * n
    fade_in_ms = [0] * n
    fade_out_ms = [0] * n
    per_track_warnings: list[list[str]] = [[] for _ in range(n)]

    # Decide intro/outro trims for each transition boundary (i -> i+1)
    for i in range(n - 1):
        nat_outro = max(0, eff_durations[i] - last_notes[i])
        nat_intro_next = max(0, first_notes[i + 1])

        # Desired outro of track i
        if nat_outro > keep_outro_ms:
            tail_i = keep_outro_ms
            trimmed_out = True
        else:
            tail_i = nat_outro
            trimmed_out = False

        # Desired intro of track i+1
        if nat_intro_next > max_intro_ms:
            lead_next = keep_intro_ms
            trimmed_in = True
        else:
            lead_next = nat_intro_next
            trimmed_in = False

        # Prevent audio overlap collision if gap_ms is tighter than tail_i + lead_next
        if tail_i + lead_next > gap_ms:
            budget = gap_ms
            if tail_i + lead_next > 0:
                ratio = budget / float(tail_i + lead_next)
                tail_i = int(tail_i * ratio)
                lead_next = budget - tail_i
            trimmed_out = tail_i < nat_outro
            trimmed_in = lead_next < nat_intro_next
            per_track_warnings[i].append(
                f"Rest gap ({config.gap_sec:.2f}s) is tighter than natural outro+intro; "
                f"proportionally trimmed tail={tail_i}ms, next_lead={lead_next}ms to prevent audio clash."
            )

        # Apply track i outro cut
        if trimmed_out:
            cut_ends[i] = last_notes[i] + tail_i
            apply_fade_out[i] = True
            fade_out_ms[i] = min(fade_out_cfg, tail_i)
        else:
            cut_ends[i] = eff_durations[i]
            apply_fade_out[i] = False
            fade_out_ms[i] = 0

        # Apply track i+1 intro cut
        if trimmed_in:
            cut_starts[i + 1] = max(0, first_notes[i + 1] - lead_next)
            apply_fade_in[i + 1] = True
            fade_in_ms[i + 1] = min(fade_in_cfg, lead_next)
        else:
            cut_starts[i + 1] = 0
            apply_fade_in[i + 1] = False
            fade_in_ms[i + 1] = 0

    # Track 0 never forced to cut/fade intro; Track N-1 never forced to cut/fade outro
    cut_starts[0] = 0
    apply_fade_in[0] = False
    fade_in_ms[0] = 0
    cut_ends[n - 1] = eff_durations[n - 1]
    apply_fade_out[n - 1] = False
    fade_out_ms[n - 1] = 0

    plans: list[TrackPlan] = []
    for i in range(n):
        chart = charts[i]
        ti: TrackInput = config.tracks[i]
        label = ti.label or default_track_label(i, n)

        if i == 0:
            # If broken source chart has negative first note, pad leading silence so first note >= 0
            lead_pad = max(0, -first_notes[0])
            dest_start = lead_pad
            shift = dest_start - cut_starts[0]
            measured_gap = None
        else:
            prev = plans[i - 1]
            target_first_global = prev.last_note_global_ms + gap_ms
            shift = target_first_global - first_notes[i]
            dest_start = cut_starts[i] + shift
            measured_gap = target_first_global - prev.last_note_global_ms

        dest_end = dest_start + (cut_ends[i] - cut_starts[i])
        first_global = first_notes[i] + shift
        last_global = last_notes[i] + shift

        # Count kept notes (in gap mode all playable notes are strictly kept!)
        notes_kept = len(chart.hit_objects)
        ln_kept = chart.ln_count

        plans.append(
            TrackPlan(
                index=i,
                label=label,
                title=chart.title,
                artist=chart.artist,
                version=chart.version,
                source_format=chart.source_format,
                audio_duration_ms=durations[i],
                first_note_orig_ms=first_notes[i],
                last_note_orig_ms=last_notes[i],
                cut_start_ms=cut_starts[i],
                cut_end_ms=cut_ends[i],
                dest_start_ms=dest_start,
                dest_end_ms=dest_end,
                shift_ms=shift,
                apply_fade_in=apply_fade_in[i],
                fade_in_ms=fade_in_ms[i],
                apply_fade_out=apply_fade_out[i],
                fade_out_ms=fade_out_ms[i],
                first_note_global_ms=first_global,
                last_note_global_ms=last_global,
                measured_gap_from_prev_ms=measured_gap,
                dropped_notes_count=0,
                notes_kept_count=notes_kept,
                ln_kept_count=ln_kept,
                warnings=per_track_warnings[i],
            )
        )

    # Compute Reform transition wind windows between adjacent tracks
    if config.wind_enabled:
        for i in range(n - 1):
            cur = plans[i]
            nxt = plans[i + 1]
            tail_avail = max(0, cur.dest_end_ms - cur.last_note_global_ms)
            lead_avail = max(0, nxt.first_note_global_ms - nxt.dest_start_ms)

            # Overlap cleanly with the outro fade-out and next intro fade-in without drowning playable notes
            ov_left = min(overlap_ms, tail_avail) if tail_avail > 0 else min(overlap_ms // 2, 250)
            ov_right = min(overlap_ms, lead_avail) if lead_avail > 0 else min(overlap_ms // 2, 250)

            w_start = max(cur.dest_start_ms, cur.dest_end_ms - ov_left)
            w_end = min(nxt.dest_end_ms, nxt.dest_start_ms + ov_right)
            if w_end > w_start + 100:
                cur.wind_after_start_ms = w_start
                cur.wind_after_end_ms = w_end

    return plans


def _plan_manual_mode(
    charts: list[Chart],
    durations: list[int],
    config: MergeConfig,
) -> list[TrackPlan]:
    n = len(charts)
    fade_in_default = max(0, int(round(config.fade_in_sec * 1000.0)))
    fade_out_default = max(0, int(round(config.fade_out_sec * 1000.0)))
    overlap_ms = max(0, int(round(config.wind_overlap_sec * 1000.0)))
    default_wind_ms = max(0, int(round(config.gap_sec * 1000.0)))

    plans: list[TrackPlan] = []

    for i in range(n):
        chart = charts[i]
        ti = config.tracks[i]
        label = ti.label or default_track_label(i, n)
        dur = max(durations[i], chart.last_note_ms)

        cut_start = max(0, int(ti.cut_start_ms) if ti.cut_start_ms is not None else 0)
        cut_end = int(ti.cut_end_ms) if ti.cut_end_ms is not None else dur
        if cut_end <= cut_start:
            raise ValueError(
                f"Track {i + 1} ('{chart.title}'): cut_end_ms ({cut_end}) must be > cut_start_ms ({cut_start})."
            )

        kept_notes, dropped = filter_notes_in_window(chart.hit_objects, cut_start, cut_end)
        warnings: list[str] = []
        if dropped > 0:
            warnings.append(f"Manual range [{cut_start}ms, {cut_end}ms] dropped {dropped} out-of-range notes.")

        first_orig = min((h.start_ms for h in kept_notes), default=cut_start)
        last_orig = max((h.tail_ms for h in kept_notes), default=cut_start)

        if ti.fade_in_ms is not None:
            f_in = max(0, int(ti.fade_in_ms))
        else:
            f_in = min(fade_in_default, cut_end - cut_start) if (cut_start > 0 and i > 0) else 0

        if ti.fade_out_ms is not None:
            f_out = max(0, int(ti.fade_out_ms))
        else:
            f_out = min(fade_out_default, cut_end - cut_start) if (cut_end < dur and i < n - 1) else 0

        if i == 0:
            dest_start = 0
        else:
            prev = plans[i - 1]
            prev_ti = config.tracks[i - 1]
            wind_dur = (
                max(0, int(prev_ti.wind_after_ms))
                if prev_ti.wind_after_ms is not None
                else default_wind_ms
            )
            if config.wind_enabled and wind_dur > 0:
                eff_ov = min(overlap_ms, wind_dur // 2)
                w_start = max(prev.dest_start_ms, prev.dest_end_ms - eff_ov)
                w_end = w_start + wind_dur
                prev.wind_after_start_ms = w_start
                prev.wind_after_end_ms = w_end
                dest_start = max(prev.dest_end_ms, w_end - eff_ov)
            else:
                dest_start = prev.dest_end_ms + wind_dur

        shift = dest_start - cut_start
        dest_end = dest_start + (cut_end - cut_start)
        first_global = first_orig + shift
        last_global = last_orig + shift
        measured_gap = None if i == 0 else (first_global - plans[i - 1].last_note_global_ms)

        plans.append(
            TrackPlan(
                index=i,
                label=label,
                title=chart.title,
                artist=chart.artist,
                version=chart.version,
                source_format=chart.source_format,
                audio_duration_ms=durations[i],
                first_note_orig_ms=first_orig,
                last_note_orig_ms=last_orig,
                cut_start_ms=cut_start,
                cut_end_ms=cut_end,
                dest_start_ms=dest_start,
                dest_end_ms=dest_end,
                shift_ms=shift,
                apply_fade_in=f_in > 0,
                fade_in_ms=f_in,
                apply_fade_out=f_out > 0,
                fade_out_ms=f_out,
                first_note_global_ms=first_global,
                last_note_global_ms=last_global,
                measured_gap_from_prev_ms=measured_gap,
                dropped_notes_count=dropped,
                notes_kept_count=len(kept_notes),
                ln_kept_count=sum(1 for h in kept_notes if h.is_ln),
                warnings=warnings,
            )
        )

    return plans
