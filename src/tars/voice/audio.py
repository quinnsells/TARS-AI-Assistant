"""Microphone capture with simple energy-based endpointing (auto-stop on silence).

Records 16 kHz mono (what Parakeet wants), starts collecting once speech is detected, and stops
after a short trailing silence. Good enough for push-to-talk; a real VAD comes with barge-in.
"""

from __future__ import annotations

import queue


def record_until_silence(
	samplerate: int = 16000,
	silence_sec: float = 1.0,
	max_sec: float = 20.0,
	start_grace_sec: float = 4.0,
	threshold: float = 0.012,
):
	"""Capture until ~`silence_sec` of trailing quiet after speech. Returns a float32 array, or
	None if no speech was detected within `start_grace_sec`."""
	import numpy as np
	import sounddevice as sd

	q: queue.Queue = queue.Queue()

	def callback(indata, frames, time_info, status):  # noqa: ARG001
		q.put(indata.copy())

	block = int(samplerate * 0.05)  # 50 ms blocks
	frames = []
	spoken = False
	silence = 0.0
	elapsed = 0.0

	with sd.InputStream(
		samplerate=samplerate, channels=1, blocksize=block, dtype="float32", callback=callback
	):
		while elapsed < max_sec:
			data = q.get()
			frames.append(data)
			dur = len(data) / samplerate
			elapsed += dur
			rms = float(np.sqrt(np.mean(np.square(data))))
			if rms > threshold:
				spoken = True
				silence = 0.0
			elif spoken:
				silence += dur
				if silence >= silence_sec:
					break
			elif elapsed >= start_grace_sec:
				break  # nobody started talking

	if not spoken:
		return None
	return np.concatenate(frames, axis=0).reshape(-1)
