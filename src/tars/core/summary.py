"""Rolling conversation summary — keeps the prompt small and the model from drowning in (or
anchoring on) stale turns.

Recent turns stay verbatim; once the unsummarized buffer grows past a threshold, the older turns
are folded into a running summary and the watermark (`through_id`) advances. This runs as a
fire-and-forget pass AFTER a turn responds, so it never adds to perceived latency.
"""

from __future__ import annotations

from typing import Any

from .llm import LLMClient
from .store import Store

# Fold when more than this many unsummarized messages have accumulated...
SUMMARIZE_THRESHOLD = 20
# ...always leaving this many most-recent messages verbatim.
KEEP_VERBATIM = 8

_SUMMARY_SYSTEM = """\
You maintain a running summary of an ongoing conversation between the operator and TARS (their
assistant). Given the PRIOR SUMMARY and the NEW MESSAGES, write an updated summary that preserves
what stays useful later: durable facts and preferences about the operator, decisions reached,
tasks in progress, and open threads or follow-ups. Drop pleasantries and one-off chatter. Be
concise — short bullet lines or a tight paragraph, under ~180 words. Output only the summary.\
"""


def _format(messages: list[dict[str, Any]]) -> str:
	lines = []
	for m in messages:
		who = {"user": "Operator", "assistant": "TARS", "tool": "Tool"}.get(m["role"], m["role"])
		lines.append(f"{who}: {m['content']}")
	return "\n".join(lines)


async def summarize(llm: LLMClient, prior: str | None, messages: list[dict[str, Any]]) -> str:
	user = (
		f"PRIOR SUMMARY:\n{prior or '(none yet)'}\n\n"
		f"NEW MESSAGES:\n{_format(messages)}\n\nUpdated summary:"
	)
	return await llm.complete(
		[
			{"role": "system", "content": _SUMMARY_SYSTEM},
			{"role": "user", "content": user},
		],
		temperature=0.2,
	)


async def maybe_summarize(session_id: str, store: Store, llm: LLMClient) -> None:
	"""Fold old turns into the summary if the verbatim buffer has grown too large.

	Safe to call fire-and-forget: it swallows its own errors so a summary hiccup never affects
	the conversation.
	"""
	try:
		prior, through_id = await store.get_summary(session_id)
		buffer = await store.messages_after(session_id, through_id, limit=200)
		if len(buffer) <= SUMMARIZE_THRESHOLD:
			return
		to_fold = buffer[:-KEEP_VERBATIM]
		if not to_fold:
			return
		new_through = to_fold[-1]["id"]
		new_summary = await summarize(llm, prior, to_fold)
		if new_summary:
			await store.set_summary(session_id, new_summary, new_through)
	except Exception as exc:  # never let summarization break a turn
		print(f"[summary] skipped for {session_id}: {exc}")
