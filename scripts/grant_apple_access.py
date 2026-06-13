"""Trigger the macOS privacy (TCC) prompts for Calendar, Reminders, and Contacts.

Run this ONCE, directly from your terminal, before wiring the Apple MCP server into the core:

    python scripts/grant_apple_access.py

macOS attributes the permission to the requesting binary, so granting here lets the Apple MCP
server (same Python) read these surfaces afterward without re-prompting. If you previously
denied a prompt, flip it back on in System Settings > Privacy & Security.
"""

from __future__ import annotations

import threading
from typing import Any

_WAIT = 60.0


def _await(request_fn) -> bool:
	done = threading.Event()
	out: dict[str, Any] = {"granted": False}

	def handler(granted, error=None):  # contacts handler passes (granted, error)
		out["granted"] = bool(granted)
		done.set()

	request_fn(handler)
	if not done.wait(_WAIT):
		print("  timed out waiting for the prompt")
		return False
	return out["granted"]


def grant_calendar() -> None:
	import EventKit

	store = EventKit.EKEventStore.alloc().init()
	status = EventKit.EKEventStore.authorizationStatusForEntityType_(0)
	if status == 3:
		print("Calendar: already granted ✅")
		return
	print("Calendar: requesting access (watch for the system prompt)…")
	print(
		"  granted ✅" if _await(store.requestFullAccessToEventsWithCompletion_) else "  denied ❌"
	)


def grant_reminders() -> None:
	import EventKit

	store = EventKit.EKEventStore.alloc().init()
	status = EventKit.EKEventStore.authorizationStatusForEntityType_(1)
	if status == 3:
		print("Reminders: already granted ✅")
		return
	print("Reminders: requesting access (watch for the system prompt)…")
	ok = _await(store.requestFullAccessToRemindersWithCompletion_)
	print("  granted ✅" if ok else "  denied ❌")


def grant_contacts() -> None:
	import Contacts

	store = Contacts.CNContactStore.alloc().init()
	status = Contacts.CNContactStore.authorizationStatusForEntityType_(0)
	if status == 3:
		print("Contacts: already granted ✅")
		return
	print("Contacts: requesting access (watch for the system prompt)…")
	ok = _await(lambda h: store.requestAccessForEntityType_completionHandler_(0, h))
	print("  granted ✅" if ok else "  denied ❌")


def main() -> None:
	print("Requesting macOS access for TARS (Calendar, Reminders, Contacts).\n")
	grant_calendar()
	grant_reminders()
	grant_contacts()
	print("\nDone. Re-run this anytime to check status.")


if __name__ == "__main__":
	main()
