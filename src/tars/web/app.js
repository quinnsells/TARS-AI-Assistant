/* TARS · Command Center — client logic.
   Streams POST /turn (SSE), renders telemetry from /status, resolves confirms via /confirm. */

"use strict";

const $ = (sel) => document.querySelector(sel);

const stream = $("#stream");
const input = $("#input");
const form = $("#command");
const sendBtn = $("#send");
const effortBtn = $("#effort");

let effort = localStorage.getItem("tars.effort") || "deep";
let sessionId = localStorage.getItem("tars.session") || newSessionId();
let turnCount = 0;
let busy = false;

function newSessionId() {
	const id = "cc-" + Math.random().toString(36).slice(2, 8);
	localStorage.setItem("tars.session", id);
	return id;
}

/* ---------- boot sequence ---------- */
const BOOT_LINES = [
	"› TARS CORE v0.1 — initializing",
	"› establishing core link …………… OK",
	"› mounting subsystems …………………… OK",
	"› context engine …………………………… NOMINAL",
	"› ALL SYSTEMS NOMINAL. Welcome back.",
];

function runBoot() {
	const log = $("#boot-log");
	let line = 0;
	const tick = () => {
		if (line >= BOOT_LINES.length) {
			setTimeout(() => {
				$("#boot").classList.add("gone");
				$("#console").classList.add("live");
				input.focus();
				greet();
			}, 360);
			return;
		}
		log.textContent += BOOT_LINES[line] + "\n";
		line++;
		setTimeout(tick, 230 + Math.random() * 160);
	};
	tick();
}

function greet() {
	if (turnCount > 0) return;
	sysLine("SESSION " + sessionId.toUpperCase() + " — channel open");
}

/* ---------- clock ---------- */
function pad(n) { return String(n).padStart(2, "0"); }
function tickClock() {
	const d = new Date();
	const start = new Date(d.getFullYear(), 0, 0);
	const doy = Math.floor((d - start) / 86400000);
	$("#clock").textContent =
		d.getFullYear() + "." + String(doy).padStart(3, "0") + " · " +
		pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
}
setInterval(tickClock, 1000);
tickClock();

/* ---------- telemetry ---------- */
function fmtUptime(s) {
	if (s < 60) return s + "s";
	if (s < 3600) return Math.floor(s / 60) + "m " + (s % 60) + "s";
	return Math.floor(s / 3600) + "h " + Math.floor((s % 3600) / 60) + "m";
}

function setLed(el, state) {
	el.classList.remove("on", "off", "warn");
	el.classList.add(state);
}

async function refreshStatus() {
	try {
		const r = await fetch("/status");
		const s = await r.json();
		setLed($("#link-led"), "on");
		$("#link-label").textContent = "CORE LINK";

		const online = s.brain && s.brain.online;
		setLed($("#brain-led"), online ? "on" : "off");
		$("#brain-state").textContent = online ? "ONLINE" : "OFFLINE";
		$("#brain-state").style.color = online ? "var(--green)" : "var(--red)";
		$("#model-name").textContent = (s.brain && s.brain.model) || "—";
		$("#uptime").textContent = fmtUptime(s.uptime_s || 0);
		$("#tool-count").textContent = (s.tool_count || 0) + " TOOLS";
		$("#session-id").textContent = sessionId;
		$("#turn-count").textContent = turnCount;

		renderProviders(s.providers || []);
	} catch (e) {
		setLed($("#link-led"), "off");
		$("#link-label").textContent = "NO LINK";
		setLed($("#brain-led"), "off");
		$("#brain-state").textContent = "UNREACHABLE";
	}
}

function renderProviders(providers) {
	const box = $("#providers");
	box.innerHTML = "";
	for (const p of providers) {
		const row = document.createElement("div");
		row.className = "provider";
		const led = document.createElement("span");
		led.className = "led";
		setLed(led, p.connected ? "on" : "off");
		const info = document.createElement("div");
		info.className = "provider-info";
		const name = document.createElement("span");
		name.className = "provider-name" + (p.connected ? "" : " dim");
		name.textContent = p.label;
		const surf = document.createElement("span");
		surf.className = "provider-surf";
		surf.textContent = p.surfaces || "";
		info.appendChild(name);
		info.appendChild(surf);
		if (p.connected && p.tools.length) {
			const tools = document.createElement("span");
			tools.className = "provider-tools";
			tools.textContent = p.tools.join(" · ");
			info.appendChild(tools);
		} else if (!p.connected) {
			const off = document.createElement("span");
			off.className = "provider-tools";
			off.style.color = "var(--muted-deep)";
			off.textContent = "not configured";
			info.appendChild(off);
		}
		row.appendChild(led);
		row.appendChild(info);
		box.appendChild(row);
	}
}

