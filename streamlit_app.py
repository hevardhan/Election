"""
ECI Affidavit Downloader — Streamlit UI
Run with:  streamlit run streamlit_app.py
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import streamlit as st

# ── Constants ──────────────────────────────────────────────────────────────────
WORKSPACE = Path(__file__).resolve().parent
OUTPUT_DIR = WORKSPACE / "affidavits"
CANDIDATES_FILE = OUTPUT_DIR / "candidates.json"
LOG_FILE = OUTPUT_DIR / "downloader.log"
PYTHON = sys.executable

STATES = ["Kerala", "West Bengal", "Tamil Nadu", "Assam", "Puducherry"]

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="ECI Affidavit Downloader",
    page_icon="🗳️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ─────────────────────────────────────────────────────────────────
st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
  html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

  /* Dark gradient background */
  .stApp {
    background: linear-gradient(135deg, #0f0c29 0%, #1a1a2e 50%, #16213e 100%);
    color: #e2e8f0;
  }

  /* Sidebar */
  [data-testid="stSidebar"] {
    background: rgba(255,255,255,0.04);
    border-right: 1px solid rgba(255,255,255,0.08);
  }

  /* Metric cards */
  [data-testid="metric-container"] {
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.1);
    border-radius: 12px;
    padding: 16px;
    backdrop-filter: blur(10px);
  }

  /* Buttons */
  .stButton > button {
    border-radius: 10px;
    font-weight: 600;
    transition: all 0.2s ease;
    border: none;
  }
  .stButton > button:hover { transform: translateY(-1px); box-shadow: 0 6px 20px rgba(0,0,0,0.4); }

  /* Log box */
  .log-box {
    background: #0d1117;
    border: 1px solid #30363d;
    border-radius: 10px;
    padding: 14px 18px;
    font-family: 'JetBrains Mono', 'Fira Code', monospace;
    font-size: 12px;
    color: #7ee787;
    max-height: 380px;
    overflow-y: auto;
    white-space: pre-wrap;
    line-height: 1.6;
  }

  /* Status badge */
  .badge {
    display: inline-block;
    padding: 4px 12px;
    border-radius: 20px;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.5px;
  }
  .badge-idle    { background: rgba(148,163,184,0.15); color: #94a3b8; }
  .badge-running { background: rgba(59,130,246,0.2);  color: #60a5fa; }
  .badge-done    { background: rgba(34,197,94,0.2);   color: #4ade80; }
  .badge-error   { background: rgba(239,68,68,0.2);   color: #f87171; }

  /* Section headers */
  .section-title {
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 1px;
    text-transform: uppercase;
    color: #64748b;
    margin-bottom: 8px;
    margin-top: 4px;
  }

  /* File pill */
  .file-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 8px;
    padding: 6px 12px;
    margin: 3px;
    font-size: 12px;
    color: #cbd5e1;
  }

  h1 { color: #f1f5f9 !important; font-weight: 700 !important; }
  h2, h3 { color: #e2e8f0 !important; font-weight: 600 !important; }

  .stSelectbox label, .stSlider label,
  .stCheckbox label, .stNumberInput label { color: #cbd5e1 !important; }

  hr { border-color: rgba(255,255,255,0.08) !important; }
</style>
""", unsafe_allow_html=True)

