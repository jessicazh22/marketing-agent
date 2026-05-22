#!/usr/bin/env python3
"""Build CSV + HTML deliverables + Markdown scratchpad from a pulled collection.

Usage: python3 build_outputs.py <target_dirname> [output_basename]
  e.g. python3 build_outputs.py weight_loss_clinic
       python3 build_outputs.py weight_loss_clinic juniper_weight_loss_2026-05-22

Inputs:  downloads/<target>/*.json.xz + sibling .txt transcripts + followers.json
Outputs: output/<basename>.csv + output/<basename>.html (user-facing)
         claude_scratch/<basename>.md   (intermediate — edit in Claude web, then re-run)

Re-runs preserve any analysis already filled into the .md scratchpad.
"""
import csv
import datetime as dt
import html
import json
import lzma
import re
import sys
from pathlib import Path

from config import (
    DOWNLOADS_DIR as DOWNLOADS,
    OUTPUT_DIR as OUTPUT,
    CLAUDE_SCRATCH_DIR as SCRATCH,
)

OUTPUT.mkdir(exist_ok=True)
SCRATCH.mkdir(exist_ok=True)


# ────────────────────────── data extraction ──────────────────────────

def load_post(json_xz_path: Path) -> dict:
    data = json.loads(lzma.open(json_xz_path).read())
    n = data.get("node", data)

    owner = n.get("owner", {}) or {}
    likes = (n.get("edge_media_preview_like") or {}).get("count")
    comments = (n.get("edge_media_preview_comment") or {}).get("count")
    cap_edges = (n.get("edge_media_to_caption") or {}).get("edges") or []
    caption = cap_edges[0]["node"]["text"] if cap_edges else ""
    music = n.get("clips_music_attribution_info") or {}
    music_artist = music.get("artist_name")
    owner_username = owner.get("username", "")
    is_song_audio = bool(music_artist and music_artist != owner_username)

    base = json_xz_path.with_suffix("").with_suffix("")  # strip .json.xz
    mp4 = base.with_suffix(".mp4")
    jpg = base.with_suffix(".jpg")
    txt = base.with_suffix(".txt")
    transcript = txt.read_text().strip() if txt.exists() else ""

    return {
        "shortcode": n.get("shortcode"),
        "url": f"https://www.instagram.com/p/{n.get('shortcode')}/",
        "owner": owner_username,
        "owner_verified": owner.get("is_verified", False),
        "date_ts": n.get("taken_at_timestamp"),
        "date": dt.datetime.utcfromtimestamp(n["taken_at_timestamp"]).strftime("%Y-%m-%d")
            if n.get("taken_at_timestamp") else "",
        "type": "Reel" if n.get("product_type") == "clips" else ("Video" if n.get("is_video") else "Post"),
        "views": n.get("video_view_count") or 0,
        "likes": likes or 0,
        "comments": comments or 0,
        "duration_s": n.get("video_duration"),
        "caption": caption,
        "transcript": transcript,
        "is_song_audio": is_song_audio,
        "music_artist": music_artist,
        "display_url": n.get("display_url"),
        "thumbnail_path": str(jpg.relative_to(OUTPUT.parent)) if jpg.exists() else "",
        "video_path": str(mp4.relative_to(OUTPUT.parent)) if mp4.exists() else "",
    }


def load_followers(target: str) -> dict:
    p = DOWNLOADS / target / "followers.json"
    if p.exists():
        return json.loads(p.read_text())
    return {}


def collect(target: str) -> list[dict]:
    followers = load_followers(target)
    folder = DOWNLOADS / target
    rows = []
    for j in sorted(folder.glob("*.json.xz")):
        try:
            r = load_post(j)
        except Exception as e:
            print(f"[skip] {j.name}: {e}", file=sys.stderr)
            continue
        f = followers.get(r["owner"])
        r["followers"] = f if isinstance(f, int) else 0
        r["ratio"] = round(r["views"] / r["followers"], 2) if r["followers"] else 0.0
        rows.append(r)
    rows.sort(key=lambda x: x["ratio"], reverse=True)
    return rows


# ────────────────────────── CSV ──────────────────────────

CSV_COLS = [
    "url", "owner", "followers", "date", "type", "duration_s",
    "views", "likes", "comments", "ratio",
    "caption", "transcript", "video_path", "display_url", "thumbnail_path",
]