/* ---------- rendering helpers ---------- */
function scrollDown() { stream.scrollTop = stream.scrollHeight; }

function el(tag, cls, text) {
	const e = document.createElement(tag);
	if (cls) e.className = cls;
	if (text != null) e.textContent = text;
	return e;
}

function sysLine(text) {
	const e = el("div", "sys-line", "— " + text + " —");
	stream.appendChild(e);
	scrollDown();
}

function userMsg(text) {
	const m = el("div", "msg user");
	m.appendChild(el("div", "msg-tag", "OPERATOR"));
	m.appendChild(el("div", "bubble", text));
	stream.appendChild(m);
	scrollDown();
}

function assistantMsg() {
	const m = el("div", "msg assistant");
	m.appendChild(el("div", "msg-tag", "TARS"));
	const bubble = el("div", "bubble");
	const caret = el("span", "caret");
	bubble.appendChild(caret);
	m.appendChild(bubble);
	stream.appendChild(m);
	scrollDown();
	return { bubble, caret, raw: "" };
}

function escapeHtml(s) {
	return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// Render Markdown + LaTeX. Math is stashed behind placeholders BEFORE markdown so that
// underscores/asterisks inside formulas (x_i, a*b) aren't mangled into emphasis; KaTeX then
// renders the restored delimiters in-place.
function renderRich(src) {
	if (typeof marked === "undefined") return escapeHtml(src).replace(/\n/g, "<br>");
	const math = [];
	const stash = (m) => "@@MATH" + (math.push(m) - 1) + "@@";
	let text = src
		.replace(/\$\$([\s\S]+?)\$\$/g, stash)
		.replace(/\\\[([\s\S]+?)\\\]/g, stash)
		.replace(/\\\(([\s\S]+?)\\\)/g, stash)
		.replace(/\$(?!\s)([^$\n]+?)\$/g, stash);
	let html = marked.parse(text, { gfm: true, breaks: true });
	html = html.replace(/@@MATH(\d+)@@/g, (_, i) => math[Number(i)]);
	return html;
}

function renderMath(elt) {
	if (typeof renderMathInElement === "undefined") return;
	try {
		renderMathInElement(elt, {
			delimiters: [
				{ left: "$$", right: "$$", display: true },
				{ left: "\\[", right: "\\]", display: true },
				{ left: "\\(", right: "\\)", display: false },
				{ left: "$", right: "$", display: false },
			],
			throwOnError: false,
		});
	} catch (e) { /* leave raw on failure */ }
}

function toolChip(name, args) {
	const chip = el("div", "tool-chip");
	chip.appendChild(el("span", "spinner"));
	chip.appendChild(el("span", "tname", name));
	let a = "";
	try { a = JSON.stringify(args); } catch (e) { a = ""; }
	if (a && a !== "{}") {
		if (a.length > 80) a = a.slice(0, 77) + "…";
		chip.appendChild(el("span", "args", a));
	}
	stream.appendChild(chip);
	scrollDown();
	return chip;
}

function confirmCard(id, action) {
	const card = el("div", "confirm-card");
	const head = el("div", "ch");
	head.appendChild(el("span", "warn-led"));
	head.appendChild(el("span", null, "CONFIRMATION REQUIRED"));
	card.appendChild(head);
	const summary = (action && (action.summary || action.tool)) || "write action";
	card.appendChild(el("div", "summary", summary));
	const actions = el("div", "confirm-actions");
	const approve = el("button", "btn-approve", "▸ APPROVE");
	const deny = el("button", "btn-deny", "✕ DENY");
	actions.appendChild(approve);
	actions.appendChild(deny);
	card.appendChild(actions);
	stream.appendChild(card);
	scrollDown();

	const resolve = async (approved) => {
		approve.disabled = deny.disabled = true;
		try {
			await fetch("/confirm", {
				method: "POST",
				headers: { "Content-Type": "application/json" },
				body: JSON.stringify({ id, approved }),
			});
		} catch (e) { /* surfaced by stream */ }
		card.classList.add("resolved");
		const verdict = el("div", "confirm-verdict");
		verdict.style.color = approved ? "var(--green)" : "var(--red)";
		verdict.textContent = approved ? "✓ APPROVED" : "✕ DENIED";
		card.appendChild(verdict);
	};
	approve.addEventListener("click", () => resolve(true));
	deny.addEventListener("click", () => resolve(false));
}

/* ---------- the turn ---------- */
async function sendTurn(text) {
	busy = true;
	sendBtn.disabled = true;
	userMsg(text);
	turnCount++;
	$("#turn-count").textContent = turnCount;

	let asst = null;
	const ensureAsst = () => { if (!asst) asst = assistantMsg(); return asst; };

	try {
		const resp = await fetch("/turn", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify({ session_id: sessionId, modality: "text", content: text, effort }),
		});
		const reader = resp.body.getReader();
		const decoder = new TextDecoder();
		let buf = "";
		while (true) {
			const { value, done } = await reader.read();
			if (done) break;
			buf += decoder.decode(value, { stream: true });
			const lines = buf.split("\n");
			buf = lines.pop();
			for (const line of lines) {
				if (!line.startsWith("data:")) continue;
				const payload = line.slice(5).trim();
				if (!payload) continue;
				handleEvent(JSON.parse(payload), ensureAsst);
			}
		}
	} catch (e) {
		const err = el("div", "error-line", "LINK ERROR: " + e.message);
		stream.appendChild(err);
	} finally {
		if (asst && asst.caret) asst.caret.remove();
		busy = false;
		sendBtn.disabled = false;
		input.focus();
		scrollDown();
	}
}

