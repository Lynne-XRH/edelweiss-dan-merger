# Edelweiss 4K Dan Merger · 雪绒花店 4K 段位自动合谱工具

[![License: MIT](https://img.shields.io/badge/License-MIT-a9bde0.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-8fb4f0.svg)](https://www.python.org/)
[![FFmpeg 44.1kHz PCM](https://img.shields.io/badge/Audio-44.1kHz%200ms%20PCM-5dd39e.svg)](#核心算法保证)

> **开源 4K 音游段位自动合谱引擎与极简 Web / CLI 工具**，为 **osu!mania 4K** 与 **Malody 4K** 段位制作者打造。
>
> **Open-source 4K rhythm game Dan course auto-merger** with sample-exact 0ms audio synchronization, Reform-style wind transitions, and 100% unified scroll velocity (`BPM × SV`). Built for [雪绒花店 (edelweissstore.com)](https://edelweissstore.com).

[中文文档](#中文文档) · [English Documentation](#english-documentation)

---

## 中文文档

### 核心特性

1. **多格式混合输入与多难度/倍速精准选择**
   - 原生支持 `.osz`（osu!mania 4K）与 `.mcz`（Malody 4K）任意混合排曲，默认提供 `01 叠 / 02 技 / 03 乱 / 04 切` 槽位，也支持自定义任意首数。
   - 当单个 `.osz` 包内含多个难度或倍速版本（如 `[1.02x Rate]`、`[1.1x]`）时，可明确点选目标 `.osu` 及其对应的音频文件。
   - **Malody `.mc` 防偏移铁律**：严格执行
     `osu_time_ms = (beat[0] + beat[1] / beat[2]) * (60000.0 / bpm) - sound_offset`
     （多红线自动分段累加），完整保留普通键、长条（`endbeat`）及所有原谱红线/绿线。

2. **采样级无损拼接（0ms 漂移）与智能自然起止保护**
   - 全程通过 FFmpeg 统一解码为 `44100 Hz / 16-bit / Stereo PCM`，在采样级（单采样精度 `0.0227 ms`）完成裁切、余弦平滑淡入淡出与风声混音，最后**一次性编码**为 `192kbps MP3`（默认）或 `192kbps OGG`，彻底杜绝分段编码延迟叠加。
   - **键间精确间隔模式（默认推荐）**：严格保证上一首最后一个键（含 LN 尾）到下一首第一个键之间等于设定的 `gap_sec`（如 `5.0s` / `7.0s`，误差 `0 ms`）；自动裁去超长前奏（默认 `>3.0s` 留 `2.0s` 加淡入）与多余空尾（尾键后留 `2.0s` 加淡出）；**第 1 首开头、末首结尾以及未发生中途裁切的自然起止曲目，绝不强行加淡入淡出**。
   - **手动区间模式**：逐曲自定义精确裁切起止点、淡入淡出与段间风声时长。
   - **Reform 传统段间风声**：内置 MIT 版权洁净的 Reform 风格默认风声，支持上传自定义风声；自动等功率交叉淡化延展/裁剪，并与前后曲淡出淡入轻度叠加（默认 `0.7s`），过渡丝滑无断层、无爆音。

3. **精准自动对音与 100% 流速统一**
   - 所有 HitObjects 与 TimingPoints 统一按 `shift_ms = dest_start_ms - cut_start_ms` 平移；前奏被裁切的曲目，其有效红线按**整数拍**顺移至段首，节拍网格与小节线相位丝毫不偏。
   - 自动统计全段红线持续时长，选取最长红线 BPM 作为基准 `base_bpm`（也可手动指定）；对每条红线写入补偿绿线 `sv = base_bpm / section_bpm`（`beatLength = -100.0 / sv`，原谱已有绿线 SV 自动叠乘保留），保证全段 `BPM × SV == base_bpm`（`0%` 流速漂移）。

4. **曲绘处理、导出前自动体检与标准 `.osz` 打包**
   - 支持自定义封面（未上传自动取第 1 首背景），提供一键**降饱和度（调灰）**与**调暗亮度**。
   - 支持自定义 `Title`、`Artist`、`Creator`、`Version`、`OD`、`HP`。
   - 导出前强制体检：**`0` 负时间戳、`0` 坏 LN（`end <= start`）、`0` 同轨同毫秒重叠**，并输出每首准确起止时间、实测键距、各段等效 BPM、总物量及 KPS/NPS 密度分布。
   - 输出标准 UTF-8（v14）`.osz`，可直接双击导入 osu! 或 Malody。

---

### 快速开始（本地一键运行）

#### 环境要求
- Python `3.10+`
- FFmpeg（推荐系统安装 `brew install ffmpeg` / `apt install ffmpeg`；**未安装时工具会自动使用内置依赖 `imageio-ffmpeg` 兜底，开箱即用**）

#### 方式一：一键脚本启动 Web 界面
```bash
git clone https://github.com/Lynne-XRH/edelweiss-dan-merger.git
cd edelweiss-dan-merger

# macOS / Linux
chmod +x start_web.sh
./start_web.sh

# Windows：直接双击 start_web.bat
```
启动后会自动在浏览器打开 `http://127.0.0.1:8765`。

#### 方式二：安装为命令行工具（CLI + Web）
```bash
python3 -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 启动本地 Web UI
edelweiss-dan web

# 查看压缩包内的所有 4K 难度与倍速版本（支持 --json 供脚本/Agent 调用）
edelweiss-dan inspect song1.osz song2.mcz
edelweiss-dan inspect --json song1.osz song2.mcz

# 命令行直接合谱导出 .osz
edelweiss-dan merge \
  --track "01_jack.osz::1.05x" \
  --track "02_tech.mcz" \
  --track "03_stream.osz" \
  --track "04_speed.osz::Extra" \
  --gap 5.0 \
  --cover cover.png --desaturate 0.75 --brightness 0.65 \
  --title "Edelweiss 8th Dan" \
  --artist "Various Artists" \
  --creator "Edelweiss" \
  --version "8th Dan (Marathon)" \
  --od 8 --hp 8 \
  --format mp3 \
  --output "Edelweiss_8th_Dan.osz"
```

---

### 让其他 AI Agent 自动学会使用（内置 Agent Skill）

本仓库内置了标准跨平台 **Agent Skill**（同时提供 [`skills/edelweiss-dan-merger/SKILL.md`](skills/edelweiss-dan-merger/SKILL.md) 与 [`.agents/skills/edelweiss-dan-merger/SKILL.md`](.agents/skills/edelweiss-dan-merger/SKILL.md)）及 [`AGENTS.md`](AGENTS.md)，原生兼容 **DeepSeek Harness (`dsh`)、Antigravity、Claude Code、Codex、Cursor、OpenClaw** 等主流 AI Agent：

1. **直接发一句话给你的 AI Agent**（零配置学习）：
   > 请阅读 `https://github.com/Lynne-XRH/edelweiss-dan-merger/blob/main/skills/edelweiss-dan-merger/SKILL.md`，学会后帮我把桌面这 4 首 `.osz` / `.mcz` 合成一份 5 秒间隔、自动统一响度、192kbps MP3 的 4K 段位。
2. **安装为常驻 Skill（支持 Skills 生态的 Agent）**：
   - **DeepSeek Harness (`dsh`)**：克隆本仓库后即可自动识别 `.agents/skills/edelweiss-dan-merger/SKILL.md` 与根目录 `AGENTS.md`；或将 `skills/edelweiss-dan-merger/` 复制到 `~/.dsh/skills/`（或 `~/.agents/skills/`）作为全局常驻 Skill。
   - **其他主流 Agent**：将 `skills/edelweiss-dan-merger/` 复制到对应目录（如 `~/.gemini/config/skills/`、`~/.claude/skills/`、`~/.codex/skills/` 等），之后每次提到“合 4K 段位 / 拼 `.osz` 和 `.mcz`”时，Agent 都会自动调用 `edelweiss-dan inspect --json` 与 `edelweiss-dan merge --report-json` 帮你完成全流程并汇报体检结果。

---

### 上线到雪绒花店 (`edelweissstore.com`) 部署说明

因为核心引擎需要运行原生 FFmpeg 来保障 0ms 音画同步与大音频稳定处理，在线服务推荐部署在一台普通 Linux VPS（1 核 2G 内存即可流畅运行）上，再通过二级域名（例如 `dan.edelweissstore.com`）与主站衔接：

1. **服务器安装 Docker 后，一键启动服务**：
   ```bash
   git clone https://github.com/Lynne-XRH/edelweiss-dan-merger.git
   cd edelweiss-dan-merger
   docker compose up -d --build
   ```
   容器会自动安装原生 FFmpeg、开放本机 `127.0.0.1:8765`，并在空闲 2 小时后自动清理临时上传与生成的 `.osz` 文件，不占硬盘空间。
2. **配置域名与 HTTPS（Nginx 反代）**：
   参考仓库内的 [`deploy/nginx.conf.example`](deploy/nginx.conf.example)，复制到服务器的 Nginx 配置目录，把域名指向服务器 IP（如在 Cloudflare DNS 添加一条 `dan` A 记录），再用 `certbot --nginx -d dan.edelweissstore.com` 开启 HTTPS 即可。
3. **主站导航接入**：
   在 `edelweissstore.com/tools/` 工具列表中添加一个入口卡片指向 `https://dan.edelweissstore.com` 即可完成联动。

---

### 自动化测试（验证 0ms 对音与流速统一）

```bash
pytest -v
```
测试套件会自动合成包含精确脉冲点击音的 `.osz` 与 `.mcz`（含非零 `sound_offset`、多难度倍速、多红线变速与原谱绿线 SV），执行完整合谱并重新解码最终音频，验证：
- 所有音符对应的音频脉冲时间与最终 `.osu` 时间戳误差 `< 1.0 ms`（MP3 与 OGG 均通过，零累积漂移）
- 键间实测间隔与设定值误差严格为 `0 ms`
- 自然起止不强行淡入淡出、超长前奏/空尾精准裁切淡变
- 红线整数拍顺移相位准确，全段 `BPM × SV == base_bpm`
- 体检模块准确拦截负时间戳、坏 LN 与同轨同毫秒重叠
- FastAPI 全流程上传、试算、合谱与下载正常

---

## English Documentation

### Highlights

- **Mixed `.osz` & `.mcz` 4K Support**: Import any number of osu!mania 4K (`.osz`) and Malody 4K (`.mcz`) archives in any order (default 4-track Dan slots: Jack / Tech / Stream / Speed), with explicit difficulty & rate selection (e.g. `[1.02x Rate]`, `[1.1x]`).
- **Exact Malody `.mc` Conversion**: Implements the strict anti-drift timing formula `osu_time_ms = (beat[0] + beat[1] / beat[2]) * (60000.0 / bpm) - sound_offset` (extended piecewise for multi-BPM charts), preserving taps, LNs (`endbeat`), all redlines, and `effect` greenlines.
- **0ms Sample-Exact PCM Audio Engine**: Decodes all inputs once to `44100 Hz / 16-bit / Stereo PCM`, applies exact sample-index slicing, raised-cosine fades (strictly preserving uncut natural starts/ends), and Reform-style wind crossfades, then encodes in **one single FFmpeg pass** (192kbps MP3 default or 192kbps OGG).
- **100% Unified Scroll Velocity (`BPM × SV`)**: Advances trimmed redlines by exact integer beats, selects the longest-duration BPM as `base_bpm` (overridable), and emits compensating greenlines `beatLength = -100.0 / (base_bpm / section_bpm)` while multiplying any original greenline SVs.
- **Artwork, Pre-Export Health Check & Packaging**: Optional one-click cover desaturation & dimming, strict validation (`0` negative timestamps, `0` broken LNs, `0` same-column same-ms overlaps), full KPS/NPS & timing audit table, and UTF-8 osu! v14 `.osz` packaging.

### Quick Start

```bash
pip install -e ".[dev]"

# Launch local Web UI (http://127.0.0.1:8765)
edelweiss-dan web

# Inspect charts inside archives
edelweiss-dan inspect track1.osz track2.mcz

# Merge via CLI
edelweiss-dan merge -t jack.osz::1.05x -t tech.mcz -t stream.osz -t speed.osz \
  --gap 5.0 --title "Delta Dan" --version "~ EXTRA - DELTA ~ (Marathon)" \
  --od 8 --hp 8 -o Delta_Dan.osz

# Run automated 0ms audio sync & SV uniformity test suite
pytest -v
```

### For AI Agents (Built-in Agent Skill)

This repository ships with a standard [`skills/edelweiss-dan-merger/SKILL.md`](skills/edelweiss-dan-merger/SKILL.md) (mirrored at [`.agents/skills/edelweiss-dan-merger/SKILL.md`](.agents/skills/edelweiss-dan-merger/SKILL.md) for auto-discovery), [`AGENTS.md`](AGENTS.md), and structured JSON CLI flags (`edelweiss-dan inspect --json`, `edelweiss-dan merge --report-json`). Any AI coding/desktop agent (**DeepSeek Harness (`dsh`)**, Antigravity, Claude Code, Codex, Cursor, OpenClaw, etc.) can learn and execute full 4K Dan merges directly by reading `SKILL.md` or installing `skills/edelweiss-dan-merger/` into its skills directory (`~/.dsh/skills/`, `~/.agents/skills/`, `~/.gemini/config/skills/`, `~/.claude/skills/`, `~/.codex/skills/`).

### Project Structure

```text
edelweiss-dan-merger/
├── LICENSE                      # MIT License
├── AGENTS.md                    # Repo guide & invariants for AI Agents
├── skills/edelweiss-dan-merger/
│   └── SKILL.md                 # Reusable cross-agent Skill runbook
├── pyproject.toml               # Package & `edelweiss-dan` CLI entry point
├── Dockerfile                   # Production container with native FFmpeg
├── docker-compose.yml           # One-command deployment config
├── deploy/nginx.conf.example    # Nginx reverse proxy template for edelweissstore.com
├── start_web.sh / start_web.bat # One-click local Web UI launchers
├── scripts/generate_default_wind.py
├── src/edelweiss_dan/
│   ├── models.py                # Unified Chart / TrackPlan / HealthReport models
│   ├── parsers/                 # .osz/.mcz archive inspector, .osu & .mc parsers
│   ├── core/                    # 0ms PCM audio engine, timeline, SV normalizer, cover, validator, writer
│   ├── cli.py                   # CLI (inspect / merge / web)
│   ├── assets/default_wind.ogg  # MIT-licensed procedurally synthesized Reform wind
│   └── web/                     # FastAPI backend + zero-CDN Midnight Frost Web UI
└── tests/                       # Automated unit, 0ms audio impulse sync & Web API tests
```

---

## License

Released under the [MIT License](LICENSE). Built with care for the 4K rhythm game community by [Lynne-XRH](https://github.com/Lynne-XRH) · [Edelweiss Store (`edelweissstore.com`)](https://edelweissstore.com).