def write_csv(rows: list[dict], path: Path):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


# ────────────────────────── Markdown sidecar ──────────────────────────

MD_HEADER = """<!--
PASTE-INTO-CLAUDE PROMPT:
For each Reel section below, fill in:
- **Tags**: Format from this vocab (multi-tag with ` + ` if needed) — Skit · Talking head · Voiceover · Back-and-forth · Reaction · Shot changes · Multitasking · Visuals · Green screen · Interview · Clone · B-roll · Before/after · Listicle · Comparison · POV
  Then CTA status ("No CTA", or describe it briefly: "DM keyword 'protocol'", "Link in bio", etc).
  Then a one-line duration takeaway (e.g. "9s = fully watchable", "30s, slow second half").
- **Type**: pick ONE category + sub-type from this taxonomy:
    Educational → myths · tutorial · comparison · do-vs-dont · framework · quick-tips
    Storytelling → goals · challenges · lessons · breakthroughs · my-journey
    Authority → personal-transformation · client-transformation · start-from-scratch
  Format as: `Educational · myths` or `Storytelling · my-journey`.
- **Hook**: VERBATIM quote (text overlay OR spoken). NO paraphrase. Multi-line for back-and-forth. If song audio with no transcript, write `_text overlay — capture from mp4_` and Jessica will fill it in.
- **What we can learn**: 2-4 short bullets, plain English. Lead with what's most instructive about THIS specific Reel using audience, engagement, hook construction, format. No marketing jargon.
- At top, fill `## Summary` with cross-Reel patterns: which formats dominate, which hook types repeat, what CTAs are missing, how many hit 50×+ reach without a CTA, etc.

Reels marked "🎵 song audio" have no usable transcript — the real content is text overlay; flag that for Jessica to capture manually.
-->

"""


def md_for_reel(r: dict) -> str:
    song = " 🎵 song audio (text-overlay content; transcript unreliable)" if r["is_song_audio"] else ""
    transcript_block = (
        "[song audio — transcript suppressed]" if r["is_song_audio"]
        else (r["transcript"] or "_(no transcript)_")
    )
    return f"""## @{r['owner']} — {r['date']} — {r['ratio']}×{song}

- **URL:** {r['url']}
- **Followers:** {r['followers']:,}
- **Views:** {r['views']:,} · **Likes:** {r['likes']:,} · **Comments:** {r['comments']:,}
- **Duration:** {r['duration_s']:.1f}s · **Type:** {r['type']}

**Caption:**
> {r['caption'].replace(chr(10), ' ') if r['caption'] else '_(none)_'}

**Transcript:**
> {transcript_block.replace(chr(10), ' ')}

### Tags
Format: _pending_  ·  CTA: _pending_  ·  Duration takeaway: _pending_

### Type
_pending_

### Hook (verbatim)
_pending_

### What we can learn
_pending_

---
"""


def write_md(rows: list[dict], path: Path, existing_analysis: dict | None = None,
             existing_summary: str = ""):
    summary_body = existing_summary.strip() if existing_summary.strip() else "_pending_"
    parts = [MD_HEADER, "## Summary\n\n", summary_body, "\n\n---\n\n"]
    for r in rows:
        block = md_for_reel(r)
        if existing_analysis and r["shortcode"] in existing_analysis:
            block = existing_analysis[r["shortcode"]] + "\n"  # preserve
        parts.append(block)
    path.write_text("".join(parts))


REEL_RE = re.compile(r"^## @[^\n]+\n", re.MULTILINE)


def parse_existing_md(path: Path) -> tuple[str, dict]:
    """Return (summary_text, {shortcode: full_section_text}). Used to preserve
    user/Claude edits across re-runs."""
    if not path.exists():
        return "", {}
    text = path.read_text()
    m = re.search(r"## Summary\s*\n(.+?)\n---", text, re.DOTALL)
    summary = m.group(1).strip() if m else ""
    by_short = {}
    sections = re.split(r"(?=^## @)", text, flags=re.MULTILINE)
    for sec in sections:
        m2 = re.search(r"instagram\.com/p/([A-Za-z0-9_-]+)", sec)
        if m2:
            by_short[m2.group(1)] = sec.rstrip() + "\n"
    return summary, by_short


