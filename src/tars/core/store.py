"""SQLite store: the conversation, a rolling summary, and durable memory.

Schema matches CLAUDE.md. SQLite calls are synchronous, so every public method hops to a
thread (`asyncio.to_thread`) to avoid blocking the event loop. Awaits in the turn loop are
sequential, so the single shared connection is never touched concurrently.

Milestone 1 scope: messages are read/written for real; the `memory` table exists and
sqlite-vec is loaded when available, but relevance retrieval + outbound extraction are
deferred to a later milestone.
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
	id         INTEGER PRIMARY KEY,
	session_id TEXT    NOT NULL,
	role       TEXT    NOT NULL,
	modality   TEXT,
	content    TEXT    NOT NULL,
	created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);

CREATE TABLE IF NOT EXISTS session_summary (
	session_id TEXT    PRIMARY KEY,
	summary    TEXT    NOT NULL,
	through_id INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS memory (
	id         INTEGER PRIMARY KEY,
	kind       TEXT,
	text       TEXT    NOT NULL,
	embedding  BLOB,
	created_at INTEGER NOT NULL
);
"""


class Store:
	def __init__(self, path: str) -> None:
		self._conn = sqlite3.connect(path, check_same_thread=False)
		self._conn.row_factory = sqlite3.Row
		self._try_load_vec()
		self._conn.executescript(SCHEMA)
		self._conn.commit()

	def _try_load_vec(self) -> None:
		try:
			import sqlite_vec

			self._conn.enable_load_extension(True)
			sqlite_vec.load(self._conn)
			self._conn.enable_load_extension(False)
		except Exception:
			# sqlite-vec is only needed for memory retrieval (a later milestone).
			pass

	async def add_message(
		self, session_id: str, role: str, content: str, modality: str | None = None
	) -> None:
		await asyncio.to_thread(self._add_message, session_id, role, content, modality)

	def _add_message(self, session_id: str, role: str, content: str, modality: str | None) -> None:
		self._conn.execute(
			"INSERT INTO messages(session_id, role, modality, content, created_at) "
			"VALUES (?, ?, ?, ?, ?)",
			(session_id, role, modality, content, int(time.time())),
		)
		self._conn.commit()

	async def recent_messages(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
		return await asyncio.to_thread(self._recent_messages, session_id, limit)

	def _recent_messages(self, session_id: str, limit: int) -> list[dict[str, Any]]:
		rows = self._conn.execute(
			"SELECT role, content FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
			(session_id, limit),
		).fetchall()
		return [dict(r) for r in reversed(rows)]

	async def messages_after(
		self, session_id: str, after_id: int, limit: int = 50
	) -> list[dict[str, Any]]:
		"""Verbatim messages with id > after_id (i.e. not yet folded into the summary)."""
		return await asyncio.to_thread(self._messages_after, session_id, after_id, limit)

	def _messages_after(self, session_id: str, after_id: int, limit: int) -> list[dict[str, Any]]:
		rows = self._conn.execute(
			"SELECT id, role, content FROM messages WHERE session_id = ? AND id > ? "
			"ORDER BY id ASC LIMIT ?",
			(session_id, after_id, limit),
		).fetchall()
		return [dict(r) for r in rows]

	async def get_summary(self, session_id: str) -> tuple[str | None, int]:
		"""(summary, through_id). (None, 0) when nothing has been summarized yet."""
		return await asyncio.to_thread(self._get_summary, session_id)

	def _get_summary(self, session_id: str) -> tuple[str | None, int]:
		row = self._conn.execute(
			"SELECT summary, through_id FROM session_summary WHERE session_id = ?",
			(session_id,),
		).fetchone()
		return (row["summary"], row["through_id"]) if row else (None, 0)

	async def set_summary(self, session_id: str, summary: str, through_id: int) -> None:
		await asyncio.to_thread(self._set_summary, session_id, summary, through_id)

	def _set_summary(self, session_id: str, summary: str, through_id: int) -> None:
		self._conn.execute(
			"INSERT INTO session_summary(session_id, summary, through_id) VALUES (?, ?, ?) "
			"ON CONFLICT(session_id) DO UPDATE SET summary = excluded.summary, "
			"through_id = excluded.through_id",
			(session_id, summary, through_id),
		)
		self._conn.commit()

	# --- durable memory (cross-session facts) ----------------------------------------------
	# Embedding stays NULL for now; retrieval injects all recent memories. sqlite-vec KNN is the
	# upgrade path once the corpus is large enough to need semantic ranking.

	async def add_memory(self, kind: str, text: str) -> None:
		await asyncio.to_thread(self._add_memory, kind, text)

	def _add_memory(self, kind: str, text: str) -> None:
		self._conn.execute(
			"INSERT INTO memory(kind, text, embedding, created_at) VALUES (?, ?, NULL, ?)",
			(kind, text, int(time.time())),
		)
		self._conn.commit()

	async def recent_memories(self, limit: int = 40) -> list[dict[str, Any]]:
		return await asyncio.to_thread(self._recent_memories_mem, limit)

	def _recent_memories_mem(self, limit: int) -> list[dict[str, Any]]:
		rows = self._conn.execute(
			"SELECT id, kind, text FROM memory ORDER BY id DESC LIMIT ?", (limit,)
		).fetchall()
		return [dict(r) for r in reversed(rows)]

	def close(self) -> None:
		self._conn.close()
