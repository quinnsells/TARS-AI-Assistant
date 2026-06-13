"""Apple (on-device) MCP stdio server: Calendar, Reminders, Contacts — all read-only.

Everything here runs through native macOS frameworks (EventKit, Contacts) via PyObjC, so no
data leaves the machine and there is no OAuth — just a one-time macOS privacy (TCC) grant per
surface. Run `python scripts/grant_apple_access.py` once to trigger those prompts before wiring
this into the core; the grant is remembered for this Python binary.

All tools are annotated `readOnlyHint=True` so the core runs them without a confirm prompt.

Run standalone:  python -m tars.mcp.apple_server
"""

from __future__ import annotations

import datetime
import threading
from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("tars-apple")

try:
	from mcp.types import ToolAnnotations

	_READ_ONLY: dict[str, Any] = {"annotations": ToolAnnotations(readOnlyHint=True)}
except Exception:  # pragma: no cover - depends on installed mcp version
	_READ_ONLY = {}


# --- TCC access helpers -------------------------------------------------------------------
# EventKit/Contacts authorization requests are async (completion-handler) APIs. We block on a
# threading.Event because MCP tools are synchronous; the handler fires on a framework queue.

_ACCESS_WAIT_SECONDS = 30.0


def _await_completion(request_fn) -> tuple[bool, Any]:
	"""Call an async `request...(completionHandler)` API and block for its result."""
	done = threading.Event()
	outcome: dict[str, Any] = {"granted": False, "error": None}

	def handler(granted: bool, error: Any) -> None:
		outcome["granted"] = bool(granted)
		outcome["error"] = error
		done.set()

	request_fn(handler)
	if not done.wait(_ACCESS_WAIT_SECONDS):
		raise RuntimeError("timed out waiting for the macOS permission prompt")
	return outcome["granted"], outcome["error"]


# --- Calendar + Reminders (EventKit) ------------------------------------------------------


def _event_store():
	import EventKit

	return EventKit, EventKit.EKEventStore.alloc().init()


def _ensure_event_access(EventKit, store, entity_type: int, kind: str) -> None:
	status = EventKit.EKEventStore.authorizationStatusForEntityType_(entity_type)
	# 0 notDetermined, 1 restricted, 2 denied, 3 fullAccess/authorized, 4 writeOnly
	if status == 3:
		return
	if status in (1, 2):
		raise RuntimeError(
			f"{kind} access is denied. Grant it in System Settings > Privacy & Security > {kind}."
		)
	# notDetermined -> request (full access; read covers calendar/reminders display)
	if entity_type == 0:
		granted, _ = _await_completion(store.requestFullAccessToEventsWithCompletion_)
	else:
		granted, _ = _await_completion(store.requestFullAccessToRemindersWithCompletion_)
	if not granted:
		raise RuntimeError(f"{kind} access was not granted.")


def _nsdate(EventKit, dt: datetime.datetime):
	from Foundation import NSDate

	return NSDate.dateWithTimeIntervalSince1970_(dt.timestamp())


@mcp.tool(
	description=(
		"List the user's Apple Calendar events within the next `days_ahead` days (default 1, "
		"i.e. through end of today/tomorrow). Read-only."
	),
	**_READ_ONLY,
)
def apple_calendar_events(days_ahead: int = 1) -> str:
	EventKit, store = _event_store()
	_ensure_event_access(EventKit, store, 0, "Calendars")

	now = datetime.datetime.now()
	end = now + datetime.timedelta(days=max(1, days_ahead))
	predicate = store.predicateForEventsWithStartDate_endDate_calendars_(
		_nsdate(EventKit, now), _nsdate(EventKit, end), None
	)
	events = store.eventsMatchingPredicate_(predicate) or []
	if not events:
		return f"No calendar events in the next {days_ahead} day(s)."

	lines = []
	seen = set()  # the same event can appear in multiple calendars; show it once
	for ev in sorted(events, key=lambda e: e.startDate().timeIntervalSince1970()):
		start = datetime.datetime.fromtimestamp(ev.startDate().timeIntervalSince1970())
		title = ev.title() or "(untitled)"
		key = (title, start, ev.isAllDay())
		if key in seen:
			continue
		seen.add(key)
		when = "all day" if ev.isAllDay() else start.strftime("%a %m-%d %H:%M")
		loc = ev.location()
		suffix = f"  @ {loc}" if loc else ""
		lines.append(f"{when}  {title}{suffix}")
	return "Upcoming events:\n" + "\n".join(lines)