def extract_analysis_from_md(path: Path) -> tuple[str, dict]:
    """Return (summary, {shortcode: {'tags':..., 'type':..., 'hook':..., 'learn':...}})
    by parsing the filled-in markdown."""
    summary, sections = parse_existing_md(path)
    analysis = {}
    for short, sec in sections.items():
        def grab(header):
            m = re.search(rf"### {re.escape(header)}\s*\n(.+?)(?=\n### |\n---|\Z)", sec, re.DOTALL)
            return m.group(1).strip() if m else ""
        analysis[short] = {
            "tags":  grab("Tags"),
            "type":  grab("Type"),
            "hook":  grab("Hook (verbatim)"),
            "learn": grab("What we can learn"),
        }
    return summary, analysis


# ────────────────────────── HTML ──────────────────────────

# Minimal palette inspired by ElevenLabs / getdesign.md — clean white, sharp blacks.
# Eucalyptus accents (coral #ff544f, sage #dcf3a9) reserved for viral + type pills.
HTML_CSS = """
:root {
  --bg: #fdfcfc;
  --surface: #ffffff;
  --soft: #f4f3f3;
  --ink: #0a0a0a;
  --muted: #6b6b6b;
  --line: #eceae6;
  --viral: #ff544f;
  --type-educational: #dcf3a9;
  --type-storytelling: #ffe1d6;
  --type-authority:    #dbe7ff;
}
* { box-sizing: border-box; }
html, body { background: var(--soft); }
body {
  font: 16px/1.55 -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", system-ui, sans-serif;
  color: var(--ink);
  max-width: 1080px;
  margin: 0 auto;
  padding: 40px 24px 80px;
  font-feature-settings: "ss01", "cv11";
}
h1 {
  font-size: 30px;
  font-weight: 600;
  letter-spacing: -0.02em;
  margin: 0 0 6px;
}
h1 .kw { color: var(--muted); font-weight: 500; }
.meta-top { color: var(--muted); font-size: 13px; margin-bottom: 32px; }

/* ── Toolbar ───────────────────────────── */
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 16px;
  align-items: center;
  padding: 14px 18px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 12px;
  margin-bottom: 20px;
  font-size: 13px;
}
.toolbar label { color: var(--muted); margin-right: 4px; }
.toolbar select, .toolbar input[type="search"] {
  font: inherit;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--soft);
  color: var(--ink);
  outline: none;
}
.toolbar input[type="search"] { min-width: 180px; }
.toolbar select:focus, .toolbar input:focus { border-color: var(--ink); }
.toolbar .count { margin-left: auto; color: var(--muted); }

/* ── Summary ───────────────────────────── */
.summary {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 18px 22px;
  margin-bottom: 28px;
}
.summary > summary {
  cursor: pointer;
  list-style: none;
  font-size: 13px;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--muted);
  font-weight: 600;
}
.summary > summary::-webkit-details-marker { display: none; }
.summary > summary::before { content: "▸ "; }
.summary[open] > summary::before { content: "▾ "; }
.summary-body { margin-top: 14px; font-size: 14.5px; line-height: 1.65; }
.summary-body p { margin: 0 0 10px; }
.summary-body strong { font-weight: 600; }
.summary-body ul { margin: 6px 0 12px; padding-left: 20px; }
.summary-body li { margin: 3px 0; }

/* ── Card ──────────────────────────────── */
.card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 24px;
  margin-bottom: 22px;
  display: grid;
  grid-template-columns: 180px 1fr;
  gap: 28px;
}
.card.hidden { display: none; }

.thumb { display: flex; flex-direction: column; gap: 8px; }
.thumb img {
  width: 180px;
  height: 234px;
  object-fit: cover;
  border-radius: 10px;
  background: var(--line);
  display: block;
}
.thumb a {
  font-size: 12px;
  color: var(--muted);
  text-decoration: none;
}
.thumb a:hover { color: var(--ink); text-decoration: underline; }

/* ── Card head ─────────────────────────── */
.head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px 12px;
  font-size: 13px;
  color: var(--muted);
}
.handle {
  font-weight: 600;
  font-size: 16px;
  color: var(--ink);
  text-decoration: none;
}
.handle:hover { text-decoration: underline; }
.verified::after { content: " ✓"; color: var(--muted); font-weight: 400; }

/* ── Stats row ─────────────────────────── */
.stats {
  display: flex;
  flex-wrap: wrap;
  gap: 40px;
  margin: 18px 0 6px;
  font-variant-numeric: tabular-nums;
}
.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 60px;
}
.stat .num {
  font-size: 18px;
  font-weight: 600;
  color: var(--ink);
  letter-spacing: -0.01em;
}
.stat .num .icon { color: var(--muted); margin-right: 4px; font-weight: 400; }
.stat .label {
  font-size: 10.5px;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--muted);
}
.stat.viral .num { color: var(--viral); }
.stat .num .flame { margin-left: 4px; }
.stat .num.muted { color: #c8c5b8; }
.stat .num[title] { cursor: help; }

.song-note {
  color: var(--muted);
  font-size: 12px;
  margin: 4px 0 0;
  font-style: italic;
}

/* ── Divider ───────────────────────────── */
.rule { height: 1px; background: var(--line); margin: 18px 0; border: 0; }

/* ── Hook ──────────────────────────────── */
.section-label {
  font-size: 10.5px;
  text-transform: uppercase;
  letter-spacing: 0.1em;
  color: var(--muted);
  margin-bottom: 8px;
  font-weight: 600;
}
.hook {
  font-size: 16px;
  line-height: 1.55;
  color: var(--ink);
  white-space: pre-wrap;
  margin: 0;
}
.hook.empty { color: var(--muted); font-style: italic; font-size: 14px; }

/* ── Tag rows ──────────────────────────── */
.tags { display: grid; grid-template-columns: 70px 1fr; gap: 8px 16px; font-size: 14px; align-items: center; }
.tags .k {
  color: var(--muted);
  font-size: 11.5px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.tags .v { color: var(--ink); display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.tags .v.empty { color: #b8b8b8; font-style: italic; font-size: 13px; }
.tags .v .pill {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12.5px;
  background: #ffffff;
  border: 1px solid var(--line);
  color: var(--ink);
}
.tags .v .pill.cta {
  background: var(--ink);
  color: #fff;
  border-color: var(--ink);
  font-weight: 500;
}
.tags .v .pill.cat-educational { background: var(--type-educational); border-color: transparent; font-weight: 500; }
.tags .v .pill.cat-storytelling { background: var(--type-storytelling); border-color: transparent; font-weight: 500; }
.tags .v .pill.cat-authority    { background: var(--type-authority);    border-color: transparent; font-weight: 500; }

/* ── Collapsibles ──────────────────────── */
details.collapse { margin: 14px 0 0; }
details.collapse summary {
  cursor: pointer;
  color: var(--muted);
  font-size: 13px;
  user-select: none;
  list-style: none;
}
details.collapse summary::-webkit-details-marker { display: none; }
details.collapse summary::before { content: "▸ "; }
details.collapse[open] summary::before { content: "▾ "; }
details.collapse summary:hover { color: var(--ink); }
details.collapse .body {
  margin-top: 8px;
  padding: 14px 16px;
  background: var(--soft);
  border-radius: 8px;
  white-space: pre-wrap;
  font-size: 14px;
  line-height: 1.6;
  color: var(--ink);
}

/* ── Tags body (inside collapse) ──────── */
.tags-body { background: transparent !important; padding: 10px 0 0 !important; border-radius: 0 !important; }

/* ── Notes + actions ───────────────────── */
.notes {
  width: 100%;
  min-height: 90px;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 10px;
  font: inherit;
  font-size: 14px;
  background: var(--soft);
  color: var(--ink);
  resize: vertical;
  outline: none;
  transition: border-color 0.15s;
}
.notes:focus { border-color: var(--ink); background: var(--surface); }
.hook-input { min-height: 60px; }

.actions { display: flex; gap: 10px; margin-top: 12px; flex-wrap: wrap; }
.btn {
  font: inherit;
  font-size: 13px;
  padding: 8px 16px;
  border-radius: 999px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink);
  cursor: pointer;
  transition: all 0.15s;
}
.btn:hover { border-color: var(--ink); }
.btn[aria-pressed="true"] {
  background: var(--ink);
  color: var(--surface);
  border-color: var(--ink);
}
.btn.maybe[aria-pressed="true"] {
  background: var(--surface);
  color: var(--ink);
  border: 1px dashed var(--ink);
}
.btn.reject[aria-pressed="true"] {
  background: var(--surface);
  color: var(--muted);
  text-decoration: line-through;
  border-color: var(--muted);
}

/* status indicator dot on card */
.card[data-status="accepted"] { box-shadow: inset 4px 0 0 var(--ink); }
.card[data-status="maybe"]    { box-shadow: inset 4px 0 0 var(--accent-soft); }
.card[data-status="rejected"] { opacity: 0.55; }

/* ── Responsive ────────────────────────── */
@media (max-width: 720px) {
  .card { grid-template-columns: 1fr; gap: 16px; }
  .thumb img { width: 100%; height: auto; aspect-ratio: 9/12; }
  .stats { gap: 16px; }
}
"""


