#!/usr/bin/env python3
"""1) Insert dramatic storytelling beat pauses into narration.mp3 (at exact silent
   inter-sentence gaps, keeping en-US-AndrewNeural +10% voice untouched) so the
   final runtime hits EXACTLY 42.00s, writing sample-accurate words_timed.json.
2) Synthesize a dark suspenseful low synth soundtrack + clock ticks + midnight
   bell + monster boom + freeze sting + wish shimmer in pure Python (zero paid APIs).
"""
import json
import math
import struct
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
FFMPEG = sys.argv[1] if len(sys.argv) > 1 else "ffmpeg"

SR = 48000
TARGET_DUR = 42.00

# (cut_time_in_original_mp3, extra_silence_seconds, label)
BREAKS = [
    (5.46, 1.45, "after_hook"),
    (9.38, 1.25, "after_royalty"),
    (15.36, 1.45, "after_ten_seconds"),
    (17.53, 1.55, "after_alex_turn_midnight"),
    (20.60, 1.65, "after_monster_appears"),
    (22.18, 0.55, "before_wish_quote"),
    (24.27, 1.85, "after_wish_shock"),
    (27.78, 1.45, "after_town_law"),
]


def load_pcm_mono(path: Path) -> list[float]:
    raw_wav = WORK / "_tmp_vo.wav"
    subprocess.run([
        FFMPEG, "-y", "-v", "error", "-i", str(path),
        "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16", str(raw_wav)
    ], check=True)
    with wave.open(str(raw_wav), "rb") as wf:
        data = wf.readframes(wf.getnframes())
    samples = list(struct.unpack(f"<{len(data) // 2}h", data))
    raw_wav.unlink(missing_ok=True)
    return [s / 32768.0 for s in samples]


def save_stereo_wav(path: Path, left: list[float], right: list[float]):
    n = len(left)
    buf = bytearray(n * 4)
    for i in range(n):
        l = max(-0.98, min(0.98, left[i]))
        r = max(-0.98, min(0.98, right[i]))
        struct.pack_into("<hh", buf, i * 4, int(l * 32767), int(r * 32767))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(buf)


def build_paced_narration():
    vo = load_pcm_mono(WORK / "narration.mp3")
    words = json.loads((WORK / "words.json").read_text(encoding="utf-8"))

    # Slice with tiny 10ms fade edges to guarantee zero clicks
    out = []
    shift = 0.0
    prev_idx = 0
    fade_n = int(0.010 * SR)

    word_shifts = []
    for cut_t, pause_s, _ in BREAKS:
        word_shifts.append((cut_t, pause_s))

    for cut_t, pause_s, _ in BREAKS:
        cut_idx = min(len(vo), int(round(cut_t * SR)))
        seg = vo[prev_idx:cut_idx]
        # micro fade on end
        for k in range(min(fade_n, len(seg))):
            seg[-(k + 1)] *= k / fade_n
            if prev_idx > 0:
                seg[k] *= k / fade_n
        out.extend(seg)
        out.extend([0.0] * int(round(pause_s * SR)))
        prev_idx = cut_idx
        shift += pause_s

    tail = vo[prev_idx:]
    for k in range(min(fade_n, len(tail))):
        tail[k] *= k / fade_n
    out.extend(tail)

    target_n = int(round(TARGET_DUR * SR))
    if len(out) < target_n:
        out.extend([0.0] * (target_n - len(out)))
    else:
        out = out[:target_n]

    # Map every word timestamp using exact cumulative pause inserted prior to it
    timed = []
    for w in words:
        add = sum(ps for ct, ps in word_shifts if w["start"] >= ct - 0.02)
        timed.append({
            "text": w["text"],
            "start": round(w["start"] + add, 4),
            "end": round(w["end"] + add, 4),
            "duration": w["duration"],
        })

    # Also compute exact event landmarks directly from timed words!
    def find_word(sub, occurrence=0):
        hits = [w for w in timed if sub.lower() in w["text"].lower()]
        return hits[occurrence]

    events = {
        "hook_monster": find_word("monster", 0)["start"],
        "birthday_18": find_word("18th", 0)["start"],
        "royalty": find_word("royalty", 0)["start"],
        "midnight_1": find_word("midnight", 0)["start"],
        "money": find_word("money", 0)["start"],
        "cars": find_word("cars", 0)["start"],
        "mansions": find_word("mansions", 0)["start"],
        "ten_seconds": find_word("ten", 0)["start"],
        "alex_turn": find_word("Alex", 0)["start"],
        "age_flip": find_word("turn", 0)["end"] + 0.35,
        "monster_appear": find_word("monster", 1)["start"],
        "alex_smiled": find_word("Alex", 1)["start"],
        "wish_start": find_word("wish", 3)["start"],
        "never_eat": find_word("never", 0)["start"],
        "monster_froze": find_word("froze", 0)["start"],
        "town_law": find_word("law", 0)["start"],
        "final_question": find_word("What", 0)["start"],
        "last_word_end": timed[-1]["end"],
        "duration": TARGET_DUR,
    }

    (WORK / "words_timed.json").write_text(json.dumps(timed, indent=2) + "\n", encoding="utf-8")
    (WORK / "events.json").write_text(json.dumps(events, indent=2) + "\n", encoding="utf-8")
    print(f"VO_PACED duration={len(out) / SR:.3f}s words={len(timed)} last_end={timed[-1]['end']:.3f}s")
    print("EVENTS:", json.dumps(events, indent=2))
    return out, events