@mcp.tool(
	description=(
		"List the user's Apple Reminders. By default only incomplete reminders are returned; "
		"set include_completed=true to include finished ones. Read-only."
	),
	**_READ_ONLY,
)
def apple_reminders(include_completed: bool = False) -> str:
	EventKit, store = _event_store()
	_ensure_event_access(EventKit, store, 1, "Reminders")

	predicate = store.predicateForRemindersInCalendars_(None)

	collected: dict[str, Any] = {}
	done = threading.Event()

	def handler(reminders) -> None:
		collected["reminders"] = list(reminders or [])
		done.set()

	store.fetchRemindersMatchingPredicate_completion_(predicate, handler)
	if not done.wait(_ACCESS_WAIT_SECONDS):
		raise RuntimeError("timed out fetching reminders")

	rows = []
	for r in collected.get("reminders", []):
		if r.isCompleted() and not include_completed:
			continue
		title = r.title() or "(untitled)"
		due = r.dueDateComponents()
		when = ""
		if due is not None:
			y, m, d = due.year(), due.month(), due.day()
			if y and m and d:
				when = f"  (due {y:04d}-{m:02d}-{d:02d})"
		mark = "[x]" if r.isCompleted() else "[ ]"
		rows.append(f"{mark} {title}{when}")
	if not rows:
		return "No reminders." if include_completed else "No incomplete reminders."
	return "Reminders:\n" + "\n".join(rows)


# --- Contacts -----------------------------------------------------------------------------


@mcp.tool(
	description=(
		"Search the user's Apple Contacts by name and return matching people with their email "
		"addresses and phone numbers. Read-only."
	),
	**_READ_ONLY,
)
def apple_contacts_search(query: str) -> str:
	import Contacts

	store = Contacts.CNContactStore.alloc().init()
	status = Contacts.CNContactStore.authorizationStatusForEntityType_(0)  # CNEntityTypeContacts
	if status in (1, 2):
		raise RuntimeError(
			"Contacts access is denied. Grant it in "
			"System Settings > Privacy & Security > Contacts."
		)
	if status == 0:
		granted, _ = _await_completion(
			lambda h: store.requestAccessForEntityType_completionHandler_(0, h)
		)
		if not granted:
			raise RuntimeError("Contacts access was not granted.")

	keys = [
		Contacts.CNContactGivenNameKey,
		Contacts.CNContactFamilyNameKey,
		Contacts.CNContactEmailAddressesKey,
		Contacts.CNContactPhoneNumbersKey,
	]
	predicate = Contacts.CNContact.predicateForContactsMatchingName_(query)
	matches, error = store.unifiedContactsMatchingPredicate_keysToFetch_error_(
		predicate, keys, None
	)
	if error is not None:
		raise RuntimeError(str(error))
	if not matches:
		return f"No contacts matching {query!r}."

	rows = []
	for c in matches:
		name = " ".join(p for p in (c.givenName(), c.familyName()) if p) or "(no name)"
		emails = [str(e.value()) for e in (c.emailAddresses() or [])]
		phones = [str(p.value().stringValue()) for p in (c.phoneNumbers() or [])]
		detail = []
		if emails:
			detail.append("email: " + ", ".join(emails))
		if phones:
			detail.append("phone: " + ", ".join(phones))
		rows.append(f"{name}" + (f"  ({'; '.join(detail)})" if detail else ""))
	return "Contacts:\n" + "\n".join(rows)


if __name__ == "__main__":
	mcp.run()  # stdio transport by default