HTML_JS = r"""
(function() {
  const LS_PREFIX = 'reel-';
  const cards = Array.from(document.querySelectorAll('.card'));
  const container = document.getElementById('cards');

  // ── restore persisted state ──
  cards.forEach(card => {
    const sc = card.dataset.shortcode;
    const status = localStorage.getItem(LS_PREFIX + sc + '-status') || '';
    if (status) {
      card.dataset.status = status;
      card.querySelectorAll('.btn[data-action]').forEach(b => {
        b.setAttribute('aria-pressed', b.dataset.action === status ? 'true' : 'false');
      });
    }
    card.querySelectorAll('.notes').forEach(ta => {
      const slot = ta.dataset.slot || 'notes';
      const v = localStorage.getItem(LS_PREFIX + sc + '-' + slot) || '';
      if (v) ta.value = v;
    });
  });

  // ── action buttons ──
  document.querySelectorAll('.btn[data-action]').forEach(btn => {
    btn.addEventListener('click', () => {
      const card = btn.closest('.card');
      const sc = card.dataset.shortcode;
      const action = btn.dataset.action;
      const current = card.dataset.status || '';
      const next = current === action ? '' : action;
      if (next) {
        card.dataset.status = next;
        localStorage.setItem(LS_PREFIX + sc + '-status', next);
      } else {
        delete card.dataset.status;
        localStorage.removeItem(LS_PREFIX + sc + '-status');
      }
      card.querySelectorAll('.btn[data-action]').forEach(b => {
        b.setAttribute('aria-pressed', b.dataset.action === next ? 'true' : 'false');
      });
      applyFilters();
    });
  });

  // ── notes persistence (per slot) ──
  document.querySelectorAll('.notes').forEach(ta => {
    ta.addEventListener('input', () => {
      const sc = ta.closest('.card').dataset.shortcode;
      const slot = ta.dataset.slot || 'notes';
      const v = ta.value;
      const key = LS_PREFIX + sc + '-' + slot;
      if (v) localStorage.setItem(key, v);
      else localStorage.removeItem(key);
    });
  });

  // ── sort + filter ──
  const sortSel = document.getElementById('sort');
  const typeSel = document.getElementById('typeFilter');
  const statusSel = document.getElementById('statusFilter');
  const searchEl = document.getElementById('search');
  const countEl = document.getElementById('count');

  function applyFilters() {
    const typeF = typeSel.value;
    const statusF = statusSel.value;
    const q = searchEl.value.toLowerCase().trim();
    let visible = 0;
    cards.forEach(card => {
      const cardType = (card.dataset.typeCat || '').toLowerCase();
      const cardStatus = card.dataset.status || 'undecided';
      const haystack = card.dataset.search || '';
      let show = true;
      if (typeF !== 'all' && cardType !== typeF) show = false;
      if (statusF !== 'all' && cardStatus !== statusF) show = false;
      if (q && !haystack.includes(q)) show = false;
      card.classList.toggle('hidden', !show);
      if (show) visible++;
    });
    countEl.textContent = visible + ' of ' + cards.length;
  }

  function applySort() {
    const key = sortSel.value;
    const sorted = cards.slice().sort((a, b) => {
      if (key === 'date') {
        return Number(b.dataset.dateTs) - Number(a.dataset.dateTs);
      }
      return Number(b.dataset[key]) - Number(a.dataset[key]);
    });
    sorted.forEach(c => container.appendChild(c));
  }

  sortSel.addEventListener('change', applySort);
  typeSel.addEventListener('change', applyFilters);
  statusSel.addEventListener('change', applyFilters);
  searchEl.addEventListener('input', applyFilters);

  applyFilters();
})();
"""


