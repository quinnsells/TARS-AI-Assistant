"""Voice adapter (Milestone 2): Parakeet STT + Kokoro TTS + push-to-talk mic/speaker loop.

Importing this package wires the pip-bundled espeak-ng (via espeakng-loader) into phonemizer, so
Kokoro's out-of-vocabulary fallback works without a system `brew install espeak-ng`. This must
happen before mlx-audio builds its Kokoro pipeline, so we do it at package import.
"""

from __future__ import annotations


def _wire_espeak() -> None:
	try:
		import espeakng_loader
		from phonemizer.backend.espeak.wrapper import EspeakWrapper

		EspeakWrapper.set_library(espeakng_loader.get_library_path())
		try:
			EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
		except Exception:
			pass  # older phonemizer finds data relative to the library
	except Exception:
		pass  # if unavailable, Kokoro still handles in-vocabulary words


_wire_espeak()
