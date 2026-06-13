"""Speech-to-text via Parakeet (MLX). Model loads once and stays resident (warm)."""

from __future__ import annotations

DEFAULT_MODEL = "mlx-community/parakeet-tdt-0.6b-v3"


class STT:
	def __init__(self, model_id: str = DEFAULT_MODEL) -> None:
		from parakeet_mlx import from_pretrained

		self.model = from_pretrained(model_id)

	def transcribe(self, wav_path: str) -> str:
		result = self.model.transcribe(wav_path)
		return (getattr(result, "text", "") or "").strip()