def _esc(s):
    return html.escape(str(s) if s is not None else "")


def _is_pending(t: str) -> bool:
    if not t:
        return True
    t = t.strip().lower()
    return (
        "_pending_" in t
        or "_for jessica" in t
        or "needs manual capture" in t
        or "needs manual" in t
        or t.startswith("— ")
    )


def _fmt_n(n) -> str:
    try:
        n = int(n)
    except Exception:
        return "—"
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1_000:
        return f"{n/1_000:.1f}k".replace(".0k", "k")
    return f"{n:,}"


def _fmt_date(d: str) -> str:
    try:
        return dt.datetime.strptime(d, "%Y-%m-%d").strftime("%b %-d, %Y")
    except Exception:
        return d or ""


def _fmt_duration(s) -> str:
    if not s:
        return ""
    s = float(s)
    if s < 60:
        return f"0:{int(round(s)):02d}"
    return f"{int(s//60)}:{int(round(s%60)):02d}"


# Markdown → minimal HTML (only **bold**, bullets, paragraph breaks)
def _md_inline(s: str) -> str:
    s = _esc(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*(?!\*)([^*\n]+?)\*(?!\*)", r"<em>\1</em>", s)
    return s


def render_markdown(text: str) -> str:
    if not text or _is_pending(text):
        return ""
    out = []
    para = []
    in_list = False

    def flush_para():
        nonlocal para
        if para:
            out.append("<p>" + " ".join(_md_inline(l) for l in para) + "</p>")
            para = []

    def flush_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush_para()
            flush_list()
            continue
        m = re.match(r"^\s*[-*•]\s+(.+)$", line)
        if m:
            flush_para()
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_md_inline(m.group(1))}</li>")
        else:
            flush_list()
            para.append(line.strip())
    flush_para()
    flush_list()
    return "\n".join(out)


