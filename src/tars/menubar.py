"""TARS menu-bar app — a tiny status indicator + launcher for the command center.

Shows a colored status dot in the macOS menu bar (green = brain online, red = offline,
black = core unreachable), with a menu to open the web command center and see live status.

Run:  .venv/bin/python -m tars.menubar   (needs the [ui] extra: pip install -e ".[ui]")
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.request

import rumps

URL = os.environ.get("TARS_URL", "http://127.0.0.1:8765")


def _fetch_status() -> dict | None:
	try:
		with urllib.request.urlopen(f"{URL}/status", timeout=2) as resp:
			return json.loads(resp.read().decode())
	except Exception:
		return None


def _open_command_center() -> None:
	chrome = "/Applications/Google Chrome.app"
	# Prefer a frameless app-mode window for the command-center feel; else default browser.
	if os.path.isdir(chrome):
		subprocess.Popen(["open", "-na", "Google Chrome", "--args", f"--app={URL}"])
	else:
		subprocess.Popen(["open", URL])


class TARSBar(rumps.App):
	def __init__(self) -> None:
		super().__init__("⚫ TARS", quit_button=None)
		self.brain_item = rumps.MenuItem("Brain: —")
		self.providers_item = rumps.MenuItem("Subsystems: —")
		self.menu = [
			rumps.MenuItem("Open Command Center", callback=lambda _: _open_command_center()),
			None,
			self.brain_item,
			self.providers_item,
			None,
			rumps.MenuItem("Quit", callback=rumps.quit_application),
		]
		self.refresh(None)

	@rumps.timer(10)
	def refresh(self, _) -> None:
		s = _fetch_status()
		if s is None:
			self.title = "⚫ TARS"
			self.brain_item.title = "Brain: core unreachable"
			self.providers_item.title = "Subsystems: —"
			return
		online = bool(s.get("brain", {}).get("online"))
		self.title = ("🟢" if online else "🔴") + " TARS"
		model = s.get("brain", {}).get("model", "—")
		self.brain_item.title = f"Brain: {'online' if online else 'offline'} · {model}"
		provs = s.get("providers", [])
		up = sum(1 for p in provs if p.get("connected"))
		names = ", ".join(p["label"].title() for p in provs if p.get("connected")) or "none"
		self.providers_item.title = f"Subsystems: {up}/{len(provs)} · {names}"


def main() -> None:
	TARSBar().run()


if __name__ == "__main__":
	main()
