# Marketing-agent

Pulls an Instagram saved collection, transcribes the Reels locally, and emits a card-based HTML report + CSV. The qualitative analysis is filled in by Claude (web) via a Markdown scratchpad — token-cheap, no video sent to any API.

## How to run weekly

```bash
# 1. Find the collection_id (one-off per collection)
python3 -c "import instaloader; L=instaloader.Instaloader(); \
L.load_session_from_file('jessiicazhan'); \
print([(c['collection_id'], c['collection_name']) for c in \
L.context.get_iphone_json('api/v1/collections/list/', {}).get('items', [])])"

# 2. Download the collection (mp4 + thumbnail + metadata + follower counts)
python3 pull_collection.py <collection_id> weight_loss_clinic

# 3. Transcribe (idempotent — only does new mp4s)
python3 transcribe.py weight_loss_clinic

# 4. Build CSV + HTML + Claude scratchpad
python3 build_outputs.py weight_loss_clinic

# 5. Open claude_scratch/<collection>_<date>.md, paste into Claude web,
#    paste the response back, then re-run step 4. HTML re-renders with analysis.
open output/weight_loss_clinic_$(date +%F).html
```

## File map

| File | Purpose |
|---|---|
| `config.py` | Constants — session username, folder paths, viral threshold. Edit this if anything changes. |
| `pull_collection.py` | Step 1. Hits the iPhone API to enumerate collection contents, downloads each Reel via Instaloader, caches owner-follower counts. |
| `transcribe.py` | Step 2. Walks `downloads/<target>/`, runs faster-whisper `small` on each unread mp4. |
| `build_outputs.py` | Step 3. Loads metadata + transcripts + followers, emits CSV/HTML/MD. |
| `downloads/` | Raw IG pulls (one folder per collection). Big — gitignore-worthy. |
| `claude_scratch/` | Markdown scratchpads that Claude edits. Not deliverables. |
| `output/` | The actual deliverables: CSV (flat data) + HTML (card report). |

## Setup notes
- Instaloader is logged in as `jessiicazhan` (session file at `~/.config/instaloader/`).
- `pip install faster-whisper` for transcription. First run downloads the ~460MB `small` model.
- No ffmpeg required.