def _normalize_tag(t: str) -> str:
    # Rename "binary listicle" → "comparison" everywhere
    return re.sub(r"binary\s+listicle", "comparison", t, flags=re.IGNORECASE)


def parse_tags(tags_raw: str) -> dict:
    """Pull format/cta/duration out of the free-form 'Tags' line."""
    if not tags_raw or _is_pending(tags_raw):
        return {"format": "", "cta": "", "duration": ""}
    s = _normalize_tag(tags_raw.strip())
    # Strip leading prefix labels like 'Format: '
    out = {"format": "", "cta": "", "duration": ""}
    parts = re.split(r"\s*·\s*|\s+\|\s+", s)
    for p in parts:
        m = re.match(r"\s*(format|cta|duration(?:\s*takeaway)?)\s*[:\-]\s*(.+)$", p, re.IGNORECASE)
        if m:
            k = m.group(1).lower()
            if k.startswith("dur"):
                k = "duration"
            out[k] = m.group(2).strip()
        elif not out["format"]:
            out["format"] = p.strip()
    return out


def first_lines_of_transcript(transcript: str, max_chars: int = 240) -> str:
    """Pull the first 1-2 sentences from a transcript for the hook fallback."""
    if not transcript:
        return ""
    t = transcript.strip()
    sentences = re.split(r"(?<=[.!?])\s+", t)
    out = ""
    for sent in sentences:
        if not out:
            out = sent
        elif len(out) + len(sent) + 1 <= max_chars:
            out = out + " " + sent
        else:
            break
    return out.strip()


def _render_cta_pill(cta: str) -> str:
    if not cta or cta.strip().lower() in {"none", "no cta", "n/a", "—"}:
        return '<span style="color:#aaa">no cta</span>'
    return f'<span class="pill"><em>{_esc(cta)}</em></span>'


def _render_type_pills(type_clean: str, type_cat: str) -> str:
    """Split 'Educational · myths' into a colored category pill + neutral subtype pill."""
    if not type_clean:
        return "—"
    parts = [p.strip() for p in re.split(r"·|\|", type_clean, maxsplit=1) if p.strip()]
    cat = parts[0] if parts else ""
    sub = parts[1] if len(parts) > 1 else ""
    cat_cls = f"cat-{type_cat}" if type_cat in {"educational", "storytelling", "authority"} else ""
    out = f'<span class="pill {cat_cls}">{_esc(cat)}</span>'
    if sub:
        out += f'<span class="pill">{_esc(sub)}</span>'
    return out