# ── Session state bootstrap ────────────────────────────────────────────────────
def _init():
    defaults = {
        "proc": None,         # subprocess.Popen handle
        "log_lines": [],      # accumulated log text
        "status": "idle",     # idle | running | done | error
        "stats": {},          # parsed final stats
        "log_q": None,        # queue fed by reader thread
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

_init()

# ── Helpers ────────────────────────────────────────────────────────────────────
def _enqueue_output(stream, q: queue.Queue):
    """Thread: read subprocess stdout line-by-line into a queue."""
    for line in iter(stream.readline, ""):
        q.put(line)
    stream.close()


def _drain_queue():
    q = st.session_state.log_q
    if q is None:
        return
    while True:
        try:
            line = q.get_nowait()
            st.session_state.log_lines.append(line.rstrip())
        except queue.Empty:
            break


def _parse_stats_from_log(lines: list[str]) -> dict:
    stats = {}
    for line in lines:
        for key, label in [
            ("Downloaded PDFs", "downloaded"),
            ("Skipped", "skipped"),
            ("Errors", "errors"),
            ("Elapsed time", "elapsed"),
            ("Candidates indexed", "candidates"),
            ("Page shards", "shards"),
        ]:
            if key in line and ":" in line:
                val = line.split(":", 1)[-1].strip()
                stats[label] = val
    return stats


def _is_running() -> bool:
    proc = st.session_state.proc
    if proc is None:
        return False
    return proc.poll() is None


def _build_cmd(cfg: dict) -> list[str]:
    cmd = [PYTHON, str(WORKSPACE / "main.py"), "--skip-prompts"]
    if cfg["state"]:
        cmd += ["--state", cfg["state"]]
    if cfg["max_candidates"]:
        cmd += ["--max-candidates", str(cfg["max_candidates"])]
    cmd += ["--workers", str(cfg["workers"])]
    cmd += ["--shard-pages", str(cfg["shard_pages"])]
    cmd += ["--download-wait", str(cfg["download_wait"])]
    cmd += ["--page-timeout", str(cfg["page_timeout"])]
    cmd += ["--page-retries", str(cfg["page_retries"])]
    cmd += ["--driver-recycle-every", str(cfg["driver_recycle_every"])]
    if cfg["headful"]:
        cmd.append("--headful")
    if cfg["force_recollect"]:
        cmd.append("--force-recollect")
    if cfg["collect_only"]:
        cmd.append("--collect-only")
    if cfg["download_only"]:
        cmd.append("--download-only")
    return cmd


def _start_download(cfg: dict):
    cmd = _build_cmd(cfg)
    st.session_state.log_lines = [f"$ {' '.join(cmd)}", ""]
    st.session_state.status = "running"
    st.session_state.stats = {}
    q: queue.Queue = queue.Queue()
    st.session_state.log_q = q
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        cwd=str(WORKSPACE),
    )
    st.session_state.proc = proc
    t = threading.Thread(target=_enqueue_output, args=(proc.stdout, q), daemon=True)
    t.start()


def _stop_download():
    proc = st.session_state.proc
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    st.session_state.status = "idle"
    st.session_state.proc = None


def _clear_cache():
    cmd = [PYTHON, str(WORKSPACE / "clear_cache.py")]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=str(WORKSPACE))
    return result.stdout + result.stderr


def _get_pdf_files() -> list[Path]:
    pdfs = []
    for sub in ["AC-GENERAL", "AC-BYE"]:
        d = OUTPUT_DIR / sub
        if d.exists():
            pdfs.extend(sorted(d.glob("*.pdf")))
    return pdfs


def _candidates_count() -> int:
    if CANDIDATES_FILE.exists():
        try:
            data = json.loads(CANDIDATES_FILE.read_text(encoding="utf-8"))
            return len(data)
        except Exception:
            pass
    return 0


def _fmt_bytes(n: int) -> str:
    if n >= 1_048_576:
        return f"{n/1_048_576:.1f} MB"
    if n >= 1024:
        return f"{n/1024:.1f} KB"
    return f"{n} B"


# ── Sidebar — Configuration ────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🗳️ ECI Downloader")
    st.markdown("<hr>", unsafe_allow_html=True)

    st.markdown('<p class="section-title">🗺️ Filter</p>', unsafe_allow_html=True)
    state_choice = st.selectbox(
        "State",
        options=["(all states)"] + STATES,
        index=STATES.index("Kerala") + 1,
        help="Filter to a specific state using ECI's server-side filter.",
    )
    selected_state = "" if state_choice == "(all states)" else state_choice

    max_candidates = st.number_input(
        "Max candidates to collect", min_value=0, value=0, step=100,
        help="0 = unlimited",
    )

    st.markdown("<hr>", unsafe_allow_html=True)
    st.markdown('<p class="section-title">⚙️ Performance</p>', unsafe_allow_html=True)

    workers = st.slider("Workers (parallel browsers)", 1, 8, 1)
    shard_pages = st.slider("Pages per shard", 5, 100, 25)
    download_wait = st.slider("PDF wait (sec)", 10, 180, 60)
    page_timeout = st.slider("Page timeout (sec)", 10, 90, 45)
    page_retries = st.slider("Page retries", 1, 5, 3)
    driver_recycle = st.slider("Driver recycle every N", 25, 500, 250)

    st.markdown("<hr>", unsafe_allow_html=True)
    st.markdown('<p class="section-title">🔧 Options</p>', unsafe_allow_html=True)

    headful = st.checkbox("Show browser windows (headful)", value=True)
    force_recollect = st.checkbox("Force re-collect candidates", value=False)
    col_a, col_b = st.columns(2)
    collect_only = col_a.checkbox("Collect only", value=False)
    download_only = col_b.checkbox("Download only", value=False)

    cfg = dict(
        state=selected_state,
        max_candidates=max_candidates or None,
        workers=workers,
        shard_pages=shard_pages,
        download_wait=download_wait,
        page_timeout=page_timeout,
        page_retries=page_retries,
        driver_recycle_every=driver_recycle,
        headful=headful,
        force_recollect=force_recollect,
        collect_only=collect_only,
        download_only=download_only,
    )

