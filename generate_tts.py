#!/usr/bin/env python3
"""Generate narration.mp3 and exact WordBoundary timestamps via edge-tts
using en-US-AndrewNeural at +10% rate for punchy Reels/Shorts pacing."""
import asyncio
import json
from pathlib import Path
import edge_tts

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "work"
OUT_DIR.mkdir(parents=True, exist_ok=True)
TEXT = (ROOT / "script.txt").read_text(encoding="utf-8").strip()
VOICE = "en-US-AndrewNeural"
RATE = "+10%"


async def main():
    comm = edge_tts.Communicate(TEXT, VOICE, rate=RATE, boundary="WordBoundary")
    audio = bytearray()
    words = []
    async for chunk in comm.stream():
        if chunk.get("type") == "audio":
            audio.extend(chunk["data"])
        elif chunk.get("type") == "WordBoundary":
            s = chunk["offset"] / 10_000_000.0
            d = chunk["duration"] / 10_000_000.0
            words.append({
                "text": chunk["text"],
                "start": round(s, 4),
                "end": round(s + d, 4),
                "duration": round(d, 4),
            })

    (OUT_DIR / "narration.mp3").write_bytes(bytes(audio))
    (OUT_DIR / "words.json").write_text(json.dumps(words, indent=2) + "\n", encoding="utf-8")
    print(f"OK voice={VOICE} rate={RATE} words={len(words)} bytes={len(audio)} last_end={words[-1]['end']:.3f}s")


if __name__ == "__main__":
    asyncio.run(main())