def synth_soundtrack_and_sfx(events: dict):
    n = int(round(TARGET_DUR * SR))
    L = [0.0] * n
    R = [0.0] * n

    def add_tone(t0, dur, fn, pan=0.0):
        i0 = max(0, int(round(t0 * SR)))
        i1 = min(n, int(round((t0 + dur) * SR)))
        lg = math.sqrt(0.5 * (1.0 - pan))
        rg = math.sqrt(0.5 * (1.0 + pan))
        for i in range(i0, i1):
            lt = (i - i0) / SR
            val = fn(lt, dur)
            L[i] += val * lg
            R[i] += val * rg

    # 1) Dark suspenseful low synth drone (C1/C2/G2/Eb3 minor mood) with breathing pulse
    m_app = events["monster_appear"]
    m_frz = events["monster_froze"]
    for i in range(n):
        t = i / SR
        # Fade in / out
        env = min(1.0, t / 1.2) * min(1.0, (TARGET_DUR - t) / 2.2)
        # Drop synth briefly during "The monster froze..." vacuum for massive tension!
        if m_frz - 0.05 <= t <= m_frz + 0.95:
            dip = 0.22
        elif m_app - 0.2 <= t <= m_frz:
            dip = 1.22  # intensify when monster arrives
        else:
            dip = 1.0

        pulse = 0.72 + 0.28 * math.sin(2.0 * math.pi * (0.55 if t < m_app else 0.85) * t)
        sub = 0.44 * math.sin(2.0 * math.pi * 55.0 * t)
        fifth = 0.16 * math.sin(2.0 * math.pi * 82.41 * t + 0.3 * math.sin(2.0 * math.pi * 0.2 * t))
        pad_l = 0.11 * math.sin(2.0 * math.pi * 130.81 * t) + 0.07 * math.sin(2.0 * math.pi * 155.56 * t)
        pad_r = 0.11 * math.sin(2.0 * math.pi * 131.35 * t) + 0.07 * math.sin(2.0 * math.pi * 155.12 * t)
        # Soft heartbeat thump every 1.15s
        bt = t % 1.15
        hb = 0.18 * math.exp(-bt * 16.0) * math.sin(2.0 * math.pi * (68.0 * math.exp(-bt * 4.5)) * bt)

        g = 0.18 * env * dip
        L[i] += g * (sub * pulse + fifth + pad_l + hb)
        R[i] += g * (sub * pulse + fifth + pad_r + hb)

    # 2) Clock ticks during "midnight" and "ten seconds left to live"
    for tc in [events["midnight_1"] - 0.4, events["midnight_1"] + 0.1,
               events["ten_seconds"] + 0.0, events["ten_seconds"] + 0.5,
               events["ten_seconds"] + 1.0, events["ten_seconds"] + 1.5,
               events["ten_seconds"] + 2.0, events["ten_seconds"] + 2.5]:
        add_tone(tc, 0.06, lambda lt, d: 0.26 * math.exp(-lt * 65.0) * math.sin(2.0 * math.pi * 1900.0 * lt), pan=0.15)

    # 3) Deep midnight clock bell toll when Alex's age flips 17 -> 18
    for bell_t in [events["age_flip"] - 0.1, events["age_flip"] + 0.85]:
        add_tone(bell_t, 2.2, lambda lt, d: 0.25 * math.exp(-lt * 1.9) * (
            math.sin(2.0 * math.pi * 164.8 * lt)
            + 0.45 * math.sin(2.0 * math.pi * 329.6 * lt)
            + 0.25 * math.sin(2.0 * math.pi * 493.8 * lt)
        ))

    # 4) Cinematic bass boom + eerie metallic swell on MONSTER REVEAL (matches red flash!)
    def boom_fn(lt, d):
        freq = 115.0 * math.exp(-lt * 3.8) + 34.0
        sub = math.sin(2.0 * math.pi * freq * lt)
        grit = 0.28 * math.sin(2.0 * math.pi * 233.0 * lt) * math.exp(-lt * 2.4)
        return 0.52 * math.exp(-lt * 1.7) * (sub + grit)

    add_tone(m_app - 0.04, 1.9, boom_fn)
    add_tone(events["hook_monster"] - 0.05, 1.3, lambda lt, d: 0.30 * math.exp(-lt * 2.2) * math.sin(2.0 * math.pi * (88.0 * math.exp(-lt * 3.0) + 38.0) * lt))

    # 5) Money / car / mansion subtle bright pop chimes
    for pt, f in [(events["money"], 660.0), (events["cars"], 784.0), (events["mansions"], 988.0)]:
        add_tone(pt, 0.22, lambda lt, d, fr=f: 0.14 * math.exp(-lt * 14.0) * math.sin(2.0 * math.pi * fr * lt))

    # 6) Clever wish shimmer chord ("I wish for you to never eat anyone again")
    for k, fr in enumerate([523.25, 659.25, 783.99, 1046.5]):
        add_tone(events["never_eat"] + k * 0.08, 1.4, lambda lt, d, f=fr: 0.085 * math.exp(-lt * 2.3) * math.sin(2.0 * math.pi * f * lt), pan=(k - 1.5) * 0.35)

    # 7) Freeze sting on "The monster froze..."
    add_tone(m_frz, 0.85, lambda lt, d: 0.22 * math.exp(-lt * 4.2) * math.sin(2.0 * math.pi * (880.0 - 460.0 * (lt / d)) * lt))

    # 8) Final ominous question pulse
    fq = events["final_question"]
    add_tone(fq, 2.4, lambda lt, d: 0.22 * math.exp(-lt * 1.3) * (
        math.sin(2.0 * math.pi * 130.81 * lt) + 0.5 * math.sin(2.0 * math.pi * 196.0 * lt)
    ))

    return L, R


def main():
    vo, events = build_paced_narration()
    music_l, music_r = synth_soundtrack_and_sfx(events)

    mix_l = [0.0] * len(vo)
    mix_r = [0.0] * len(vo)
    for i in range(len(vo)):
        # Crisp voice-first mix
        v = vo[i] * 1.05
        mix_l[i] = math.tanh((v + music_l[i] * 0.85) * 1.0)
        mix_r[i] = math.tanh((v + music_r[i] * 0.85) * 1.0)

    out_wav = WORK / "final_audio.wav"
    save_stereo_wav(out_wav, mix_l, mix_r)
    print(f"FINAL_AUDIO_OK {out_wav} ({out_wav.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
