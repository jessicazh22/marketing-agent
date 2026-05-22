#!/usr/bin/env python3
"""Batch-transcribe all .mp4 files under downloads/ using faster-whisper.

Idempotent: skips any mp4 that already has a sibling .txt.
Usage: python3 transcribe.py [target_dirname]
  If target_dirname is given, only transcribes downloads/<target>/.
  Otherwise walks all of downloads/.
"""
import sys
import time

from faster_whisper import WhisperModel

from config import DOWNLOADS_DIR

MODEL_SIZE = "small"


def main():
    base = DOWNLOADS_DIR / sys.argv[1] if len(sys.argv) > 1 else DOWNLOADS_DIR
    mp4s = sorted(base.rglob("*.mp4"))
    todo = [p for p in mp4s if not p.with_suffix(".txt").exists()]
    print(f"[scan] {len(mp4s)} mp4s, {len(todo)} need transcription")
    if not todo:
        return

    print(f"[load] faster-whisper {MODEL_SIZE} (int8/cpu) — first run downloads ~460MB")
    model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")

    for i, mp4 in enumerate(todo, 1):
        txt = mp4.with_suffix(".txt")
        t0 = time.time()
        try:
            segments, info = model.transcribe(str(mp4), vad_filter=True)
            text = " ".join(s.text.strip() for s in segments).strip()
            txt.write_text(text)
            dur = time.time() - t0
            print(f"[{i}/{len(todo)}] {mp4.name}  ({info.language}, {dur:.1f}s, {len(text)} chars)")
        except Exception as e:
            print(f"[{i}/{len(todo)}] {mp4.name} FAIL: {type(e).__name__}: {e}", file=sys.stderr)

    print("[done]")


if __name__ == "__main__":
    main()
