import asyncio
import math
import os
import subprocess
import wave
from array import array
from pathlib import Path

import edge_tts
import imageio_ffmpeg


BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"


async def synth_voice():
    voice = STATIC / "intro_voice.mp3"
    communicate = edge_tts.Communicate(
        "Welcome To Sovereign Studio",
        "en-US-GuyNeural",
        rate="-18%",
        pitch="-12Hz",
        volume="+12%",
    )
    await communicate.save(str(voice))


def synth_music():
    sr = 44100
    duration = 12.0
    root = (65.406, 98.0, 130.813, 196.0)
    samples = array("h")
    for i in range(int(sr * duration)):
        t = i / sr
        env = min(1.0, t / 1.2) * min(1.0, (duration - t) / 2.5)
        drone = sum(math.sin(2 * math.pi * frequency * t) * 0.055 for frequency in root)
        swell = 0.10 * math.sin(2 * math.pi * (130.813 + 18 * math.sin(t * 0.25)) * t) * min(1.0, t / 2.5)
        bell = 0.11 * math.sin(2 * math.pi * 261.626 * t) * math.exp(-2.2 * max(0.0, t - 2.5))
        impact = 0.18 * math.sin(2 * math.pi * 52 * t) * math.exp(-3.5 * t)
        chime = 0.06 * math.sin(2 * math.pi * 523.251 * t) * math.exp(-2.0 * max(0.0, t - 5.5))
        shimmer = 0.018 * (math.sin(2 * math.pi * 31 * t) + math.sin(2 * math.pi * 43 * t))
        value = max(-0.95, min(0.95, (drone + swell + bell + impact + chime + shimmer) * env))
        pan = 0.82 + 0.18 * math.sin(t * 0.65)
        samples.append(int(value * 32767 * pan))
        samples.append(int(value * 32767 * (2 - pan)))
    with wave.open(str(STATIC / "intro_music.wav"), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(samples.tobytes())


def mix_and_export():
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    music = STATIC / "intro_music.wav"
    voice = STATIC / "intro_voice.mp3"
    output = STATIC / "intro_mix.wav"
    command = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(music),
        "-i", str(voice),
        "-filter_complex",
        "[0:a]volume=0.45,highpass=f=28,lowpass=f=15000[a0];"
        "[1:a]volume=1.14,adelay=700|700,highpass=f=70,lowpass=f=12000[a1];"
        "[a0][a1]amix=inputs=2:duration=longest:normalize=0,"
        "afade=t=in:d=0.8,afade=t=out:st=9.5:d=2.5,dynaudnorm=p=0.82:m=12:f=250[a]",
        "-map", "[a]", "-t", "12", "-ar", "44100", "-ac", "2", str(output),
    ]
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                   text=True, encoding="utf-8", errors="replace", timeout=120)
    encoded = STATIC / "intro_music.mp3"
    subprocess.run([
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(output), "-b:a", "192k", "-ar", "44100", "-ac", "2", str(encoded),
    ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
       text=True, encoding="utf-8", errors="replace", timeout=120)
    for temporary in (music, output):
        try:
            temporary.unlink()
        except OSError:
            pass


async def main():
    synth_music()
    await synth_voice()
    mix_and_export()


if __name__ == "__main__":
    asyncio.run(main())