def render_hook(ana: dict, r: dict) -> str:
    raw = (ana.get("hook") or "").strip()
    if raw and not _is_pending(raw) and not raw.startswith("_"):
        return f'<p class="hook">{_esc(raw)}</p>'
    # Fallback: first sentences of transcript (non-song)
    if r.get("transcript") and not r.get("is_song_audio"):
        first = first_lines_of_transcript(r["transcript"])
        if first:
            return f'<p class="hook">{_esc(first)}</p>'
    # Song audio or missing — blank editable field, persisted via JS
    return '<textarea class="hook-input notes" data-slot="hook"></textarea>'


def render_card(r: dict, ana: dict) -> str:
    thumb_inner = (
        f'<img src="../{_esc(r["thumbnail_path"])}" alt="thumbnail">'
        if r["thumbnail_path"]
        else '<div style="width:180px;height:234px;background:#ece9df;border-radius:10px"></div>'
    )
    ig_link = f'<a href="{_esc(r["url"])}" target="_blank">↗ open on IG</a>'
    play_link = (
        f'<a href="../{_esc(r["video_path"])}" target="_blank">▶ play mp4</a>'
        if r["video_path"] else ""
    )
    verified_cls = ' verified' if r["owner_verified"] else ''

    # Stats
    ratio = r["ratio"] or 0
    is_viral = ratio >= 50
    flame = ' <span class="flame">🔥</span>' if is_viral else ''
    viral_cls = ' viral' if is_viral else ''

    # Tags / type
    tags = parse_tags(ana.get("tags", ""))
    type_raw = (ana.get("type") or "").strip()
    type_clean = "" if _is_pending(type_raw) else _normalize_tag(type_raw)
    type_cat = type_clean.split("·")[0].strip().lower() if type_clean else ""

    # Hook
    hook_html = render_hook(ana, r)

    # Search haystack
    search_blob = " ".join([
        r.get("owner", ""),
        r.get("caption", ""),
        r.get("transcript", ""),
        ana.get("hook", "") or "",
        ana.get("learn", "") or "",
        type_clean, tags["format"], tags["cta"],
    ]).lower()

    song = (
        '<p class="song-note">🎵 song audio — content is in text overlay; spoken transcript unreliable</p>'
        if r["is_song_audio"] else ''
    )

    format_html = f'<span class="pill">{_esc(tags["format"])}</span>' if tags["format"] else "—"
    format_empty_cls = "" if tags["format"] else "empty"
    type_empty_cls = "" if type_clean else "empty"

    def stat(num_html, label, extra_cls=""):
        return f'<div class="stat{extra_cls}"><div class="num">{num_html}</div><div class="label">{label}</div></div>'

    saves_html = '<span class="num muted" title="Instagram does not expose save counts to non-owners">—</span>'

    return f"""
<article class="card"
  data-shortcode="{_esc(r['shortcode'])}"
  data-views="{r['views']}"
  data-likes="{r['likes']}"
  data-comments="{r['comments']}"
  data-ratio="{r['ratio']}"
  data-date-ts="{r['date_ts'] or 0}"
  data-type-cat="{_esc(type_cat)}"
  data-search="{_esc(search_blob)}">
  <div class="thumb">
    {thumb_inner}
    {ig_link}
    {play_link}
  </div>
  <div class="body">
    <div class="head">
      <a class="handle{verified_cls}" href="{_esc(r['url'])}" target="_blank">@{_esc(r['owner'])}</a>
      <span>{_fmt_n(r['followers'])} followers</span>
      <span>·</span>
      <span>{_esc(r['type'])} · {_fmt_duration(r['duration_s'])} · {_fmt_date(r['date'])}</span>
    </div>

    <div class="stats">
      {stat(f'<span class="icon">▶</span>{_fmt_n(r["views"])}', "views")}
      {stat(f'<span class="icon">♡</span>{_fmt_n(r["likes"])}', "likes")}
      {stat(f'<span class="icon">💬</span>{_fmt_n(r["comments"])}', "comments")}
      {stat(saves_html, "saves")}
      {stat(f'{ratio}×{flame}', "reach", viral_cls)}
    </div>
    {song}

    <hr class="rule">

    <div class="section-label">Hook</div>
    {hook_html}

    <details class="collapse"><summary>Caption</summary><div class="body">{_esc(r['caption']) or '<i>(none)</i>'}</div></details>
    <details class="collapse"><summary>Transcript</summary><div class="body">{_esc(r['transcript']) or '<i>(none)</i>'}</div></details>

    <details class="collapse">
      <summary>Format · CTA · Type</summary>
      <div class="body tags-body">
        <div class="tags">
          <div class="k">format</div>
          <div class="v {format_empty_cls}">{format_html}</div>
          <div class="k">cta</div>
          <div class="v">{_render_cta_pill(tags['cta'])}</div>
          <div class="k">type</div>
          <div class="v {type_empty_cls}">{_render_type_pills(type_clean, type_cat)}</div>
        </div>
      </div>
    </details>

    <hr class="rule">

    <div class="section-label">Notes</div>
    <textarea class="notes" data-slot="notes"></textarea>

    <div class="actions">
      <button class="btn accept" data-action="accepted" aria-pressed="false">Accept → calendar</button>
      <button class="btn reject" data-action="rejected" aria-pressed="false">Reject</button>
      <button class="btn maybe"  data-action="maybe"    aria-pressed="false">Maybe</button>
    </div>
  </div>
</article>
"""


