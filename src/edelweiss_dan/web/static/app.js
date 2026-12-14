/* Edelweiss 4K Dan Merger · Minimalist Frontend Controller */
(function () {
  'use strict';

  const DEFAULT_4K_SLOTS_ZH = ['01 叠', '02 技', '03 乱', '04 切'];
  const DEFAULT_4K_SLOTS_EN = ['01 Jack', '02 Tech', '03 Stream', '04 Speed'];
  const SLOT_COLORS = ['#8fb4f0', '#79d4b5', '#c5a3f5', '#f0b86c', '#f28ba8', '#7ac7e8'];

  const I18N = {
    zh: {
      badge_engine: '0ms 采样级同步',
      subtitle: '4K 音游段位自动合谱工具 · 兼容 osu!mania (.osz) & Malody (.mcz)',
      sec1_title: '1. 单曲队列与休息段模式',
      sec1_desc: '按顺序导入 4 首（叠 / 技 / 乱 / 切）或任意首数，支持 .osz / .mcz 混合与包内多难度倍速选择',
      mode_gap: '键间精确间隔 (推荐)',
      mode_manual: '手动区间模式',
      lbl_gap: '段间键距',
      hint_gap: '上首尾键 → 下首首键间隔',
      lbl_max_intro: '前奏超过即裁',
      hint_max_intro: '仅下首前奏超此值才裁切',
      lbl_keep_intro: '裁后保留前奏',
      hint_keep_intro: '触发裁切时留首键前几秒+淡入',
      lbl_keep_outro: '尾键后留余音',
      hint_keep_outro: '上首尾键后最多留几秒+淡出',
      gap_note: '以上仅作用于曲目衔接处（第 1 首开头、末首结尾原样保留）；未超过阈值未触发裁切时保持自然起止，不强行加淡入/淡出。',
      manual_hint: '手动区间模式：可在每首单曲卡片中精确填写裁切起止点（秒）、淡入淡出及后段风声时长。',
      drop_title: '+ 拖拽或点击导入 .osz / .mcz 单曲（支持一次多选）',
      drop_sub: '第 1 首开头、末首结尾及未发生中途裁切的单曲将保持完整自然起止，不强行淡入淡出',
      sec2_title: '2. Reform 段间风声过渡',
      sec2_desc: '内置 MIT 洁净默认风声，也可上传自定义风声；自动交叉淡化延展/裁剪并轻度叠加防爆音',
      wind_enable: '启用段间风声',
      lbl_wind_src: '风声素材',
      btn_upload_wind: '上传自定义风声',
      wind_default: '当前：内置 Reform 默认风声',
      lbl_crossfade: '前后叠加 Crossfade',
      lbl_wind_gain: '风声音量增益',
      sec3_title: '3. 导出前自动体检与同步报告',
      sec3_desc: '核验 0 负时间戳、0 坏 LN、0 同轨同毫秒重叠，并输出精准起止时间、等效 BPM 与 KPS/NPS',
      btn_preview_plan: '试算时间轴与体检',
      audit_empty: '导入至少 1 首 4K 谱面后，点击「试算时间轴与体检」或直接点击导出即可查看完整同步报告。',
      lbl_timeline: '全段音频与风声时间轴',
      lbl_nps_curve: '全段 NPS / KPS 密度分布',
      th_slot: '段位曲目',
      th_span: '精准起止',
      th_gap: '实测键距',
      th_sv: '原 BPM × SV',
      th_eff: '等效 BPM',
      th_fade: '淡入/淡出',
      th_lufs: '响度对齐',
      th_kps: '物量 / KPS',
      sec4_title: '4. 段位曲绘与一键调色',
      sec4_desc: '未上传时自动回退取第 1 首曲绘；支持一键降饱和度（调灰）与调暗亮度',
      btn_dan_preset: '一键暗灰风',
      cover_upload_title: '点击上传自定义段位封面图',
      cover_upload_sub: '支持 JPG / PNG / WebP · 实时预览降饱和度与调暗效果',
      cover_default: '未上传（将自动使用第 1 首背景）',
      btn_remove: '移除',
      lbl_desat: '降饱和度（调灰）',
      lbl_bright: '画面亮度（调暗）',
      sec5_title: '5. 谱面元数据与一键打包',
      sec5_desc: '导出可直接双击导入 osu! / Malody 的标准 UTF-8 .osz 包',
      lbl_version: 'Version（难度名，如 8th Dan / ~ EXTRA - DELTA ~）',
      lbl_base_bpm: '流速基准 BPM（留空自动）',
      lbl_audio_fmt: '统一输出格式',
      lbl_audio_bitrate: '统一输出码率',
      lbl_target_lufs: '目标统一响度',
      chk_normalize: '自动统一各曲响度（BS.1770 LUFS 线性增益，保留动态细节免去 AU 手调）',
      chk_preserve_sv: '保留并叠乘原谱绿线 SV（全段 BPM × SV == base_bpm）',
      chk_breaks: '在休息段写入 osu! Break 休息标记（传统段位默认关闭）',
      btn_merge: '开始合谱并打包导出 .osz',
      footer_license: 'MIT 开源协议 · 44.1kHz PCM 采样级 0ms 合谱引擎',
      footer_store: '雪绒花店 · edelweissstore.com',
      footer_github: 'GitHub 开源仓库',
    },
    en: {
      badge_engine: '0ms Sample-Exact Sync',
      subtitle: 'Open-Source 4K Dan Course Merger · osu!mania (.osz) & Malody (.mcz)',
      sec1_title: '1. Track Queue & Rest-Gap Mode',
      sec1_desc: 'Import 4 tracks (Jack / Tech / Stream / Speed) or any count; mix .osz & .mcz and pick rate difficulties',
      mode_gap: 'Exact Inter-Note Gap (Recommended)',
      mode_manual: 'Manual Range Mode',
      lbl_gap: 'Inter-Note Gap',
      hint_gap: 'Prev last note → next first note',
      lbl_max_intro: 'Trim Intro If Over',
      hint_max_intro: 'Only cut next intro if longer',
      lbl_keep_intro: 'Kept Intro Length',
      hint_keep_intro: 'Kept before 1st note + fade-in',
      lbl_keep_outro: 'Max Outro Tail',
      hint_keep_outro: 'Max audio after last note + fade',
      gap_note: 'Applies only between tracks (Track 1 start & last track end stay untouched); uncut natural intros/outros are never faded.',
      manual_hint: 'Manual Range Mode: configure exact cut start/end (sec), fade durations, and rest wind per track.',
      drop_title: '+ Drop or Click to Import .osz / .mcz Archives (Multi-select supported)',
      drop_sub: 'Track 1 start, last track end, and uncut natural intros/outros are never forcefully faded',
      sec2_title: '2. Reform Transition Wind',
      sec2_desc: 'Built-in MIT ambient wind or custom upload; auto equal-power loop/trim & smooth crossfade',
      wind_enable: 'Enable Wind Transition',
      lbl_wind_src: 'Wind Source',
      btn_upload_wind: 'Upload Custom Wind',
      wind_default: 'Active: Built-in Reform Ambient Wind',
      lbl_crossfade: 'Crossfade Overlap',
      lbl_wind_gain: 'Wind Gain',
      sec3_title: '3. Pre-Export Health Check & Sync Report',
      sec3_desc: 'Verifies 0 negative timestamps, 0 bad LNs, 0 same-column overlaps + exact timing, SV & KPS stats',
      btn_preview_plan: 'Preview Timeline & Check',
      audit_empty: 'Import at least 1 valid 4K chart, then click "Preview Timeline & Check" or export directly.',
      lbl_timeline: 'Full Course Audio & Wind Timeline',
      lbl_nps_curve: 'Course NPS / KPS Density Curve',
      th_slot: 'Track',
      th_span: 'Start -> End',
      th_gap: 'Measured Gap',
      th_sv: 'BPM x SV',
      th_eff: 'Eff. BPM',
      th_fade: 'Fade In/Out',
      th_lufs: 'Loudness',
      th_kps: 'Notes / KPS',
      sec4_title: '4. Cover Artwork & Tone',
      sec4_desc: 'Falls back to Track 1 BG if omitted; supports 1-click desaturate & dim',
      btn_dan_preset: 'Dark Grey Preset',
      cover_upload_title: 'Click to Upload Custom Dan Cover',
      cover_upload_sub: 'JPG / PNG / WebP · Live desaturation & brightness preview',
      cover_default: 'None uploaded (auto uses Track 1 background)',
      btn_remove: 'Remove',
      lbl_desat: 'Desaturate (Grey)',
      lbl_bright: 'Brightness (Dim)',
      sec5_title: '5. Metadata & Export .osz',
      sec5_desc: 'Packages standard UTF-8 osu! v14 .osz ready for osu! & Malody',
      lbl_version: 'Version (e.g. 8th Dan / ~ EXTRA - DELTA ~)',
      lbl_base_bpm: 'Base BPM (Blank = Auto)',
      lbl_audio_fmt: 'Unified Output Format',
      lbl_audio_bitrate: 'Unified Output Bitrate',
      lbl_target_lufs: 'Target Loudness',
      chk_normalize: 'Auto-normalize track loudness (BS.1770 LUFS linear gain, zero dynamic squashing)',
      chk_preserve_sv: 'Multiply & preserve original greenline SVs (BPM * SV == base_bpm)',
      chk_breaks: 'Insert osu! Break periods during rest gaps (off by default)',
      btn_merge: 'Merge & Export .osz',
      footer_license: 'MIT Open Source · 44.1kHz Sample-Exact 0ms Engine',
      footer_store: 'Edelweiss Store · edelweissstore.com',
      footer_github: 'GitHub Repository',
    }
  };

  const state = {
    lang: 'zh',
    sessionId: null,
    mode: 'gap',
    tracks: [], // { track_id, filename, entries, selectedEntry, cutStartSec, cutEndSec, fadeInSec, fadeOutSec, windAfterSec, audioOffsetMs }
    hasCustomWind: false,
    hasCustomCover: false,
    coverObjectUrl: null,
    lastPlan: null,
  };

  const $ = (id) => document.getElementById(id);

  function slotLabel(idx, total) {
    if (total === 4 && idx < 4) {
      return state.lang === 'zh' ? DEFAULT_4K_SLOTS_ZH[idx] : DEFAULT_4K_SLOTS_EN[idx];
    }
    return String(idx + 1).padStart(2, '0');
  }

  function fmtMs(ms) {
    if (ms == null || isNaN(ms)) return '—';
    const sign = ms < 0 ? '-' : '';
    const v = Math.abs(Math.round(ms));
    const m = Math.floor(v / 60000);
    const s = ((v % 60000) / 1000).toFixed(3).padStart(6, '0');
    return `${sign}${String(m).padStart(2, '0')}:${s}`;
  }

  function escapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function applyLang() {
    const dict = I18N[state.lang];
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const k = el.getAttribute('data-i18n');
      if (dict[k]) el.textContent = dict[k];
    });
    renderTracks();
  }

  async function init() {
    try {
      const h = await fetch('api/health').then((r) => r.json());
      const badge = $('engineStatus');
      if (h.ffmpeg_available) {
        badge.textContent = `FFmpeg Ready · v${h.version}`;
        badge.className = 'pill ok mono';
      } else {
        badge.textContent = 'FFmpeg Missing';
        badge.className = 'pill err mono';
      }
    } catch {
      $('engineStatus').textContent = 'API Offline';
      $('engineStatus').className = 'pill err mono';
    }

    const s = await fetch('api/sessions', { method: 'POST' }).then((r) => r.json());
    state.sessionId = s.session_id;
  }

  function getSelectedEntry(track) {
    return track.entries.find((e) => e.entry_id === track.selectedEntry) || track.entries[0];
  }

  async function uploadFiles(fileList) {
    if (!state.sessionId) await init();
    const files = Array.from(fileList || []);
    if (!files.length) return;

    const dz = $('trackDropzone');
    const origTitle = dz.querySelector('.dropzone-title').textContent;
    dz.querySelector('.dropzone-title').textContent = state.lang === 'zh'
      ? `正在解包分析 ${files.length} 个谱面压缩包...`
      : `Inspecting ${files.length} archive(s)...`;

    for (const file of files) {
      const fd = new FormData();
      fd.append('file', file);
      try {
        const resp = await fetch(`api/sessions/${state.sessionId}/tracks`, { method: 'POST', body: fd });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || resp.statusText);
        const defEntry = data.entries.find((e) => e.entry_id === data.default_entry) || data.entries[0];
        state.tracks.push({
          track_id: data.track_id,
          filename: data.filename,
          entries: data.entries,
          selectedEntry: data.default_entry,
          cutStartSec: 0,
          cutEndSec: defEntry && defEntry.audio_duration_ms ? +(defEntry.audio_duration_ms / 1000).toFixed(2) : '',
          fadeInSec: '',
          fadeOutSec: '',
          windAfterSec: 3.0,
          audioOffsetMs: 0,
        });
      } catch (err) {
        alert(`${file.name}: ${err.message}`);
      }
    }

    dz.querySelector('.dropzone-title').textContent = origTitle;
    renderTracks();
    if (state.tracks.length > 0) {
      runPlanPreview();
    }
  }

  function renderTracks() {
    const list = $('trackList');
    if (!state.tracks.length) {
      list.innerHTML = '';
      return;
    }
    const n = state.tracks.length;
    list.innerHTML = state.tracks.map((t, idx) => {
      const entry = getSelectedEntry(t);
      const color = SLOT_COLORS[idx % SLOT_COLORS.length];
      const slot = slotLabel(idx, n);
      const isMc = entry && entry.source_format === 'mc';
      const fmtClass = isMc ? 'fmt-mc' : 'fmt-osu';
      const fmtText = isMc ? 'MCZ' : 'OSZ';
      const durText = entry && entry.audio_duration_ms ? fmtMs(entry.audio_duration_ms) : 'n/a';
      const bpmText = entry
        ? (entry.bpm_min === entry.bpm_max ? `${entry.primary_bpm} BPM` : `${entry.bpm_min}–${entry.bpm_max} BPM`)
        : '—';
      const offsetChip = isMc ? `<span class="meta-chip mono">offset ${entry.sound_offset_ms}ms</span>` : '';
      const warnChip = entry && entry.warning
        ? `<span class="meta-chip" style="color:var(--warn);border-color:rgba(240,184,108,0.35);">! ${escapeHtml(entry.warning)}</span>`
        : '';

      const diffOptions = t.entries.map((e) => {
        const tag = e.is_valid_4k ? '' : '[非4K/不可用] ';
        const bpmS = e.primary_bpm ? `${e.primary_bpm} BPM` : '';
        const audS = e.audio_entry ? e.audio_entry.split('/').pop() : 'no-audio';
        return `<option value="${escapeHtml(e.entry_id)}" ${e.entry_id === t.selectedEntry ? 'selected' : ''} ${e.is_valid_4k ? '' : 'disabled'}>
          ${escapeHtml(tag + e.version)} · ${bpmS} · ${e.note_count} notes (${escapeHtml(audS)})
        </option>`;
      }).join('');

      const manualHtml = state.mode === 'manual' ? `
        <div class="manual-grid grid-4">
          <div class="field">
            <span class="lbl">${state.lang === 'zh' ? '裁切起点 (s)' : 'Cut Start (s)'}</span>
            <input class="input mono" type="number" step="0.1" min="0" value="${t.cutStartSec}" data-idx="${idx}" data-field="cutStartSec" />
          </div>
          <div class="field">
            <span class="lbl">${state.lang === 'zh' ? '裁切终点 (s)' : 'Cut End (s)'}</span>
            <input class="input mono" type="number" step="0.1" min="0.1" value="${t.cutEndSec}" data-idx="${idx}" data-field="cutEndSec" />
          </div>
          <div class="field">
            <span class="lbl">${state.lang === 'zh' ? '淡入 / 淡出 (s)' : 'Fade In / Out'}</span>
            <div style="display:flex;gap:4px;">
              <input class="input mono" type="number" step="0.1" min="0" placeholder="in" value="${t.fadeInSec}" data-idx="${idx}" data-field="fadeInSec" />
              <input class="input mono" type="number" step="0.1" min="0" placeholder="out" value="${t.fadeOutSec}" data-idx="${idx}" data-field="fadeOutSec" />
            </div>
          </div>
          <div class="field">
            <span class="lbl">${idx === n - 1 ? (state.lang === 'zh' ? '末曲无后段风声' : 'Last Track') : (state.lang === 'zh' ? '后段风声 (s)' : 'Wind After (s)')}</span>
            <input class="input mono" type="number" step="0.1" min="0" value="${idx === n - 1 ? 0 : t.windAfterSec}" ${idx === n - 1 ? 'disabled' : ''} data-idx="${idx}" data-field="windAfterSec" />
          </div>
        </div>` : '';

      return `
        <div class="track-card">
          <div class="track-top">
            <div class="track-left">
              <span class="slot-tag mono" style="background:${color}24;color:${color};border:1px solid ${color}44;">${escapeHtml(slot)}</span>
              <span class="fmt-tag mono ${fmtClass}">${fmtText}</span>
              <span class="track-name" title="${escapeHtml(t.filename)}">${escapeHtml(entry ? `${entry.artist} - ${entry.title}` : t.filename)}</span>
            </div>
            <div class="icon-btns">
              <button type="button" class="icon-btn" data-move="${idx}:-1" title="上移">▲</button>
              <button type="button" class="icon-btn" data-move="${idx}:1" title="下移">▼</button>
              <button type="button" class="icon-btn danger" data-remove="${idx}" title="删除">✕</button>
            </div>
          </div>
          <select class="input" data-diff-idx="${idx}">${diffOptions}</select>
          <div class="track-meta-row">
            <span class="meta-chip mono">${bpmText}</span>
            <span class="meta-chip mono">${durText}</span>
            <span class="meta-chip mono">First ${entry ? fmtMs(entry.first_note_ms) : '—'} · Last ${entry ? fmtMs(entry.last_note_ms) : '—'}</span>
            <span class="meta-chip mono">LN ${entry ? entry.ln_count : 0}</span>
            ${offsetChip}
            ${warnChip}
          </div>
          ${manualHtml}
        </div>`;
    }).join('');

    // Wire events inside track list
    list.querySelectorAll('select[data-diff-idx]').forEach((sel) => {
      sel.addEventListener('change', () => {
        const i = Number(sel.dataset.diffIdx);
        state.tracks[i].selectedEntry = sel.value;
        const e = getSelectedEntry(state.tracks[i]);
        if (e && e.audio_duration_ms) {
          state.tracks[i].cutEndSec = +(e.audio_duration_ms / 1000).toFixed(2);
        }
        renderTracks();
        runPlanPreview();
      });
    });

    list.querySelectorAll('button[data-move]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const [iStr, dStr] = btn.dataset.move.split(':');
        const i = Number(iStr), j = i + Number(dStr);
        if (j < 0 || j >= state.tracks.length) return;
        [state.tracks[i], state.tracks[j]] = [state.tracks[j], state.tracks[i]];
        renderTracks();
        runPlanPreview();
      });
    });

    list.querySelectorAll('button[data-remove]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const i = Number(btn.dataset.remove);
        const removed = state.tracks.splice(i, 1)[0];
        if (removed && state.sessionId) {
          fetch(`api/sessions/${state.sessionId}/tracks/${removed.track_id}`, { method: 'DELETE' }).catch(() => {});
        }
        renderTracks();
        if (state.tracks.length) runPlanPreview();
        else {
          $('auditPanel').classList.add('hidden');
          $('auditEmpty').classList.remove('hidden');
        }
      });
    });

    list.querySelectorAll('input[data-field]').forEach((inp) => {
      inp.addEventListener('change', () => {
        const i = Number(inp.dataset.idx);
        const f = inp.dataset.field;
        state.tracks[i][f] = inp.value === '' ? '' : Number(inp.value);
      });
    });
  }

  function buildPayload() {
    const n = state.tracks.length;
    const baseBpmRaw = $('baseBpm').value.trim();
    return {
      tracks: state.tracks.map((t, i) => ({
        track_id: t.track_id,
        chart_entry: t.selectedEntry,
        label: slotLabel(i, n),
        cut_start_ms: state.mode === 'manual' && t.cutStartSec !== '' ? Math.round(Number(t.cutStartSec) * 1000) : null,
        cut_end_ms: state.mode === 'manual' && t.cutEndSec !== '' ? Math.round(Number(t.cutEndSec) * 1000) : null,
        fade_in_ms: state.mode === 'manual' && t.fadeInSec !== '' ? Math.round(Number(t.fadeInSec) * 1000) : null,
        fade_out_ms: state.mode === 'manual' && t.fadeOutSec !== '' ? Math.round(Number(t.fadeOutSec) * 1000) : null,
        wind_after_ms: state.mode === 'manual' && t.windAfterSec !== '' ? Math.round(Number(t.windAfterSec) * 1000) : null,
        audio_offset_ms: Number(t.audioOffsetMs) || 0,
      })),
      mode: state.mode,
      gap_sec: Number($('gapSec').value) || 5.0,
      max_intro_sec: Number($('maxIntroSec').value) || 3.0,
      keep_intro_sec: Number($('keepIntroSec').value) || 2.0,
      keep_outro_sec: Number($('keepOutroSec').value) || 2.0,
      fade_in_sec: 1.5,
      fade_out_sec: 1.5,
      wind_enabled: $('windEnabled').checked,
      wind_overlap_sec: Number($('windOverlap').value),
      wind_gain_db: Number($('windGain').value),
      base_bpm: baseBpmRaw ? Number(baseBpmRaw) : null,
      preserve_original_sv: $('preserveSv').checked,
      cover_desaturate: Number($('coverDesat').value) / 100.0,
      cover_brightness: Number($('coverBright').value) / 100.0,
      title: $('metaTitle').value.trim() || 'Edelweiss 4K Dan Course',
      artist: $('metaArtist').value.trim() || 'Various Artists',
      creator: $('metaCreator').value.trim() || 'Edelweiss',
      version: $('metaVersion').value.trim() || '4K Dan (Marathon)',
      od: Number($('metaOd').value),
      hp: Number($('metaHp').value),
      audio_format: $('audioFormat').value,
      audio_bitrate_kbps: Number($('audioBitrate').value) || 192,
      normalize_loudness: $('normalizeLoudness').checked,
      target_lufs: Number($('targetLufs').value) || -12.0,
      include_breaks: $('includeBreaks').checked,
    };
  }

  function renderAudit(report, plans) {
    $('auditEmpty').classList.add('hidden');
    $('auditPanel').classList.remove('hidden');

    const badges = [
      { ok: report.negative_timestamps === 0, txt: `${report.negative_timestamps} 负时间戳` },
      { ok: report.bad_lns === 0, txt: `${report.bad_lns} 坏 LN` },
      { ok: report.same_column_overlaps === 0, txt: `${report.same_column_overlaps} 同轨重叠` },
      { ok: report.max_sv_drift_bpm < 0.01, txt: `Base ${report.base_bpm.toFixed(2)} BPM · SV 漂移 ${report.max_sv_drift_bpm.toFixed(4)}` },
    ];
    $('healthBadges').innerHTML = badges.map((b) =>
      `<span class="pill mono ${b.ok ? 'ok' : 'err'}">${b.ok ? '✓' : '✕'} ${b.txt}</span>`
    ).join('');

    $('courseSummary').textContent =
      `${fmtMs(report.total_duration_ms)} · ${report.total_objects.toLocaleString()} obj (LN ${report.ln_ratio_pct.toFixed(1)}%)`;
    $('kpsHeadline').textContent =
      `Avg ${report.avg_kps.toFixed(2)} KPS · Peak 1s ${report.peak_kps.toFixed(1)} KPS`;

    // Timeline bar
    const totalMs = Math.max(1, report.total_duration_ms);
    const segs = [];
    report.tracks.forEach((t, i) => {
      const dur = Math.max(1, t.audio_end_ms - t.audio_start_ms);
      const color = SLOT_COLORS[i % SLOT_COLORS.length];
      segs.push(`<div class="tl-seg" style="width:${(dur / totalMs) * 100}%;background:${color}30;color:${color};" title="${escapeHtml(t.label)}: ${fmtMs(t.audio_start_ms)} - ${fmtMs(t.audio_end_ms)}">${escapeHtml(t.label)}</div>`);
      if (i < report.tracks.length - 1) {
        const rest = Math.max(0, report.tracks[i + 1].audio_start_ms - t.audio_end_ms);
        if (rest > 0) {
          segs.push(`<div class="tl-seg tl-wind" style="width:${Math.max(1.8, (rest / totalMs) * 100)}%;" title="Wind / Rest ${(rest / 1000).toFixed(2)}s">~</div>`);
        }
      }
    });
    $('timelineBar').innerHTML = segs.join('');

    // NPS sparkline canvas
    drawNpsSparkline(report.nps_timeline || []);

    // Per-track table
    $('auditTableBody').innerHTML = report.tracks.map((t) => {
      const gapCell = t.measured_gap_ms == null
        ? '—'
        : `${(t.measured_gap_ms / 1000).toFixed(3)}s ${t.gap_error_ms != null ? `(${t.gap_error_ms >= 0 ? '+' : ''}${t.gap_error_ms}ms)` : ''}`;
      const fadeCell = `${t.apply_fade_in ? '淡入' : '自然'} / ${t.apply_fade_out ? '淡出' : '自然'}`;
      const lufsCell = t.measured_lufs != null
        ? `${t.measured_lufs.toFixed(1)} (${t.applied_gain_db >= 0 ? '+' : ''}${(t.applied_gain_db || 0).toFixed(1)}dB)`
        : '—';
      return `<tr>
        <td style="font-family:var(--font-sans);font-weight:600;">${escapeHtml(t.label)}</td>
        <td style="color:var(--text-muted);">${fmtMs(t.audio_start_ms)}–${fmtMs(t.audio_end_ms)}</td>
        <td style="color:${t.gap_error_ms === 0 ? 'var(--ok)' : 'var(--accent-bright)'};">${gapCell}</td>
        <td>${t.primary_bpm.toFixed(1)} × ${t.compensation_sv.toFixed(4)}</td>
        <td>${t.effective_bpm.toFixed(2)}</td>
        <td style="font-family:var(--font-sans);color:var(--text-muted);">${fadeCell}</td>
        <td style="color:var(--text-muted);">${lufsCell}</td>
        <td>${t.note_count} / ${t.avg_kps.toFixed(1)}</td>
      </tr>`;
    }).join('');

    // Errors / warnings
    const msgs = [];
    if (report.errors && report.errors.length) {
      msgs.push(`<div class="alert-box alert-err"><strong>体检未通过：</strong><br/>${report.errors.map(escapeHtml).join('<br/>')}</div>`);
    }
    if (report.warnings && report.warnings.length) {
      msgs.push(`<div class="alert-box alert-warn"><strong>提示：</strong><br/>${report.warnings.map(escapeHtml).join('<br/>')}</div>`);
    }
    $('auditMessages').innerHTML = msgs.join('');
  }

  function drawNpsSparkline(values) {
    const canvas = $('npsCanvas');
    const ctx = canvas.getContext('2d');
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (!values.length) return;
    const maxV = Math.max(1, ...values);
    const barW = w / values.length;

    ctx.beginPath();
    ctx.moveTo(0, h);
    values.forEach((v, i) => {
      const x = (i + 0.5) * barW;
      const y = h - (v / maxV) * (h - 6) - 2;
      ctx.lineTo(x, y);
    });
    ctx.lineTo(w, h);
    ctx.closePath();
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, 'rgba(143, 180, 240, 0.45)');
    grad.addColorStop(1, 'rgba(143, 180, 240, 0.04)');
    ctx.fillStyle = grad;
    ctx.fill();

    ctx.beginPath();
    values.forEach((v, i) => {
      const x = (i + 0.5) * barW;
      const y = h - (v / maxV) * (h - 6) - 2;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = '#a9bde0';
    ctx.lineWidth = 1.6;
    ctx.stroke();
  }

  async function runPlanPreview() {
    if (!state.tracks.length || !state.sessionId) return;
    const btn = $('btnRunPlan');
    btn.disabled = true;
    try {
      const resp = await fetch(`api/sessions/${state.sessionId}/plan`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildPayload()),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || resp.statusText);
      state.lastPlan = data;
      renderAudit(data.report, data.plans);
    } catch (err) {
      $('auditEmpty').classList.add('hidden');
      $('auditPanel').classList.remove('hidden');
      $('auditMessages').innerHTML = `<div class="alert-box alert-err">${escapeHtml(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  }

  async function runMergeAndExport() {
    if (!state.tracks.length) {
      alert(state.lang === 'zh' ? '请先导入至少 1 首 4K 谱面 (.osz / .mcz)' : 'Please import at least one 4K archive first.');
      return;
    }
    const btn = $('btnMergeExport');
    const resBox = $('exportResult');
    btn.disabled = true;
    btn.textContent = state.lang === 'zh' ? '正在采样级解码混音并编码导出，请稍候...' : 'Decoding PCM, mixing & encoding .osz...';
    resBox.className = 'hidden';

    try {
      const resp = await fetch(`api/sessions/${state.sessionId}/merge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildPayload()),
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || resp.statusText);

      renderAudit(data.report);
      const mb = (data.size_bytes / (1024 * 1024)).toFixed(2);
      resBox.className = 'alert-box alert-ok';
      resBox.innerHTML = `
        <strong>✓ ${state.lang === 'zh' ? '段位合谱打包完成！' : 'Dan course packaged!'}</strong><br/>
        <span class="mono">${escapeHtml(data.filename)} (${mb} MB · ${escapeHtml(data.audio_filename)})</span><br/>
        <a href="${escapeHtml(data.download_url)}" download="${escapeHtml(data.filename)}" style="display:inline-block;margin-top:6px;font-weight:600;">
          ↓ ${state.lang === 'zh' ? '点击下载 .osz 文件' : 'Download .osz Archive'}
        </a>`;

      // Trigger automatic browser download
      const a = document.createElement('a');
      a.href = data.download_url;
      a.download = data.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch (err) {
      resBox.className = 'alert-box alert-err';
      resBox.textContent = err.message;
    } finally {
      btn.disabled = false;
      btn.textContent = I18N[state.lang].btn_merge;
    }
  }

  function updateCoverPreviewCss() {
    const d = Number($('coverDesat').value);
    const b = Number($('coverBright').value);
    $('coverDesatVal').textContent = `${d}%`;
    $('coverBrightVal').textContent = `${b}%`;
    $('coverImg').style.filter = `saturate(${100 - d}%) brightness(${b}%)`;
  }

  // ---------- Event Wiring ----------
  $('langToggle').addEventListener('click', () => {
    state.lang = state.lang === 'zh' ? 'en' : 'zh';
    applyLang();
  });

  $('btnModeGap').addEventListener('click', () => {
    state.mode = 'gap';
    $('btnModeGap').classList.add('active');
    $('btnModeManual').classList.remove('active');
    $('gapParams').classList.remove('hidden');
    $('manualHint').classList.add('hidden');
    renderTracks();
    if (state.tracks.length) runPlanPreview();
  });

  $('btnModeManual').addEventListener('click', () => {
    state.mode = 'manual';
    $('btnModeManual').classList.add('active');
    $('btnModeGap').classList.remove('active');
    $('gapParams').classList.add('hidden');
    $('manualHint').classList.remove('hidden');
    renderTracks();
  });

  // Track dropzone
  const dz = $('trackDropzone');
  const fi = $('trackFileInput');
  dz.addEventListener('click', () => fi.click());
  fi.addEventListener('change', () => { uploadFiles(fi.files); fi.value = ''; });
  dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
  dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
  dz.addEventListener('drop', (e) => {
    e.preventDefault();
    dz.classList.remove('dragover');
    if (e.dataTransfer && e.dataTransfer.files) uploadFiles(e.dataTransfer.files);
  });

  // Wind controls
  $('windOverlap').addEventListener('input', (e) => {
    $('windOverlapVal').textContent = `${Number(e.target.value).toFixed(2)} s`;
  });
  $('windGain').addEventListener('input', (e) => {
    const v = Number(e.target.value);
    $('windGainVal').textContent = `${v > 0 ? '+' : ''}${v} dB`;
  });
  $('btnUploadWind').addEventListener('click', () => $('windFileInput').click());
  $('windFileInput').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file || !state.sessionId) return;
    const fd = new FormData();
    fd.append('file', file);
    const resp = await fetch(`api/sessions/${state.sessionId}/wind`, { method: 'POST', body: fd });
    const data = await resp.json();
    if (!resp.ok) return alert(data.detail || 'Upload failed');
    state.hasCustomWind = true;
    $('windFileLabel').textContent = `${state.lang === 'zh' ? '自定义风声：' : 'Custom: '}${data.filename}`;
    $('btnResetWind').classList.remove('hidden');
    e.target.value = '';
  });
  $('btnResetWind').addEventListener('click', async () => {
    if (!state.sessionId) return;
    await fetch(`api/sessions/${state.sessionId}/wind`, { method: 'DELETE' });
    state.hasCustomWind = false;
    $('windFileLabel').textContent = I18N[state.lang].wind_default;
    $('btnResetWind').classList.add('hidden');
  });

  // Cover controls
  $('coverBox').addEventListener('click', () => $('coverFileInput').click());
  $('coverFileInput').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file || !state.sessionId) return;
    const fd = new FormData();
    fd.append('file', file);
    const resp = await fetch(`api/sessions/${state.sessionId}/cover`, { method: 'POST', body: fd });
    const data = await resp.json();
    if (!resp.ok) return alert(data.detail || 'Cover upload failed');
    state.hasCustomCover = true;
    if (state.coverObjectUrl) URL.revokeObjectURL(state.coverObjectUrl);
    state.coverObjectUrl = URL.createObjectURL(file);
    $('coverImg').src = state.coverObjectUrl;
    $('coverImg').classList.remove('hidden');
    $('coverPlaceholder').classList.add('hidden');
    $('coverFileLabel').textContent = data.filename;
    $('btnClearCover').classList.remove('hidden');
    updateCoverPreviewCss();
    e.target.value = '';
  });
  $('btnClearCover').addEventListener('click', async () => {
    if (!state.sessionId) return;
    await fetch(`api/sessions/${state.sessionId}/cover`, { method: 'DELETE' });
    state.hasCustomCover = false;
    $('coverImg').classList.add('hidden');
    $('coverPlaceholder').classList.remove('hidden');
    $('coverFileLabel').textContent = I18N[state.lang].cover_default;
    $('btnClearCover').classList.add('hidden');
  });
  $('coverDesat').addEventListener('input', updateCoverPreviewCss);
  $('coverBright').addEventListener('input', updateCoverPreviewCss);
  $('btnDanPreset').addEventListener('click', () => {
    $('coverDesat').value = 75;
    $('coverBright').value = 65;
    updateCoverPreviewCss();
  });
  $('btnResetCoverTone').addEventListener('click', () => {
    $('coverDesat').value = 0;
    $('coverBright').value = 100;
    updateCoverPreviewCss();
  });

  // Plan & Export triggers
  $('btnRunPlan').addEventListener('click', runPlanPreview);
  $('btnMergeExport').addEventListener('click', runMergeAndExport);

  init();
})();
