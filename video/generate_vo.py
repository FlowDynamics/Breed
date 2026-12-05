"""Generate DE and EN Hollywood narrator voiceover tracks via edge-tts."""
import asyncio
import json
import os
import subprocess
import edge_tts
import imageio_ffmpeg

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(BASE_DIR, "audio")
os.makedirs(AUDIO_DIR, exist_ok=True)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

CLIPS_DE = [
    ("vo_de_1",  "Sektor Acheron vier. Seit sechs Tagen funkt die Nostromo-Neun ... kein einziges Signal.", "-12%", "-10Hz"),
    ("vo_de_2",  "Sie dachten, die Menschen halten die Stellung. Doch im Dunkeln ... erwacht der Schwarm.", "-12%", "-10Hz"),
    ("vo_de_3",  "Fünf tödliche Alien-Arten. Von lautlosen Lauerern ...", "-12%", "-10Hz"),
    ("vo_de_4a", "über ätzende Säure-Brut ...", "-13%", "-10Hz"),
    ("vo_de_4b", "bis zum unaufhaltsamen Koloss.", "-14%", "-11Hz"),
    ("vo_de_5",  "Gegen Space Marines, Geschütze, Flammenwerfer und Belagerungspanzer.", "-10%", "-10Hz"),
    ("vo_de_6",  "Plane jeden Zug. Mutier deinen Schwarm. Erobere jedes Deck, in Echtzeit.", "-10%", "-10Hz"),
    ("vo_de_7",  "Breed.", "-26%", "-14Hz"),
    ("vo_de_8",  "Jetzt kostenlos für Android bei Google Play.", "-10%", "-9Hz"),
]

CLIPS_EN = [
    ("vo_en_1",  "Sector Acheron Four. For six days, the Nostromo-Nine has sent ... no signal.", "-12%", "-10Hz"),
    ("vo_en_2",  "They thought the marines could hold the line. But in the dark ... the brood awakens.", "-12%", "-10Hz"),
    ("vo_en_3",  "Five lethal alien species. From silent Stalkers ...", "-12%", "-10Hz"),
    ("vo_en_4a", "to corrosive Acid Brood ...", "-13%", "-10Hz"),
    ("vo_en_4b", "to the unstoppable Colossus.", "-14%", "-11Hz"),
    ("vo_en_5",  "Against Space Marines, auto-turrets, pyro guards, and siege tanks.", "-10%", "-10Hz"),
    ("vo_en_6",  "Plan every move. Mutate your brood. Conquer every deck, in real time.", "-10%", "-10Hz"),
    ("vo_en_7",  "Breed.", "-26%", "-14Hz"),
    ("vo_en_8",  "Download free on Android, now on Google Play.", "-10%", "-9Hz"),
]


def probe_duration_wav(wav_path: str) -> float:
    import wave
    with wave.open(wav_path, "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def mp3_to_wav_48k_trimmed(mp3_path: str, wav_path: str) -> float:
    """Decode MP3 to 48kHz mono PCM16 WAV with gentle edge silence trim."""
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-i", mp3_path,
        "-af", "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-48dB,areverse,silenceremove=start_periods=1:start_silence=0.05:start_threshold=-48dB,areverse",
        "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le",
        wav_path,
    ]
    subprocess.run(cmd, check=True)
    return probe_duration_wav(wav_path)


async def gen_all():
    meta = {"de": {}, "en": {}}
    for lang, voice, clips in [
        ("de", "de-DE-ChristophNeural", CLIPS_DE),
        ("en", "en-US-ChristopherNeural", CLIPS_EN),
    ]:
        for key, text, rate, pitch in clips:
            mp3_path = os.path.join(AUDIO_DIR, f"{key}.mp3")
            wav_path = os.path.join(AUDIO_DIR, f"{key}.wav")
            comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
            await comm.save(mp3_path)
            dur = mp3_to_wav_48k_trimmed(mp3_path, wav_path)
            meta[lang][key] = {"text": text, "dur": round(dur, 3), "mp3": mp3_path, "wav": wav_path}
            print(f"[{lang.upper()}] {key:10s}  {dur:5.2f}s  | {text}")
    meta_path = os.path.join(AUDIO_DIR, "vo_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    print("Saved", meta_path)


if __name__ == "__main__":
    asyncio.run(gen_all())
