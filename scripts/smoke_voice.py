"""Voice stack smoke test: Kokoro TTS -> speaker, then Parakeet STT round-trips the audio back.

No microphone needed — we synthesize a known line, play it, then transcribe the generated WAV and
check STT heard roughly what TTS said. First run downloads the Kokoro (~330MB) and Parakeet
(~0.6-1.2GB) models.

    .venv/bin/python scripts/smoke_voice.py
"""

from __future__ import annotations

import glob
import os
import time

import soundfile as sf

import tars.voice  # noqa: F401  (wires espeak-ng into phonemizer for Kokoro OOV fallback)

TEXT = "Hello Quinn, this is TARS. Voice systems are online and standing by."
PREFIX = "/tmp/tars_tts"
KOKORO = "prince-canuma/Kokoro-82M"
PARAKEET = "mlx-community/parakeet-tdt-0.6b-v3"


def synth() -> str | None:
	from mlx_audio.tts.generate import generate_audio

	for f in glob.glob(PREFIX + "*.wav"):
		os.remove(f)
	t0 = time.perf_counter()
	generate_audio(
		text=TEXT,
		model=KOKORO,
		voice="af_heart",
		file_prefix=PREFIX,
		audio_format="wav",
		join_audio=True,
		save=True,
		play=True,  # you should hear it
		verbose=False,
	)
	print(f"[tts] synth+play in {time.perf_counter() - t0:.2f}s")
	files = sorted(glob.glob(PREFIX + "*.wav"))
	return files[0] if files else None


def transcribe(wav: str) -> str:
	import parakeet_mlx as pk

	t0 = time.perf_counter()
	model = pk.from_pretrained(PARAKEET)
	print(f"[stt] model loaded in {time.perf_counter() - t0:.2f}s")
	t0 = time.perf_counter()
	res = model.transcribe(wav)
	print(f"[stt] transcribed in {time.perf_counter() - t0:.2f}s")
	return getattr(res, "text", str(res))


def main() -> None:
	print(f"TTS: {KOKORO}\nSTT: {PARAKEET}\n")
	wav = synth()
	print(f"[tts] wrote {wav}")
	if not wav:
		raise SystemExit("TTS produced no file")
	data, sr = sf.read(wav)
	print(f"[tts] {len(data) / sr:.2f}s @ {sr}Hz\n")

	heard = transcribe(wav)
	print(f"\nSAID:  {TEXT}")
	print(f"HEARD: {heard}")


if __name__ == "__main__":
	main()
