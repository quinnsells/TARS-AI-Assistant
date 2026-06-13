"""Push-to-talk voice turn (Milestone 2, increment 1).

A global hotkey (default ⌥⌘Enter, system-wide) starts a turn: record until you pause, transcribe
(Parakeet), drive the existing /turn SSE pipeline (effort=fast), and speak the reply (Kokoro).
Write actions that hit the confirm gate are read aloud and approved by a spoken "yes". Pressing
Enter in this terminal also triggers a turn (handy before Accessibility is granted).

Run (core must be running):  .venv/bin/python -m tars.voice.ptt

Permissions on first run:
  • Microphone  — to record you.
  • Accessibility / Input Monitoring — for the global hotkey (System Settings › Privacy &
    Security). Until granted, the hotkey is silent; use Enter in the meantime.

Rebind the hotkey via TARS_VOICE_HOTKEY (pynput syntax, e.g. "<ctrl>+<alt>+t"; tokens:
<cmd> <alt> <ctrl> <shift> <space> <enter>).
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

import httpx
import soundfile as sf

from ..config import load_settings
from .audio import record_until_silence
from .stt import STT
from .tts import TTS

SESSION_ID = os.environ.get("TARS_VOICE_SESSION", "voice-main")
HOTKEY = os.environ.get("TARS_VOICE_HOTKEY", "<cmd>+<alt>+<enter>")


def _record_to_wav() -> str | None:
	audio = record_until_silence()
	if audio is None:
		return None
	tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
	sf.write(tmp.name, audio, 16000)
	return tmp.name


def _spoken_confirm(client: httpx.Client, base: str, event: dict, stt: STT, tts: TTS) -> None:
	summary = (event.get("action") or {}).get("summary", "this action")
	tts.speak(f"I need your confirmation to {summary}. Say yes to proceed, or no to cancel.")
	wav = _record_to_wav()
	answer = stt.transcribe(wav).lower() if wav else ""
	approved = any(w in answer for w in ("yes", "yeah", "yep", "confirm", "go ahead", "do it"))
	print(f"  [confirm] heard {answer!r} -> {'APPROVE' if approved else 'DENY'}")
	client.post(f"{base}/confirm", json={"id": event["id"], "approved": approved})


def _drive_turn(client: httpx.Client, base: str, text: str, stt: STT, tts: TTS) -> str:
	reply = ""
	with client.stream(
		"POST",
		f"{base}/turn",
		json={"session_id": SESSION_ID, "modality": "voice", "content": text, "effort": "fast"},
	) as resp:
		for line in resp.iter_lines():
			if not line or not line.startswith("data:"):
				continue
			event = json.loads(line[5:].strip())
			etype = event["type"]
			if etype == "tool_call":
				print(f"  [tool] {event['name']}")
			elif etype == "confirm_required":
				_spoken_confirm(client, base, event, stt, tts)
			elif etype == "done":
				reply = event["text"]
			elif etype == "error":
				print(f"  [error] {event['message']}")
				reply = "Sorry, something went wrong on my end."
	return reply


def main() -> None:
	settings = load_settings()
	base = f"http://{settings.host}:{settings.port}"

	print("Loading voice models (Parakeet + Kokoro)…")
	stt = STT()
	tts = TTS()

	client = httpx.Client(timeout=None)
	try:
		client.get(f"{base}/health", timeout=3)
	except Exception:
		print(f"⚠️  Core not reachable at {base}. Start it first (uvicorn tars.server:app).")

	busy = threading.Lock()

	def run_one_turn() -> None:
		if not busy.acquire(blocking=False):
			print("  (busy — finish the current turn first)")
			return
		try:
			print("\n🎙  listening… (speak, then pause)")
			wav = _record_to_wav()
			if not wav:
				print("  (no speech detected)")
				return
			heard = stt.transcribe(wav)
			os.unlink(wav)
			if not heard.strip():
				print("  (couldn't transcribe)")
				return
			print(f"You: {heard}")
			reply = _drive_turn(client, base, heard, stt, tts)
			if reply:
				print(f"TARS: {reply}")
				tts.speak(reply)
		finally:
			busy.release()

	def trigger() -> None:
		# Run off the listener/main thread so the hotkey stays responsive.
		threading.Thread(target=run_one_turn, daemon=True).start()

	# Global hotkey listener (best-effort; needs Accessibility permission).
	listener = None
	try:
		from pynput import keyboard

		listener = keyboard.GlobalHotKeys({HOTKEY: trigger})
		listener.start()
		hk = (
			HOTKEY.replace("<cmd>", "⌘")
			.replace("<alt>", "⌥")
			.replace("<ctrl>", "⌃")
			.replace("<shift>", "⇧")
			.replace("<space>", "Space")
			.replace("<enter>", "Enter")
		)
		print(f"Ready. Core: {base} · session: {SESSION_ID}")
		print(f"Hotkey: {hk} (system-wide) — or press Enter here. Ctrl-C to quit.\n")
	except Exception as exc:
		print(f"Ready (hotkey unavailable: {exc}). Press Enter to talk. Ctrl-C to quit.\n")

	try:
		while True:
			input()  # Enter = fallback trigger
			trigger()
	except (EOFError, KeyboardInterrupt):
		print("\nbye.")
	finally:
		if listener is not None:
			listener.stop()
		client.close()


if __name__ == "__main__":
	main()