let activeChip = null;
function handleEvent(ev, ensureAsst) {
	switch (ev.type) {
		case "token": {
			const a = ensureAsst();
			a.raw += ev.text;
			a.bubble.textContent = a.raw; // plain while streaming; rich render on done
			a.bubble.appendChild(a.caret);
			scrollDown();
			break;
		}
		case "tool_call":
			activeChip = toolChip(ev.name, ev.args);
			break;
		case "tool_result":
			if (activeChip) {
				activeChip.classList.add(ev.ok ? "done" : "fail");
				activeChip = null;
			}
			break;
		case "confirm_required":
			confirmCard(ev.id, ev.action);
			break;
		case "done": {
			const a = ensureAsst();
			if (ev.text) a.raw = ev.text;
			if (a.caret) a.caret.remove();
			a.bubble.classList.add("rendered");
			a.bubble.innerHTML = renderRich(a.raw);
			renderMath(a.bubble);
			scrollDown();
			break;
		}
		case "error": {
			const err = el("div", "error-line", "ERROR: " + ev.message);
			stream.appendChild(err);
			break;
		}
	}
}

/* ---------- input wiring ---------- */
function autoGrow() {
	input.style.height = "auto";
	input.style.height = Math.min(input.scrollHeight, 160) + "px";
}
input.addEventListener("input", autoGrow);
input.addEventListener("keydown", (e) => {
	if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
});
form.addEventListener("submit", (e) => {
	e.preventDefault();
	const text = input.value.trim();
	if (!text || busy) return;
	input.value = "";
	autoGrow();
	sendTurn(text);
});

function applyEffort() {
	effortBtn.dataset.mode = effort;
	$("#effort-label").textContent = effort.toUpperCase();
	$("#mode-label").textContent = effort.toUpperCase();
}
effortBtn.addEventListener("click", () => {
	effort = effort === "deep" ? "fast" : "deep";
	localStorage.setItem("tars.effort", effort);
	applyEffort();
});

$("#reset-session").addEventListener("click", () => {
	sessionId = newSessionId();
	turnCount = 0;
	stream.innerHTML = "";
	$("#session-id").textContent = sessionId;
	$("#turn-count").textContent = "0";
	sysLine("SESSION " + sessionId.toUpperCase() + " — channel open");
	input.focus();
});

/* ---------- start ---------- */
applyEffort();
refreshStatus();
setInterval(refreshStatus, 8000);
runBoot();