# ── Header ─────────────────────────────────────────────────────────────────────
c1, c2 = st.columns([6, 1])
with c1:
    st.markdown("# 🗳️ ECI Affidavit Downloader")
    st.markdown(
        "Download candidate affidavit PDFs from the Election Commission of India portal "
        "for **Assembly GEN-BYE-Election-MAR-MAY-2026**."
    )

# ── Status bar ─────────────────────────────────────────────────────────────────
status = st.session_state.status
badge_map = {
    "idle":    ("badge-idle",    "⏸ Idle"),
    "running": ("badge-running", "⚡ Running"),
    "done":    ("badge-done",    "✅ Done"),
    "error":   ("badge-error",    "❌ Error"),
}
cls, label = badge_map.get(status, badge_map["idle"])
st.markdown(f'<span class="badge {cls}">{label}</span>', unsafe_allow_html=True)

st.markdown("<hr>", unsafe_allow_html=True)

# ── Metrics row ────────────────────────────────────────────────────────────────
pdfs = _get_pdf_files()
total_size = sum(p.stat().st_size for p in pdfs if p.exists())
stats = st.session_state.stats

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("📄 PDFs on disk", len(pdfs))
m2.metric("💾 Total size", _fmt_bytes(total_size))
m3.metric("📋 Candidates cached", _candidates_count())
m4.metric("📥 Downloaded (run)", stats.get("downloaded", "—"))
m5.metric("⏱ Elapsed", stats.get("elapsed", "—"))

st.markdown("<hr>", unsafe_allow_html=True)

# ── Control buttons ────────────────────────────────────────────────────────────
btn_col1, btn_col2, btn_col3, spacer = st.columns([1.5, 1.5, 1.5, 5])

with btn_col1:
    can_start = not _is_running()
    if st.button("▶ Start Download", disabled=not can_start, type="primary", use_container_width=True):
        _start_download(cfg)
        st.rerun()

with btn_col2:
    can_stop = _is_running()
    if st.button("⏹ Stop", disabled=not can_stop, use_container_width=True):
        _stop_download()
        st.rerun()

with btn_col3:
    if st.button("🗑 Clear Cache", disabled=_is_running(), use_container_width=True):
        out = _clear_cache()
        st.session_state.log_lines = ["=== Clear Cache ===", ""] + out.splitlines()
        st.session_state.status = "idle"
        st.rerun()

# ── Live log stream ────────────────────────────────────────────────────────────
st.markdown('<p class="section-title">📋 Live Log</p>', unsafe_allow_html=True)
log_placeholder = st.empty()
log_lines = st.session_state.log_lines

if _is_running():
    _drain_queue()
    log_lines = st.session_state.log_lines

    # Check if process just finished
    proc = st.session_state.proc
    if proc and proc.poll() is not None:
        _drain_queue()
        rc = proc.poll()
        st.session_state.status = "done" if rc == 0 else "error"
        st.session_state.stats = _parse_stats_from_log(st.session_state.log_lines)
        st.session_state.proc = None
        st.rerun()
    else:
        # Auto-refresh while running
        time.sleep(0.8)
        st.rerun()

log_text = "\n".join(log_lines[-300:]) if log_lines else "No output yet. Press ▶ Start Download."
log_placeholder.markdown(f'<div class="log-box">{log_text}</div>', unsafe_allow_html=True)

# ── Downloaded files list ──────────────────────────────────────────────────────
if pdfs:
    st.markdown("<hr>", unsafe_allow_html=True)
    st.markdown('<p class="section-title">📁 Downloaded PDFs</p>', unsafe_allow_html=True)

    cols = st.columns(3)
    for i, pdf in enumerate(pdfs):
        with cols[i % 3]:
            size_str = _fmt_bytes(pdf.stat().st_size)
            st.markdown(
                f'<div class="file-pill">📄 <b>{pdf.name}</b> <span style="color:#64748b;margin-left:6px">{size_str}</span></div>',
                unsafe_allow_html=True,
            )

# ── Footer ─────────────────────────────────────────────────────────────────────
st.markdown("<hr>", unsafe_allow_html=True)
st.markdown(
    '<p style="color:#334155;font-size:12px;text-align:center">'
    'ECI Affidavit Downloader · Assembly GEN-BYE-Election-MAR-MAY-2026 · '
    'Data source: <a href="https://affidavit.eci.gov.in" style="color:#475569">affidavit.eci.gov.in</a>'
    '</p>',
    unsafe_allow_html=True,
)
