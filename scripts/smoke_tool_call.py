"""Smoke test against a running oMLX server (Milestone 1 acceptance).

  1. lists served models,
  2. streams a short generation and reports tokens/sec,
  3. issues a request with one tool and confirms the model emits a tool call.

Usage:  python scripts/smoke_tool_call.py
Env:    OMLX_BASE_URL (default http://127.0.0.1:8000/v1), TARS_MODEL
"""

from __future__ import annotations

import json
import os
import time

import httpx

from tars.config import load_settings

_settings = load_settings()
BASE_URL = os.environ.get("OMLX_BASE_URL", _settings.omlx_base_url).rstrip("/")
MODEL = os.environ.get("TARS_MODEL", _settings.model)
HEADERS = {"Authorization": f"Bearer {_settings.omlx_api_key}"} if _settings.omlx_api_key else {}

TIME_TOOL = {
	"type": "function",
	"function": {
		"name": "get_time",
		"description": "Get the current local date and time.",
		"parameters": {"type": "object", "properties": {}},
	},
}


def list_models(client: httpx.Client) -> None:
	resp = client.get(f"{BASE_URL}/models")
	resp.raise_for_status()
	ids = [m["id"] for m in resp.json().get("data", [])]
	print(f"[models] {ids}")


def measure_tps(client: httpx.Client) -> None:
	payload = {
		"model": MODEL,
		"messages": [{"role": "user", "content": "Write two sentences about the ocean."}],
		"stream": True,
		"temperature": 0.7,
	}
	tokens = 0
	start = time.perf_counter()
	first_token_at = None
	with client.stream("POST", f"{BASE_URL}/chat/completions", json=payload, timeout=None) as resp:
		resp.raise_for_status()
		for line in resp.iter_lines():
			if not line or not line.startswith("data:"):
				continue
			data = line[len("data:") :].strip()
			if data == "[DONE]":
				break
			delta = (json.loads(data).get("choices") or [{}])[0].get("delta") or {}
			if delta.get("content"):
				if first_token_at is None:
					first_token_at = time.perf_counter()
				tokens += 1
	elapsed = time.perf_counter() - start
	ttft = (first_token_at - start) if first_token_at else float("nan")
	tps = tokens / elapsed if elapsed else 0.0
	print(
		f"[tps] {tokens} chunks in {elapsed:.2f}s -> {tps:.1f} chunk/s; ttft {ttft * 1000:.0f} ms"
	)


def check_tool_call(client: httpx.Client) -> None:
	payload = {
		"model": MODEL,
		"messages": [{"role": "user", "content": "What time is it right now?"}],
		"tools": [TIME_TOOL],
		"temperature": 0.2,
	}
	resp = client.post(f"{BASE_URL}/chat/completions", json=payload, timeout=None)
	resp.raise_for_status()
	message = resp.json()["choices"][0]["message"]
	calls = message.get("tool_calls") or []
	if calls:
		names = [c["function"]["name"] for c in calls]
		print(f"[tool] model requested tool call(s): {names}  ✅")
	else:
		print(f"[tool] no tool call; model replied directly: {message.get('content')!r}  ⚠️")


def main() -> None:
	print(f"oMLX @ {BASE_URL}  model={MODEL}")
	with httpx.Client(headers=HEADERS) as client:
		list_models(client)
		measure_tps(client)
		check_tool_call(client)


if __name__ == "__main__":
	main()
