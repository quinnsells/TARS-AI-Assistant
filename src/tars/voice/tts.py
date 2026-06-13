"""Text-to-speech via Kokoro (MLX). Model loads once and stays resident (warm).

Importing the package (`tars.voice`) has already wired espeak-ng into phonemizer, so OOV words
are handled. `speak()` is blocking (synth + play); the streaming sentence pipeline comes later.
"""

from __future__ import annotations

DEFAULT_MODEL = "prince-canuma/Kokoro-82M"
DEFAULT_VOICE = "af_heart"
SAMPLE_RATE = 24000


class TTS:
	def __init__(self, model_id: str = DEFAULT_MODEL, voice: str = DEFAULT_VOICE) -> None:
		from mlx_audio.tts.utils import load_model

		self.model = load_model(model_id)
		self.voice = voice

	def synth(self, text: str):
		"""Return a float32 mono waveform at SAMPLE_RATE for `text`."""
		import numpy as np

		segments = self.model.generate(text=text, voice=self.voice, speed=1.0)
		chunks = [np.asarray(seg.audio, dtype=np.float32).reshape(-1) for seg in segments]
		if not chunks:
			return np.zeros(0, dtype=np.float32)
		return np.concatenate(chunks)

	def speak(self, text: str) -> None:
		import sounddevice as sd

		audio = self.synth(text)
		if len(audio):
			sd.play(audio, SAMPLE_RATE)
			sd.wait()