def render_summary(summary: str) -> str:
    body = render_markdown(_normalize_tag(summary or ""))
    if not body:
        return ""
    return f'<details class="summary"><summary>Cross-reel patterns</summary><div class="summary-body">{body}</div></details>'


def render_toolbar(n_reels: int) -> str:
    return f"""
<div class="toolbar">
  <label for="sort">Sort</label>
  <select id="sort">
    <option value="ratio">Reach ×</option>
    <option value="views">Views</option>
    <option value="likes">Likes</option>
    <option value="date">Date</option>
  </select>
  <label for="typeFilter">Type</label>
  <select id="typeFilter">
    <option value="all">All</option>
    <option value="educational">Educational</option>
    <option value="storytelling">Storytelling</option>
    <option value="authority">Authority</option>
  </select>
  <label for="statusFilter">Status</label>
  <select id="statusFilter">
    <option value="all">All</option>
    <option value="accepted">Accepted</option>
    <option value="maybe">Maybe</option>
    <option value="rejected">Rejected</option>
    <option value="undecided">Undecided</option>
  </select>
  <input type="search" id="search" placeholder="Search hook, caption, transcript…">
  <span class="count" id="count">{n_reels} of {n_reels}</span>
</div>
"""


def write_html(rows: list[dict], target: str, summary: str, analysis: dict, path: Path):
    cards = "\n".join(render_card(r, analysis.get(r["shortcode"], {})) for r in rows)
    today = dt.date.today().isoformat()
    title_text = 'Keyword: "weight loss clinic"'
    body = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{_esc(title_text)}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>{HTML_CSS}</style>
</head>
<body>
<h1><span class="kw">Keyword:</span> &ldquo;weight loss clinic&rdquo;</h1>
<div class="meta-top">{len(rows)} reels · generated {today}</div>
{render_summary(summary)}
{render_toolbar(len(rows))}
<div id="cards">
{cards}
</div>
<script>{HTML_JS}</script>
</body></html>"""
    path.write_text(body)


# ────────────────────────── main ──────────────────────────

def main():
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    target = sys.argv[1]
    basename = sys.argv[2] if len(sys.argv) >= 3 else f"{target}_{dt.date.today().isoformat()}"

    rows = collect(target)
    print(f"[load] {len(rows)} reels from downloads/{target}/")

    csv_path = OUTPUT / f"{basename}.csv"
    md_path = SCRATCH / f"{basename}.md"
    html_path = OUTPUT / f"{basename}.html"

    summary, prior_analysis = extract_analysis_from_md(md_path)

    write_csv(rows, csv_path)
    print(f"[csv]  {csv_path}")

    prior_summary, prior_sections = parse_existing_md(md_path)
    write_md(rows, md_path, existing_analysis=prior_sections, existing_summary=prior_summary)
    print(f"[md]   {md_path}")

    write_html(rows, target, summary, prior_analysis, html_path)
    print(f"[html] {html_path}")


if __name__ == "__main__":
    main()
