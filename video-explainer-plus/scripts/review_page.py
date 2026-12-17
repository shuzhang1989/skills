"""Chaptered browser review console: 2-tier chapter + zoomable scene timeline, NLE keyboard shortcuts,
2-tab right rail (Notes with categories/filter/Sent History | searchable synced Transcript), parallel frame
capture, Range + ETag cached video serving, and poll/ack feedback protocol."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import html, json, os, re, subprocess, sys, threading, time, uuid, webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import urlopen

MEDIA_EXTS = frozenset({".mp4", ".webm", ".mov", ".m4v", ".m4a", ".wav", ".mp3", ".ogg", ".jpg", ".jpeg", ".png", ".webp"})
CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
SENTENCE_END_RE = re.compile(r"[.!?。！？…]+[\"'”’)\]]*$")

CSS = """
:root, :root[data-theme="dark"] {
  --canvas: #171614; --rail: #1f1e1b; --card: #262420; --card-border: #34322d; --hair: #2f2d29;
  --strong-border: #44403a; --txt: #eae7e0; --strong-txt: #f4f1ea; --mute: #9c968a; --faint: #6e6961;
  --soft: #2c2a26; --chip: #2e2c27; --input-bg: #1c1b18; --focus: #5a554c; --danger: #d9705f;
  --btn-bg: #f0ede6; --btn-fg: #1b1a16; --band: #2a2825; --band-alt: #24221f; --band-cur: #3d3832;
  --chap: #23211e; --chap-alt: #2a2723; --chap-cur: #423c33; --accent: #e0a800; --pin: #e0a800;
  --cat-active-bg: #e0a800; --cat-active-fg: #1b1a16; --tx-active: #332f28; --ok: #68b87a;
}
:root[data-theme="light"] {
  --canvas: #eceae4; --rail: #fbfaf7; --card: #ffffff; --card-border: #e6e3db; --hair: #e2dfd7;
  --strong-border: #d5d0c4; --txt: #26241e; --strong-txt: #1b1a16; --mute: #7c786e; --faint: #a8a399;
  --soft: #f2f0ea; --chip: #f2efe8; --input-bg: #fdfcfa; --focus: #b9b4a8; --danger: #b23b2e;
  --btn-bg: #1b1a16; --btn-fg: #fbfaf7; --band: #dfdcd4; --band-alt: #e7e4dd; --band-cur: #ccc7bc;
  --chap: #e5e2da; --chap-alt: #dcd8ce; --chap-cur: #c7c1b3; --accent: #b88400; --pin: #c99500;
  --cat-active-bg: #1b1a16; --cat-active-fg: #fbfaf7; --tx-active: #f1ead8; --ok: #2d7a43;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
button, textarea, input, select { font: inherit; color: inherit; }
html, body { height: 100%; overflow: hidden; }
body { background: var(--canvas); color: var(--txt); font: 13px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, sans-serif; -webkit-font-smoothing: antialiased; display: flex; }

.stage { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: center; justify-content: flex-start; gap: 10px; padding: 16px 24px; }
.player { --ratio: 1.777778; position: relative; flex: none; width: min(100%, calc((100vh - 208px) * var(--ratio))); aspect-ratio: var(--ratio); background: #000; border-radius: 10px; overflow: hidden; }
.player video, .player canvas, .player img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
.player video { opacity: 0; pointer-events: none; }
.player canvas { cursor: pointer; }
.player img { pointer-events: none; }
.media-status { color: var(--danger); min-height: 0; font-size: 12px; }
.media-status:empty { display: none; }

.controls { position: relative; width: min(100%, 960px); display: flex; flex-direction: column; gap: 7px; }
.row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.play { width: 30px; height: 30px; border-radius: 50%; border: 1px solid var(--strong-border); background: var(--card); display: flex; align-items: center; justify-content: center; cursor: pointer; font-size: 11px; flex: none; }
.play:hover { border-color: var(--focus); }
.tc { font: 12px ui-monospace, SFMono-Regular, Menlo, monospace; color: var(--strong-txt); white-space: nowrap; }
.tc span { color: var(--faint); }
.chip { padding: 2px 8px; border-radius: 999px; background: var(--chip); color: var(--mute); font-size: 11px; font-weight: 600; white-space: nowrap; }
.chip.accent { color: var(--strong-txt); border: 1px solid var(--strong-border); }
.chip.shuttle { background: var(--accent); color: #1b1a16; }
.chip.cat { font-size: 10px; padding: 1px 7px; background: var(--soft); border: 1px solid var(--hair); color: var(--txt); }
.speed { padding: 3px 22px 3px 10px; border: 1px solid var(--strong-border); border-radius: 999px; background: var(--card) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='8' height='5'%3E%3Cpath d='M0 0l4 5 4-5z' fill='%239c968a'/%3E%3C/svg%3E") no-repeat right 9px center; font: 600 11.5px ui-monospace, monospace; color: var(--strong-txt); cursor: pointer; appearance: none; -webkit-appearance: none; }
.speed:hover { border-color: var(--focus); }
.icon-btn { width: 26px; height: 26px; display: flex; align-items: center; justify-content: center; border: 1px solid var(--hair); border-radius: 7px; background: var(--soft); font-size: 12.5px; line-height: 1; cursor: pointer; flex: none; }
.icon-btn:hover { border-color: var(--strong-border); color: var(--strong-txt); }
.push { margin-left: auto; }

.timeline-stack { display: flex; flex-direction: column; gap: 5px; }
.tier-row { display: flex; align-items: center; gap: 8px; }
.tier-lbl { font-size: 10px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; color: var(--faint); width: 52px; flex: none; }
.zoom-group { display: inline-flex; gap: 3px; background: var(--soft); border: 1px solid var(--hair); border-radius: 6px; padding: 2px; }
.zoom-btn { border: 0; background: transparent; color: var(--mute); font-size: 10.5px; font-weight: 600; padding: 2px 7px; border-radius: 4px; cursor: pointer; }
.zoom-btn:hover { color: var(--strong-txt); }
.zoom-btn.active { background: var(--card); color: var(--strong-txt); box-shadow: 0 1px 2px rgba(0,0,0,0.18); }
.zoom-info { font-size: 11px; color: var(--mute); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

#chap-bar { position: relative; height: 24px; border-radius: 6px; overflow: hidden; background: var(--chap); cursor: pointer; user-select: none; border: 1px solid var(--hair); }
.chap-band { position: absolute; top: 0; bottom: 0; background: var(--chap); border-right: 1px solid var(--canvas); font: 600 10.5px -apple-system, BlinkMacSystemFont, sans-serif; color: var(--mute); padding: 4px 6px 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; transition: background .12s; }
.chap-band:nth-child(even) { background: var(--chap-alt); }
.chap-band:hover { color: var(--strong-txt); }
.chap-band.cur { background: var(--chap-cur); color: var(--strong-txt); box-shadow: inset 0 -2px 0 var(--accent); }
.chap-band.nolabel { color: transparent; }
.chap-pin { position: absolute; bottom: 2px; width: 5px; height: 5px; margin-left: -2.5px; border-radius: 50%; background: var(--pin); z-index: 4; pointer-events: none; }
#chap-head { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; background: var(--strong-txt); pointer-events: none; z-index: 3; }

#bar-wrap { position: relative; overflow-x: auto; overflow-y: hidden; border-radius: 6px; background: var(--band); border: 1px solid var(--hair); scrollbar-width: thin; }
#bar-track { position: relative; height: 30px; min-width: 100%; cursor: pointer; user-select: none; }
.band { position: absolute; top: 0; bottom: 0; background: var(--band); border-right: 1px solid var(--canvas); font: 10px ui-monospace, monospace; color: var(--faint); padding: 8px 0 0 5px; overflow: hidden; white-space: nowrap; }
.band:nth-child(even) { background: var(--band-alt); }
.band.cur { background: var(--band-cur); color: var(--strong-txt); font-weight: 600; }
.band.nolabel { color: transparent; }
.pin { position: absolute; top: 2px; width: 8px; height: 8px; margin-left: -4px; border-radius: 50%; background: var(--pin); z-index: 4; cursor: pointer; }
.pin:hover { transform: scale(1.4); }
#head { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; background: var(--strong-txt); pointer-events: none; z-index: 3; }

.keys { position: absolute; right: 0; bottom: 112px; z-index: 15; width: 292px; padding: 11px 13px; border: 1px solid var(--strong-border); border-radius: 8px; background: var(--card); box-shadow: 0 10px 28px -10px rgba(0, 0, 0, 0.5); color: var(--mute); font-size: 12px; }
.keys div { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 3px 0; }
kbd { font: 10.5px ui-monospace, monospace; padding: 1px 5px; border: 1px solid var(--hair); border-radius: 4px; background: var(--soft); color: var(--txt); }

.rail { flex: none; width: 384px; display: flex; flex-direction: column; border-left: 1px solid var(--hair); background: var(--rail); }
.rail-top { flex: none; padding: 14px 14px 0; border-bottom: 1px solid var(--hair); }
.rail-head { display: flex; align-items: center; gap: 7px; padding-bottom: 10px; }
.section { font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--mute); }
.dim { color: var(--faint); font-size: 11px; }
.tabs { display: flex; gap: 4px; }
.tab-btn { flex: 1; padding: 7px 10px; border: 0; border-bottom: 2px solid transparent; background: transparent; color: var(--mute); font-size: 12px; font-weight: 600; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 6px; }
.tab-btn:hover { color: var(--strong-txt); }
.tab-btn.active { color: var(--strong-txt); border-bottom-color: var(--accent); }
.badge { padding: 0 6px; border-radius: 999px; background: var(--soft); color: var(--mute); font-size: 10.5px; font-weight: 600; }
.badge:empty { display: none; }

.rail-scroll { flex: 1; min-height: 0; overflow-y: auto; padding: 12px 12px 14px; }
.tab-panel[hidden] { display: none; }

.compose { margin-bottom: 10px; padding: 11px 12px; border: 1px solid var(--strong-border); border-radius: 8px; background: var(--card); box-shadow: 0 4px 14px -8px rgba(27, 26, 22, 0.25); }
.compose-head { display: flex; align-items: center; gap: 6px; margin-bottom: 7px; flex-wrap: wrap; }
.cat-row { display: flex; gap: 5px; flex-wrap: wrap; margin-bottom: 8px; }
.cat-chip { padding: 2px 8px; border-radius: 999px; border: 1px solid var(--hair); background: var(--soft); color: var(--mute); font-size: 11px; font-weight: 500; cursor: pointer; transition: all .1s; }
.cat-chip:hover { border-color: var(--strong-border); color: var(--strong-txt); }
.cat-chip.active { background: var(--cat-active-bg); border-color: var(--cat-active-bg); color: var(--cat-active-fg); font-weight: 600; }

textarea, .search-input { width: 100%; padding: 8px 10px; border: 1px solid var(--hair); border-radius: 6px; background: var(--input-bg); font-size: 13px; line-height: 1.45; outline: none; }
textarea { resize: none; }
textarea:focus, .search-input:focus { border-color: var(--focus); background: var(--card); }
#note { min-height: 64px; }
.compose-foot { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
.btn { padding: 6px 12px; border: 1px solid var(--btn-bg); border-radius: 6px; background: var(--btn-bg); color: var(--btn-fg); font-size: 12px; font-weight: 500; cursor: pointer; }
.btn:disabled { border-color: var(--hair); background: var(--soft); color: var(--faint); cursor: default; }

.filter-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.chap-filter { flex: 1; padding: 4px 24px 4px 8px; border: 1px solid var(--hair); border-radius: 6px; background: var(--card) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='8' height='5'%3E%3Cpath d='M0 0l4 5 4-5z' fill='%239c968a'/%3E%3C/svg%3E") no-repeat right 8px center; font-size: 11.5px; color: var(--txt); appearance: none; -webkit-appearance: none; cursor: pointer; }
.cards { display: flex; flex-direction: column; gap: 7px; }
.empty { padding: 6px 2px; color: var(--faint); font-size: 12px; }
.comment { padding: 10px 11px; border: 1px solid var(--card-border); border-radius: 8px; background: var(--card); cursor: pointer; }
.comment:hover { border-color: var(--strong-border); }
.comment.now { border-color: var(--pin); }
.comment .del { opacity: 0; transition: opacity .12s; }
.comment:hover .del { opacity: 1; }
.comment-head { display: flex; align-items: center; gap: 5px; margin-bottom: 5px; flex-wrap: wrap; }
.comment p { font-size: 12.5px; line-height: 1.48; white-space: pre-wrap; }
.del { margin-left: auto; border: 0; background: none; color: var(--faint); font-size: 11px; cursor: pointer; }
.del:hover { color: var(--danger); }

.history-box { margin-top: 14px; border-top: 1px solid var(--hair); padding-top: 10px; }
.history-box summary { list-style: none; cursor: pointer; display: flex; align-items: center; justify-content: space-between; font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--mute); padding: 4px 2px; user-select: none; }
.history-box summary::-webkit-details-marker { display: none; }
.history-box summary::after { content: "▸"; font-size: 11px; color: var(--faint); }
.history-box[open] summary::after { content: "▾"; }
.history-list { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
.hist-batch { padding: 9px 10px; border: 1px solid var(--hair); border-radius: 7px; background: var(--soft); }
.hist-head { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--mute); margin-bottom: 6px; }
.hist-tag { padding: 1px 6px; border-radius: 999px; font-size: 10px; font-weight: 600; background: var(--card); border: 1px solid var(--hair); }
.hist-tag.ack { color: var(--ok); border-color: var(--ok); }
.hist-item { padding: 5px 7px; border-radius: 5px; background: var(--card); border: 1px solid var(--card-border); margin-top: 5px; cursor: pointer; font-size: 12px; }
.hist-item:hover { border-color: var(--strong-border); }
.hist-meta { display: flex; align-items: center; gap: 5px; margin-bottom: 2px; font-size: 10.5px; color: var(--mute); }
.hist-overall { margin-top: 5px; font-size: 12px; color: var(--txt); font-style: italic; }

.tx-bar { display: flex; align-items: center; gap: 6px; margin-bottom: 10px; position: sticky; top: -12px; background: var(--rail); padding: 2px 0 8px; z-index: 3; }
.tx-search-wrap { position: relative; flex: 1; }
.search-input { padding: 6px 26px 6px 9px; font-size: 12px; }
.tx-clear { position: absolute; right: 6px; top: 50%; transform: translateY(-50%); border: 0; background: none; color: var(--faint); cursor: pointer; font-size: 12px; padding: 2px 4px; }
.tx-clear:hover { color: var(--strong-txt); }
.tx-meta { font-size: 11px; color: var(--faint); white-space: nowrap; }
.tx-chap { margin-bottom: 12px; }
.tx-chap-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; padding: 5px 8px; border-radius: 6px; background: var(--soft); border: 1px solid var(--hair); font-size: 11px; font-weight: 600; color: var(--strong-txt); cursor: pointer; margin-bottom: 5px; }
.tx-chap-head:hover { border-color: var(--strong-border); }
.tx-line { display: flex; gap: 8px; padding: 6px 8px; border-radius: 6px; cursor: pointer; border: 1px solid transparent; transition: background .08s; }
.tx-line:hover { background: var(--soft); }
.tx-line.active { background: var(--tx-active); border-color: var(--strong-border); }
.tx-line.hidden { display: none; }
.tx-ts { flex: none; font: 10.5px ui-monospace, monospace; color: var(--mute); padding-top: 2px; width: 42px; }
.tx-body { flex: 1; min-width: 0; font-size: 12.5px; line-height: 1.48; color: var(--txt); }
.tx-sid { display: inline-block; margin-right: 5px; font: 600 10px ui-monospace, monospace; color: var(--faint); }
.tx-line.active .tx-sid, .tx-line.active .tx-ts { color: var(--strong-txt); }

.rail-foot { flex: none; padding: 10px 12px; border-top: 1px solid var(--hair); display: flex; flex-direction: column; gap: 7px; }
#overall { min-height: 36px; max-height: 110px; font-size: 12.5px; }
.key { margin-left: 6px; opacity: .6; font-size: 11px; }
.send { width: 100%; padding: 9px 12px; border: 1px solid var(--btn-bg); border-radius: 6px; background: var(--btn-bg); color: var(--btn-fg); font-size: 12.5px; font-weight: 500; cursor: pointer; }
.send:disabled { opacity: .55; cursor: default; }
#status { min-height: 15px; color: var(--mute); font-size: 11.5px; text-align: center; }

@media (max-aspect-ratio: 4/5) {
  body { flex-direction: column; }
  .stage { flex: none; padding: 10px 12px 6px; gap: 8px; }
  .player { width: min(100%, calc(42vh * var(--ratio))); }
  .rail { width: 100%; flex: 1; min-height: 0; border-left: 0; border-top: 1px solid var(--hair); }
}
"""

JS = r"""
const $ = (id) => document.getElementById(id);
const v = $("v"), note = $("note");
const safeDur = Math.max(0.001, DUR);
const CATEGORIES = ["Visual", "Pacing", "Narration", "Fact/Diagram"];

const elTc = $("tc"), elScene = $("scene"), elChapChip = $("chap-chip"), elShuttle = $("shuttle-chip");
const elAt = $("at"), elPlay = $("play"), elHead = $("head"), elChapHead = $("chap-head");
const elChapBar = $("chap-bar"), elBarWrap = $("bar-wrap"), elBarTrack = $("bar-track");
const elZoomInfo = $("zoom-info"), elChapFilter = $("chap-filter"), elCount = $("count");
const elNotesBadge = $("notes-badge"), elList = $("list"), elOverall = $("overall");
const elSend = $("send"), elStatus = $("status"), elAdd = $("add");
const elHistBox = $("history-box"), elHistCount = $("history-count"), elHistList = $("history-list");
const elTxSearch = $("tx-search"), elTxMeta = $("tx-meta"), elTxList = $("tx-list");

const fmt = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(2).padStart(5, "0")}`;
const fmtShort = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const short = (id) => String(id).replace(/^s0+(?=\d)/, "s");
const store = (k, val) => { try { if (val === undefined) return localStorage.getItem(k); localStorage.setItem(k, val); } catch {} };

const SAFE_SCENES = SCENES.length ? SCENES : [{ id: "s01", chapter: "c01", shot: "", start: 0, end: safeDur, layout: "graphic", visual: "", spoken: "" }];
const SAFE_CHAPTERS = CHAPTERS.length ? CHAPTERS : [{ id: "c01", title: "Explainer", start: 0, end: safeDur, mood: "", mode: "motion", scene_ids: SAFE_SCENES.map((s) => s.id) }];
const chapterById = new Map(SAFE_CHAPTERS.map((c) => [c.id, c]));

let lastSceneIdx = 0;
function sceneIndexAt(t) {
  const cur = SAFE_SCENES[lastSceneIdx];
  if (cur && t >= cur.start && t < cur.end) return lastSceneIdx;
  if (lastSceneIdx + 1 < SAFE_SCENES.length) {
    const nxt = SAFE_SCENES[lastSceneIdx + 1];
    if (t >= nxt.start && t < nxt.end) { lastSceneIdx += 1; return lastSceneIdx; }
  }
  let lo = 0, hi = SAFE_SCENES.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const s = SAFE_SCENES[mid];
    if (t < s.start) hi = mid - 1;
    else if (t >= s.end) lo = mid + 1;
    else { lastSceneIdx = mid; return mid; }
  }
  lastSceneIdx = Math.max(0, Math.min(SAFE_SCENES.length - 1, lo >= SAFE_SCENES.length ? SAFE_SCENES.length - 1 : lo));
  return lastSceneIdx;
}
const sceneAt = (t) => SAFE_SCENES[sceneIndexAt(t)];

let lastChapIdx = 0;
function chapterIndexAt(t) {
  const cur = SAFE_CHAPTERS[lastChapIdx];
  if (cur && t >= cur.start && t < cur.end) return lastChapIdx;
  for (let i = 0; i < SAFE_CHAPTERS.length; i++) {
    if (t >= SAFE_CHAPTERS[i].start && t < SAFE_CHAPTERS[i].end) { lastChapIdx = i; return i; }
  }
  lastChapIdx = SAFE_CHAPTERS.length - 1;
  return lastChapIdx;
}
const chapterAt = (t) => SAFE_CHAPTERS[chapterIndexAt(t)];

const KEY = "review:" + location.pathname;
let state; try { state = JSON.parse(store(KEY)) || { comments: [] }; } catch { state = { comments: [] }; }
state.comments = Array.isArray(state.comments) ? state.comments : [];
state.overall = state.overall || "";
const save = () => store(KEY, JSON.stringify(state));

// Theme & shortcuts popover
const setTheme = (t) => { document.documentElement.dataset.theme = t; $("theme").textContent = t === "dark" ? "☀" : "☾"; store("review:theme:v2", t); };
setTheme(store("review:theme:v2") || "light");
$("theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
$("keysbtn").onclick = (e) => { e.stopPropagation(); $("keys").hidden = !$("keys").hidden; };
addEventListener("click", (e) => { if (!$("keys").contains(e.target)) $("keys").hidden = true; });
addEventListener("keydown", (e) => { if (e.key === "Escape") $("keys").hidden = true; });

// Tabs (Notes | Transcript)
let activeTab = "notes";
function switchTab(tab) {
  activeTab = tab;
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $("panel-notes").hidden = tab !== "notes";
  $("panel-transcript").hidden = tab !== "transcript";
}
document.querySelectorAll(".tab-btn").forEach((b) => { b.onclick = () => switchTab(b.dataset.tab); });

// Category chips
let selectedCat = "";
const catChips = [];
const catRow = $("cat-row");
CATEGORIES.forEach((cat) => {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "cat-chip";
  btn.textContent = cat;
  btn.onclick = () => {
    selectedCat = (selectedCat === cat) ? "" : cat;
    catChips.forEach((c) => c.classList.toggle("active", c.textContent === selectedCat));
  };
  catRow.appendChild(btn);
  catChips.push(btn);
});

// 2-Tier Timeline: Top Chapter Bar (cached refs)
const chapBandById = new Map();
SAFE_CHAPTERS.forEach((ch) => {
  const el = document.createElement("div");
  el.className = "chap-band";
  el.dataset.cid = ch.id;
  el.textContent = `${ch.id} ${ch.title}`;
  el.style.left = (ch.start / safeDur) * 100 + "%";
  el.style.width = (Math.max(0.001, ch.end - ch.start) / safeDur) * 100 + "%";
  const scCount = (ch.scene_ids || []).length;
  el.title = `${ch.id} · ${ch.title} · ${fmtShort(ch.start)}–${fmtShort(ch.end)} (${Math.round(ch.end - ch.start)}s) · ${scCount} scenes${ch.mood ? " · " + ch.mood : ""}${ch.mode ? " · " + ch.mode : ""}`;
  el.onclick = () => {
    stopShuttle();
    seek(ch.start + 0.001);
    focusedChapId = ch.id;
    if (SAFE_CHAPTERS.length >= 2) {
      setZoom("chapter", ch.id);
    }
  };
  elChapBar.appendChild(el);
  chapBandById.set(ch.id, el);
});

// Zoomable Scene Ruler (cached bandById rebuilt ONLY on zoom or focused-chapter change)
let zoomMode = SAFE_SCENES.length > 18 && SAFE_CHAPTERS.length >= 2 ? "chapter" : "fit";
let focusedChapId = SAFE_CHAPTERS[0].id;
const bandById = new Map();
let activeSceneId = null;
let activeChapId = null;
let rulerPinNodes = [];
let chapPinNodes = [];

function viewSpan() {
  if (zoomMode === "chapter") {
    const ch = chapterById.get(focusedChapId) || SAFE_CHAPTERS[0];
    return { start: ch.start, end: Math.max(ch.start + 0.001, ch.end), chapter: ch };
  }
  return { start: 0, end: safeDur, chapter: null };
}

function fitLabels() {
  chapBandById.forEach((b) => b.classList.toggle("nolabel", b.offsetWidth < 46));
  bandById.forEach((b) => b.classList.toggle("nolabel", b.offsetWidth < 26));
}

function buildSceneRuler() {
  const span = viewSpan();
  const spanLen = Math.max(0.001, span.end - span.start);
  elBarTrack.style.width = zoomMode === "2x" ? "200%" : zoomMode === "4x" ? "400%" : "100%";
  bandById.forEach((el) => el.remove());
  bandById.clear();

  const visibleScenes = zoomMode === "chapter"
    ? SAFE_SCENES.filter((s) => s.chapter === span.chapter.id)
    : SAFE_SCENES;

  visibleScenes.forEach((s) => {
    const b = document.createElement("div");
    b.className = "band";
    if (s.id === activeSceneId) b.classList.add("cur");
    b.dataset.id = s.id;
    b.textContent = short(s.id);
    const leftPct = ((s.start - span.start) / spanLen) * 100;
    const widthPct = ((s.end - s.start) / spanLen) * 100;
    b.style.left = leftPct + "%";
    b.style.width = widthPct + "%";
    const shotStr = s.shot ? ` · ${s.shot}` : "";
    b.title = `${short(s.id)} · ${s.chapter}${shotStr} · ${s.layout} · ${s.visual}\n“${s.spoken}”`;
    elBarTrack.appendChild(b);
    bandById.set(s.id, b);
  });

  document.querySelectorAll(".zoom-btn").forEach((btn) => btn.classList.toggle("active", btn.dataset.zoom === zoomMode));
  if (zoomMode === "chapter" && span.chapter) {
    elZoomInfo.textContent = `${span.chapter.id} · ${span.chapter.title} (${visibleScenes.length} scenes)`;
  } else if (zoomMode === "fit") {
    elZoomInfo.textContent = `All ${SAFE_SCENES.length} scenes`;
  } else {
    elZoomInfo.textContent = `${zoomMode} scrollable (${SAFE_SCENES.length} scenes)`;
  }
  renderPins();
  fitLabels();
  updatePlayheads(v.currentTime);
}

function setZoom(mode, chapId) {
  zoomMode = mode;
  if (chapId) focusedChapId = chapId;
  else if (mode === "chapter") focusedChapId = chapterAt(v.currentTime).id;
  buildSceneRuler();
  if (mode === "2x" || mode === "4x") centerPlayheadInRuler(v.currentTime);
}
document.querySelectorAll(".zoom-btn").forEach((btn) => {
  btn.onclick = () => setZoom(btn.dataset.zoom);
});
window.addEventListener("resize", fitLabels);

function centerPlayheadInRuler(t) {
  if (zoomMode !== "2x" && zoomMode !== "4x") return;
  const frac = t / safeDur;
  const target = frac * elBarTrack.scrollWidth - elBarWrap.clientWidth * 0.5;
  elBarWrap.scrollLeft = Math.max(0, target);
}

function updatePlayheads(t) {
  elChapHead.style.left = (t / safeDur) * 100 + "%";
  const span = viewSpan();
  const frac = (t - span.start) / Math.max(0.001, span.end - span.start);
  if (frac < 0 || frac > 1) {
    elHead.style.opacity = "0";
  } else {
    elHead.style.opacity = "1";
    elHead.style.left = frac * 100 + "%";
    if ((zoomMode === "2x" || zoomMode === "4x") && !v.paused) {
      const px = frac * elBarTrack.scrollWidth;
      if (px < elBarWrap.scrollLeft + 24 || px > elBarWrap.scrollLeft + elBarWrap.clientWidth - 24) {
        elBarWrap.scrollLeft = Math.max(0, px - elBarWrap.clientWidth * 0.35);
      }
    }
  }
}

// Playback, seek, speed, and J/K/L shuttle
const seek = (t) => { v.currentTime = Math.max(0, Math.min(safeDur - 0.001, t)); };

let shuttleRate = 0; // -2, -1, 0, 1, 2
let revRaf = 0;
let revLastTs = 0;

function updateShuttleChip() {
  if (shuttleRate < 0) {
    elShuttle.hidden = false;
    elShuttle.textContent = `◀ ${shuttleRate}×`;
  } else if (shuttleRate > 1) {
    elShuttle.hidden = false;
    elShuttle.textContent = `${shuttleRate}× ▶`;
  } else {
    elShuttle.hidden = true;
  }
}

function stopShuttle() {
  if (revRaf) { cancelAnimationFrame(revRaf); revRaf = 0; }
  shuttleRate = 0;
  updateShuttleChip();
}

function stepReverse(now) {
  if (shuttleRate >= 0) { revRaf = 0; return; }
  const dt = Math.min(0.1, (now - revLastTs) / 1000);
  revLastTs = now;
  const next = v.currentTime + shuttleRate * dt;
  if (next <= 0) {
    seek(0);
    stopShuttle();
    tick();
    return;
  }
  seek(next);
  tick();
  revRaf = requestAnimationFrame(stepReverse);
}

function shuttleBackward() {
  v.pause();
  shuttleRate = shuttleRate === -1 ? -2 : -1;
  updateShuttleChip();
  if (!revRaf) {
    revLastTs = performance.now();
    revRaf = requestAnimationFrame(stepReverse);
  }
}

function shuttlePause() {
  stopShuttle();
  v.pause();
}

function shuttleForward() {
  if (revRaf) { cancelAnimationFrame(revRaf); revRaf = 0; }
  if (v.paused || shuttleRate <= 0) {
    shuttleRate = 1;
    setSpeed(1);
    v.play().catch(() => {});
  } else {
    shuttleRate = 2;
    setSpeed(2);
    if (v.paused) v.play().catch(() => {});
  }
  updateShuttleChip();
}

const toggle = () => {
  if (shuttleRate < 0) { stopShuttle(); return; }
  if (v.paused) {
    shuttleRate = 0;
    updateShuttleChip();
    v.play().catch(() => { $("media-status").textContent = "Playback could not start. Reload the page or open the video directly."; });
  } else {
    stopShuttle();
    v.pause();
  }
};

const SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
const setSpeed = (r) => { v.playbackRate = r; $("speed").value = String(r); store("review:speed", String(r)); };
setSpeed(Number(store("review:speed")) || 1);
$("speed").onchange = (e) => { stopShuttle(); setSpeed(Number(e.target.value)); e.target.blur(); };

// Jump helpers: prev/next scene and prev/next chapter
function jumpScene(delta) {
  stopShuttle();
  const idx = sceneIndexAt(v.currentTime);
  if (delta < 0) {
    const cur = SAFE_SCENES[idx];
    if (v.currentTime - cur.start > 0.35) seek(cur.start);
    else seek(SAFE_SCENES[Math.max(0, idx - 1)].start);
  } else {
    seek(SAFE_SCENES[Math.min(SAFE_SCENES.length - 1, idx + 1)].start);
  }
}

function jumpChapter(delta) {
  stopShuttle();
  const idx = chapterIndexAt(v.currentTime);
  let target;
  if (delta < 0) {
    const cur = SAFE_CHAPTERS[idx];
    target = (v.currentTime - cur.start > 0.6) ? cur : SAFE_CHAPTERS[Math.max(0, idx - 1)];
  } else {
    target = SAFE_CHAPTERS[Math.min(SAFE_CHAPTERS.length - 1, idx + 1)];
  }
  seek(target.start + 0.001);
  if (zoomMode === "chapter") setZoom("chapter", target.id);
}

// Canvas video painter
const canvas = $("picture"), context = canvas.getContext("2d", { alpha: false });
function paint() {
  if (v.readyState < 2 || !v.videoWidth) return;
  if (canvas.width !== v.videoWidth || canvas.height !== v.videoHeight) {
    canvas.width = v.videoWidth; canvas.height = v.videoHeight;
    $("player").style.setProperty("--ratio", v.videoWidth / v.videoHeight);
  }
  try { context.drawImage(v, 0, 0, canvas.width, canvas.height); $("poster").hidden = true; }
  catch { return; }
}
function nextFrame() { paint(); if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(nextFrame); else requestAnimationFrame(nextFrame); }
nextFrame();
["loadeddata", "seeked", "pause"].forEach((e) => v.addEventListener(e, paint));
v.addEventListener("error", () => { $("media-status").textContent = "The video could not load. Your notes are safe. Reload or open the video directly."; });
canvas.onclick = toggle;
v.onclick = toggle;
elPlay.onclick = toggle;
v.addEventListener("ratechange", () => { if (Number($("speed").value) !== v.playbackRate) $("speed").value = String(v.playbackRate); });

// Scrubbing on zoomable scene ruler
let drag = false;
const scrub = (e) => {
  const r = elBarTrack.getBoundingClientRect();
  const frac = Math.max(0, Math.min(1, (e.clientX - r.left) / Math.max(1, r.width)));
  const span = viewSpan();
  seek(span.start + frac * (span.end - span.start));
};
elBarTrack.addEventListener("mousedown", (e) => { drag = true; stopShuttle(); v.pause(); scrub(e); });
addEventListener("mousemove", (e) => drag && scrub(e));
addEventListener("mouseup", () => { drag = false; });

// Transcript tab (chapter-grouped, searchable, live highlighted, click to seek)
const txNodes = [];
const txChapNodes = [];
let activeTxIdx = -1;

function buildTranscriptUI() {
  elTxList.innerHTML = "";
  txNodes.length = 0;
  txChapNodes.length = 0;

  if (!TRANSCRIPT.length) {
    elTxList.innerHTML = '<div class="empty">No spoken transcript for this video.</div>';
    elTxMeta.textContent = "0 lines";
    return;
  }

  const byChap = new Map(SAFE_CHAPTERS.map((ch) => [ch.id, []]));
  TRANSCRIPT.forEach((item) => {
    const cid = item.chapter || SAFE_CHAPTERS[0].id;
    if (!byChap.has(cid)) byChap.set(cid, []);
    byChap.get(cid).push(item);
  });

  byChap.forEach((items, cid) => {
    if (!items.length) return;
    const ch = chapterById.get(cid) || { id: cid, title: cid, start: items[0].start };
    const box = document.createElement("div");
    box.className = "tx-chap";
    const head = document.createElement("div");
    head.className = "tx-chap-head";
    head.innerHTML = `<span>${ch.id} · ${escapeHtml(ch.title)}</span><span class="dim">${fmtShort(ch.start)}</span>`;
    head.onclick = () => { stopShuttle(); seek(ch.start + 0.001); if (zoomMode === "chapter") setZoom("chapter", ch.id); };
    box.appendChild(head);

    const rows = [];
    items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "tx-line";
      row.innerHTML = `<span class="tx-ts">${fmtShort(item.start)}</span><div class="tx-body"><span class="tx-sid">${short(item.scene)}</span>${escapeHtml(item.text)}</div>`;
      row.onclick = () => { stopShuttle(); seek(item.start); };
      box.appendChild(row);
      const rec = { el: row, start: item.start, end: item.end, scene: item.scene, textLower: (item.text + " " + item.scene + " " + cid).toLowerCase() };
      txNodes.push(rec);
      rows.push(rec);
    });
    elTxList.appendChild(box);
    txChapNodes.push({ el: box, rows });
  });
  elTxMeta.textContent = `${txNodes.length} lines`;
}

function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function filterTranscript() {
  const q = elTxSearch.value.trim().toLowerCase();
  let shown = 0;
  txChapNodes.forEach((grp) => {
    let grpShown = 0;
    grp.rows.forEach((r) => {
      const hit = !q || r.textLower.includes(q);
      r.el.classList.toggle("hidden", !hit);
      if (hit) { grpShown += 1; shown += 1; }
    });
    grp.el.hidden = grpShown === 0;
  });
  elTxMeta.textContent = q ? `${shown}/${txNodes.length}` : `${txNodes.length} lines`;
}
elTxSearch.oninput = filterTranscript;
$("tx-clear").onclick = () => { elTxSearch.value = ""; filterTranscript(); elTxSearch.focus(); };

function updateActiveTranscript(t) {
  if (!txNodes.length) return;
  let idx = -1;
  if (activeTxIdx >= 0 && activeTxIdx < txNodes.length) {
    const cur = txNodes[activeTxIdx];
    if (t >= cur.start - 0.05 && t <= cur.end + 0.15) idx = activeTxIdx;
  }
  if (idx < 0) {
    for (let i = 0; i < txNodes.length; i++) {
      if (t >= txNodes[i].start - 0.05 && t <= txNodes[i].end + 0.15) { idx = i; break; }
    }
    if (idx < 0) {
      const sid = activeSceneId;
      for (let i = 0; i < txNodes.length; i++) {
        if (txNodes[i].scene === sid) { idx = i; break; }
      }
    }
  }
  if (idx !== activeTxIdx) {
    if (activeTxIdx >= 0 && txNodes[activeTxIdx]) txNodes[activeTxIdx].el.classList.remove("active");
    if (idx >= 0 && txNodes[idx]) {
      txNodes[idx].el.classList.add("active");
      if (activeTab === "transcript" && !v.paused && !elTxSearch.value.trim()) {
        txNodes[idx].el.scrollIntoView({ block: "nearest" });
      }
    }
    activeTxIdx = idx;
  }
}

// Fast tick(): zero querySelectorAll, toggles .cur ONLY on scene/chapter change
let lastPaused = null;
function tick() {
  const t = v.currentTime;
  const s = sceneAt(t);
  const ch = chapterAt(t);
  elTc.innerHTML = `${fmt(t)} <span>/ ${fmt(safeDur)}</span>`;
  elAt.textContent = `${fmt(t)} · ${short(s.id)} · ${ch.id}`;
  updatePlayheads(t);

  if (s.id !== activeSceneId) {
    const prev = bandById.get(activeSceneId);
    if (prev) prev.classList.remove("cur");
    const next = bandById.get(s.id);
    if (next) next.classList.add("cur");
    elScene.textContent = `${short(s.id)} · ${s.layout}`;
    activeSceneId = s.id;
  }

  if (ch.id !== activeChapId) {
    const prevCh = chapBandById.get(activeChapId);
    if (prevCh) prevCh.classList.remove("cur");
    const nextCh = chapBandById.get(ch.id);
    if (nextCh) nextCh.classList.add("cur");
    elChapChip.textContent = `${ch.id} · ${ch.title}`;
    activeChapId = ch.id;
    if (zoomMode === "chapter" && focusedChapId !== ch.id) {
      focusedChapId = ch.id;
      buildSceneRuler();
    }
  }

  const pausedNow = v.paused && shuttleRate >= 0;
  if (pausedNow !== lastPaused) {
    elPlay.textContent = pausedNow ? "▶" : "❚❚";
    lastPaused = pausedNow;
  }
  updateActiveTranscript(t);
}
["timeupdate", "seeked", "play", "pause"].forEach((e) => v.addEventListener(e, tick));
(function loop() { if (!v.paused) tick(); requestAnimationFrame(loop); })();

// Pins & Notes rendering (cached commentCards, chapter filter)
let commentCards = [];
let chapterFilter = "all";

function rebuildChapterFilterOptions() {
  const counts = new Map();
  state.comments.forEach((c) => {
    const cid = c.chapter || sceneAt(c.t).chapter || SAFE_CHAPTERS[0].id;
    counts.set(cid, (counts.get(cid) || 0) + 1);
  });
  const prev = chapterFilter;
  elChapFilter.innerHTML = "";
  const allOpt = document.createElement("option");
  allOpt.value = "all";
  allOpt.textContent = `All chapters (${state.comments.length})`;
  elChapFilter.appendChild(allOpt);
  SAFE_CHAPTERS.forEach((ch) => {
    const opt = document.createElement("option");
    opt.value = ch.id;
    const n = counts.get(ch.id) || 0;
    opt.textContent = `${ch.id} · ${ch.title}${n ? " (" + n + ")" : ""}`;
    elChapFilter.appendChild(opt);
  });
  elChapFilter.value = chapterById.has(prev) ? prev : "all";
  chapterFilter = elChapFilter.value;
}
elChapFilter.onchange = () => { chapterFilter = elChapFilter.value; render(); };

function renderPins() {
  rulerPinNodes.forEach((p) => p.remove());
  rulerPinNodes = [];
  chapPinNodes.forEach((p) => p.remove());
  chapPinNodes = [];
  const span = viewSpan();
  const spanLen = Math.max(0.001, span.end - span.start);

  state.comments.forEach((c) => {
    const cp = document.createElement("div");
    cp.className = "chap-pin";
    cp.style.left = (c.t / safeDur) * 100 + "%";
    elChapBar.appendChild(cp);
    chapPinNodes.push(cp);

    if (c.t >= span.start && c.t <= span.end) {
      const pin = document.createElement("div");
      pin.className = "pin";
      pin.style.left = ((c.t - span.start) / spanLen) * 100 + "%";
      pin.title = `${c.category ? "[" + c.category + "] " : ""}${c.note}`;
      pin.onclick = (e) => { e.stopPropagation(); stopShuttle(); seek(c.t); };
      elBarTrack.appendChild(pin);
      rulerPinNodes.push(pin);
    }
  });
}

function render() {
  state.comments.sort((a, b) => a.t - b.t);
  const n = state.comments.length;
  elCount.textContent = n ? `${n} draft` : "";
  elNotesBadge.textContent = n || "";
  rebuildChapterFilterOptions();
  renderPins();

  elList.innerHTML = "";
  commentCards = [];
  const filtered = state.comments.map((c, idx) => ({ c, idx })).filter(({ c }) => {
    if (chapterFilter === "all") return true;
    return (c.chapter || sceneAt(c.t).chapter) === chapterFilter;
  });

  if (!filtered.length && n > 0) {
    elList.innerHTML = `<div class="empty">No notes in ${escapeHtml(chapterFilter)}. Switch filter to "All chapters".</div>`;
  }

  filtered.forEach(({ c, idx }) => {
    const cid = c.chapter || sceneAt(c.t).chapter || SAFE_CHAPTERS[0].id;
    const el = document.createElement("div");
    el.className = "comment";
    const catHtml = c.category ? `<span class="chip cat">${escapeHtml(c.category)}</span>` : "";
    el.innerHTML = `<div class="comment-head"><span class="chip">${fmt(c.t)} · ${short(c.scene)} · ${escapeHtml(cid)}</span>${catHtml}<button class="del" type="button">Delete</button></div><p></p>`;
    el.querySelector("p").textContent = c.note;
    el.onclick = () => { stopShuttle(); seek(c.t); };
    el.querySelector(".del").onclick = (e) => { e.stopPropagation(); state.comments.splice(idx, 1); save(); render(); };
    elList.appendChild(el);
    commentCards.push({ el, t: c.t });
  });
  updateSend();
}

v.addEventListener("timeupdate", () => {
  const t = v.currentTime;
  for (let i = 0; i < commentCards.length; i++) {
    const item = commentCards[i];
    item.el.classList.toggle("now", Math.abs(item.t - t) < 1.5);
  }
});

const hasNotes = () => state.comments.length > 0 || state.overall.trim() !== "";
const updateSend = () => {
  const total = state.comments.length + (note.value.trim() ? 1 : 0);
  if (total > 0) elSend.textContent = `Send notes (${total})`;
  else if (state.overall.trim()) elSend.textContent = "Send overall note";
  else elSend.textContent = "Looks good";
};
elOverall.value = state.overall;
elOverall.oninput = () => { state.overall = elOverall.value; save(); updateSend(); };

function add() {
  const text = note.value.trim();
  if (!text) return;
  const t = +(+(note.dataset.t ?? v.currentTime)).toFixed(3);
  const s = sceneAt(t);
  const ch = chapterAt(t);
  delete note.dataset.t;
  state.comments.push({
    t,
    scene: s.id,
    chapter: s.chapter || ch.id,
    category: selectedCat,
    scene_start: s.start,
    scene_end: s.end,
    note: text,
  });
  note.value = "";
  elAdd.disabled = true;
  save();
  render();
  note.blur();
}

note.onfocus = () => { if (!note.value.trim()) note.dataset.t = v.currentTime; };
note.oninput = () => { elAdd.disabled = !note.value.trim(); updateSend(); };
note.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); add(); }
  if (e.key === "Escape") { note.value = ""; delete note.dataset.t; elAdd.disabled = true; note.blur(); }
};
elOverall.onkeydown = (e) => { if (e.key === "Escape") elOverall.blur(); };
elAdd.onclick = add;

// Keyboard shortcuts
addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "f" && activeTab === "transcript") {
    e.preventDefault();
    elTxSearch.focus();
    elTxSearch.select();
    return;
  }
  const tag = e.target.tagName;
  if (tag === "TEXTAREA" || tag === "INPUT" || tag === "SELECT") return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;

  const step = e.shiftKey ? 1 : 1 / FPS;
  if (e.code === "Space") { e.preventDefault(); toggle(); }
  else if (e.code === "Comma" || e.code === "ArrowLeft") { e.preventDefault(); stopShuttle(); v.pause(); seek(v.currentTime - step); }
  else if (e.code === "Period" || e.code === "ArrowRight") { e.preventDefault(); stopShuttle(); v.pause(); seek(v.currentTime + step); }
  else if (e.code === "BracketLeft") { e.preventDefault(); if (e.shiftKey) jumpChapter(-1); else jumpScene(-1); }
  else if (e.code === "BracketRight") { e.preventDefault(); if (e.shiftKey) jumpChapter(1); else jumpScene(1); }
  else if (e.code === "KeyJ") { e.preventDefault(); shuttleBackward(); }
  else if (e.code === "KeyK") { e.preventDefault(); shuttlePause(); }
  else if (e.code === "KeyL") { e.preventDefault(); shuttleForward(); }
  else if (e.code === "KeyN" || e.code === "KeyC") { e.preventDefault(); switchTab("notes"); note.focus(); }
  else if (e.key === "/" && activeTab === "transcript") { e.preventDefault(); elTxSearch.focus(); }
});

// Sent History (GET /api/history)
async function loadHistory() {
  try {
    const data = await (await fetch("/api/history")).json();
    const batches = Array.isArray(data.batches) ? data.batches : [];
    elHistCount.textContent = String(batches.length);
    elHistList.innerHTML = "";
    if (!batches.length) {
      elHistList.innerHTML = '<div class="empty">No feedback batches sent yet.</div>';
      return;
    }
    batches.forEach((b) => {
      const box = document.createElement("div");
      box.className = "hist-batch";
      const statusLabel = b.approved ? "Approved" : (b.acknowledged ? "Applied" : "Queued");
      const tagClass = (b.acknowledged || b.approved) ? "hist-tag ack" : "hist-tag";
      const stamp = b.created_at || b.batch_id.slice(0, 12);
      const countTxt = b.comment_count ? `${b.comment_count} note${b.comment_count === 1 ? "" : "s"}` : "No frame notes";
      box.innerHTML = `<div class="hist-head"><span>${escapeHtml(stamp)}</span><span>· ${escapeHtml(countTxt)}</span><span class="${tagClass} push">${escapeHtml(statusLabel)}</span></div>`;
      (b.comments || []).forEach((c) => {
        const item = document.createElement("div");
        item.className = "hist-item";
        const cat = c.category ? `<span class="chip cat">${escapeHtml(c.category)}</span>` : "";
        const ch = c.chapter ? ` · ${escapeHtml(c.chapter)}` : "";
        item.innerHTML = `<div class="hist-meta"><span>${fmt(c.t)} · ${short(c.scene)}${ch}</span>${cat}</div><div>${escapeHtml(c.note)}</div>`;
        item.onclick = () => { stopShuttle(); seek(c.t); };
        box.appendChild(item);
      });
      if (b.overall) {
        const ov = document.createElement("div");
        ov.className = "hist-overall";
        ov.textContent = "Overall: " + b.overall;
        box.appendChild(ov);
      }
      elHistList.appendChild(box);
    });
  } catch {}
}

elSend.onclick = async () => {
  if (note.value.trim()) add();
  elSend.disabled = true;
  elStatus.textContent = "Capturing frames & sending…";
  try {
    const r = await fetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        video: v.getAttribute("src").split("?")[0],
        comments: state.comments,
        overall: state.overall.trim(),
      }),
    });
    if (!r.ok) throw new Error(r.status);
    const approved = !hasNotes();
    state = { comments: [], overall: "" };
    elOverall.value = "";
    save();
    render();
    const delivery = await r.json();
    elStatus.textContent = delivery.agent === "listening"
      ? (approved ? "Approval sent to the listening agent." : "Sent to the listening agent. Edits will appear here.")
      : "Saved. Agent is not listening yet; your notes are queued.";
    elSend.disabled = false;
    loadHistory();
  } catch {
    elStatus.textContent = "Couldn't reach your agent. Ask it to reopen the review page; your notes are saved here.";
    render();
    elSend.disabled = false;
  }
};

async function listenerStatus() {
  try {
    const data = await (await fetch("/api/status")).json();
    $("agent-status").textContent = data.state === "listening"
      ? "Agent listening"
      : data.state === "received"
        ? "Feedback received by agent"
        : "Agent not listening · Notes are saved";
  } catch {
    $("agent-status").textContent = "Review connection lost · Unsent notes stay in this browser";
  }
}
listenerStatus();
setInterval(listenerStatus, 2000);

let version = null;
setInterval(async () => {
  try {
    const { version: now } = await (await fetch("/api/version")).json();
    if (version === null) version = now;
    else if (now !== version && !hasNotes() && !note.value.trim()) location.reload();
  } catch {}
}, 3000);

buildSceneRuler();
buildTranscriptUI();
render();
tick();
loadHistory();
"""


def _safe_json_for_script(obj):
    """Serialize JSON safely for inline <script> tags (escapes </script> and line separators)."""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _join_word_tokens(tokens):
    out = []
    for tok in tokens:
        t = (tok or "").strip()
        if not t:
            continue
        if out and CJK_CHAR_RE.search(out[-1][-1:]) and CJK_CHAR_RE.search(t[:1]):
            out.append(t)
        elif out and t in ",.!?;:，。！？；：、":
            out.append(t)
        elif out:
            out.append(" " + t)
        else:
            out.append(t)
    return "".join(out).strip()


def words_between(words, a, b):
    toks = [w["text"] for w in words if w["end"] > a + 0.04 and w["start"] < b - 0.04]
    return _join_word_tokens(toks)


def build_transcript(scenes, words=None):
    """Build sentence-level transcript items [{chapter, scene, start, end, text}] for synced Transcript tab."""
    items = []
    words = words or []
    for sc in scenes:
        sid = sc["id"]
        cid = sc.get("chapter") or "c01"
        s0, s1 = float(sc["start"]), float(sc["end"])
        sc_words = [w for w in words if w.get("end", 0) > s0 + 0.03 and w.get("start", 0) < s1 - 0.03 and (w.get("text") or "").strip()]
        if sc_words:
            buf = []
            for idx, w in enumerate(sc_words):
                buf.append(w)
                nxt = sc_words[idx + 1] if idx + 1 < len(sc_words) else None
                gap = (float(nxt["start"]) - float(w["end"])) if nxt else 9.0
                txt = w["text"].strip()
                is_end = bool(SENTENCE_END_RE.search(txt))
                if nxt is None or is_end or gap >= 0.55 or len(buf) >= 24:
                    joined = _join_word_tokens([x["text"] for x in buf])
                    if joined:
                        items.append({
                            "chapter": cid,
                            "scene": sid,
                            "start": round(float(buf[0]["start"]), 2),
                            "end": round(float(buf[-1]["end"]), 2),
                            "text": joined,
                        })
                    buf = []
        else:
            spoken = (sc.get("spoken") or "").strip()
            if spoken:
                sents = [p.strip() for p in re.split(r"(?<=[.!?。！？])\s+", spoken) if p.strip()]
                if not sents:
                    sents = [spoken]
                span = max(0.1, s1 - s0)
                total_chars = max(1, sum(len(x) for x in sents))
                cur = s0
                for seg in sents:
                    seg_dur = span * (len(seg) / total_chars)
                    items.append({
                        "chapter": cid,
                        "scene": sid,
                        "start": round(cur, 2),
                        "end": round(min(s1, cur + seg_dur), 2),
                        "text": seg,
                    })
                    cur += seg_dur
    return items


def _default_chapters(scenes, dur):
    if not scenes:
        return [{"id": "c01", "title": "Explainer", "start": 0.0, "end": dur, "mood": "", "mode": "motion", "scene_ids": []}]
    ordered = []
    by_id = {}
    for sc in scenes:
        cid = sc.get("chapter") or "c01"
        if cid not in by_id:
            by_id[cid] = {
                "id": cid,
                "title": "Explainer" if cid == "c01" else cid,
                "start": float(sc["start"]),
                "end": float(sc["end"]),
                "mood": "",
                "mode": "motion",
                "scene_ids": [],
            }
            ordered.append(by_id[cid])
        by_id[cid]["end"] = max(by_id[cid]["end"], float(sc["end"]))
        by_id[cid]["scene_ids"].append(sc["id"])
    return ordered


def short(scene_id):
    """Display "s01" as "s1"."""
    return re.sub(r"^s0+(?=\d)", "s", str(scene_id))


def fmt(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def probe(video):
    """Duration in seconds and frame rate of a video, via ffprobe."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=r_frame_rate:format=duration", "-of", "json", video],
        capture_output=True, text=True, check=True,
    ).stdout
    info = json.loads(out)
    num, den = info["streams"][0]["r_frame_rate"].split("/")
    return float(info["format"]["duration"]), round(int(num) / int(den))


def write_page(root, page, video, scenes, chapters=None, words=None):
    """Write the review page for video. scenes: [{id, chapter, shot, start, end, layout, visual, spoken}]."""
    dur, fps = probe(video)
    src = "/" + os.path.relpath(video, root) + f"?v={int(os.path.getmtime(video))}"
    os.makedirs(os.path.dirname(page), exist_ok=True)
    poster = os.path.join(os.path.dirname(page), "poster.jpg")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-frames:v", "1", "-q:v", "3", poster], check=True)
    poster_src = "/" + os.path.relpath(poster, root) + f"?v={os.stat(video).st_mtime_ns}"
    chaps = chapters if chapters else _default_chapters(scenes, dur)
    transcript = build_transcript(scenes, words)
    content = PAGE.format(
        css=CSS,
        js=JS,
        src=html.escape(src),
        poster=html.escape(poster_src),
        scenes=_safe_json_for_script(scenes),
        chapters=_safe_json_for_script(chaps),
        transcript=_safe_json_for_script(transcript),
        dur=dur,
        fps=fps,
    )
    atomic_text(page, content)


def save_frames(data, video, out_dir, max_workers=4):
    """Save the frame under each comment in parallel so large comment batches stay snappy. Returns {index: path}."""
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        os.remove(os.path.join(out_dir, f))
    comments = data.get("comments", [])
    if not comments:
        return {}

    def grab(item):
        idx, c = item
        path = os.path.join(out_dir, f"{idx + 1:02d}-{c['t']:.2f}.jpg")
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", f"{c['t']:.3f}", "-i", video,
             "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", path],
            capture_output=True,
        )
        return (idx, path) if (r.returncode == 0 and os.path.exists(path)) else (idx, None)

    frames = {}
    with ThreadPoolExecutor(max_workers=min(max_workers, len(comments))) as pool:
        for idx, path in pool.map(grab, enumerate(comments)):
            if path:
                frames[idx] = path
    return frames


def notes_markdown(data, scenes, video, frames=None, words=None, chapters=None):
    by_id = {s["id"]: s for s in scenes}
    ch_by_id = {ch["id"]: ch for ch in (chapters or [])}
    frames = frames or {}
    lines = [f"# Review notes: {os.path.basename(video)}", ""]
    for i, c in enumerate(data.get("comments", [])):
        s = by_id.get(c["scene"], {})
        cid = c.get("chapter") or s.get("chapter") or ""
        ch_title = ch_by_id.get(cid, {}).get("title", "")
        chap_tag = f" [{cid}{f' · {ch_title}' if ch_title else ''}]" if cid else ""
        cat = (c.get("category") or "").strip()
        cat_tag = f" [{cat}]" if cat else ""
        spoken = words_between(words, c["t"] - 5, c["t"] + 2) if words else s.get("spoken", "")
        if not spoken:
            spoken = s.get("spoken", "")
        lines += [
            f"## {fmt(c['t'])} · {short(c['scene'])}{chap_tag}{cat_tag} ({s.get('layout', '')}, {s.get('visual', '')})",
            f"Says: “{spoken}”",
        ]
        if i in frames:
            lines.append(f"Frame: {frames[i]}")
        lines += ["", c["note"], ""]
    if data.get("overall"):
        lines += ["## Overall", data["overall"], ""]
    if len(lines) == 2:
        lines.append("Looks good. No notes.")
    return "\n".join(lines).strip() + "\n"


def atomic_text(path, content):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = str(path) + f".{uuid.uuid4().hex}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def pending_batches(work):
    acked = set(read_json(os.path.join(work, "acknowledged.json"), []))
    folder = os.path.join(work, "feedback-batches")
    if not os.path.isdir(folder):
        return []
    return [os.path.join(folder, name) for name in sorted(os.listdir(folder))
            if name.endswith(".json") and name[:-5] not in acked]


def list_history(work):
    acked = set(read_json(os.path.join(work, "acknowledged.json"), []))
    folder = os.path.join(work, "feedback-batches")
    if not os.path.isdir(folder):
        return []
    batches = []
    for name in sorted(os.listdir(folder), reverse=True):
        if not name.endswith(".json"):
            continue
        batch = read_json(os.path.join(folder, name))
        if not isinstance(batch, dict):
            continue
        bid = batch.get("batch_id") or name[:-5]
        comments = batch.get("comments") if isinstance(batch.get("comments"), list) else []
        batches.append({
            "batch_id": bid,
            "created_at": batch.get("created_at") or "",
            "acknowledged": bid in acked,
            "approved": bool(batch.get("approved")),
            "video": batch.get("video") or "",
            "overall": batch.get("overall") or "",
            "comments": comments,
            "comment_count": len(comments),
            "feedback_path": batch.get("feedback_path") or "",
        })
    return batches


def agent_status(work):
    lease = read_json(os.path.join(work, "listener.json"), {})
    received = read_json(os.path.join(work, "received.json"), {})
    pending = pending_batches(work)
    listening = time.time() - lease.get("at", 0) < 10
    state = "listening" if listening else "received" if pending and time.time() - received.get("at", 0) < 1800 else "idle"
    return {"state": state, "pending": len(pending)}


def poll_feedback(work, timeout=3600):
    """Block in the active agent's shell; a saved file alone cannot wake an ended turn."""
    work = os.path.abspath(work)
    os.makedirs(work, exist_ok=True)
    lease_path = os.path.join(work, "listener.json")
    lease = read_json(lease_path, {})
    if time.time() - lease.get("at", 0) < 10:
        raise RuntimeError("Another agent is already listening for this review.")
    token = uuid.uuid4().hex
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            atomic_text(lease_path, json.dumps({"token": token, "at": time.time()}))
            pending = pending_batches(work)
            if pending:
                batch = read_json(pending[0])
                if batch:
                    atomic_text(os.path.join(work, "received.json"), json.dumps({"batch_id": batch["batch_id"], "at": time.time()}))
                    return batch
            time.sleep(0.5)
        return {"status": "timeout"}
    finally:
        if read_json(lease_path, {}).get("token") == token:
            try:
                os.remove(lease_path)
            except OSError:
                pass


def acknowledge(work, batch_id):
    if not re.fullmatch(r"[0-9]+-[a-f0-9]{8}", batch_id):
        raise ValueError("Invalid feedback batch ID")
    if not os.path.isfile(os.path.join(work, "feedback-batches", batch_id + ".json")):
        raise ValueError("Feedback batch does not exist")
    path = os.path.join(work, "acknowledged.json")
    acked = set(read_json(path, []))
    acked.add(batch_id)
    atomic_text(path, json.dumps(sorted(acked)))
    return {"status": "acknowledged", "batch_id": batch_id}


def handle_review_control():
    """Shared poll/ack/status CLI for review loops."""
    if not any(arg in sys.argv for arg in ("--poll", "--ack", "--status")):
        return False
    import argparse
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--poll", metavar="WORK")
    group.add_argument("--ack", nargs=2, metavar=("WORK", "BATCH_ID"))
    group.add_argument("--status", metavar="WORK")
    ap.add_argument("--timeout", type=float, default=3600)
    a = ap.parse_args()
    result = poll_feedback(a.poll, a.timeout) if a.poll else acknowledge(*a.ack) if a.ack else agent_status(a.status)
    print(json.dumps(result), flush=True)
    return True


def _etag_for(path):
    st = os.stat(path)
    return f'"{st.st_mtime_ns:x}-{st.st_size:x}"', st.st_size


def _is_media_file(path):
    return os.path.splitext(path)[1].lower() in MEDIA_EXTS


def build_server(root, page, feedback, scenes, video, port, words=None, chapters=None):
    work = os.path.dirname(os.path.abspath(feedback))

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            self._cache_control = "no-cache"
            self._etag = None
            super().__init__(*a, directory=root, **k)

        def log_message(self, *a):
            pass

        def end_headers(self):
            self.send_header("Cache-Control", self._cache_control)
            if self._etag:
                self.send_header("ETag", self._etag)
            super().end_headers()

        def reply(self, obj):
            self._cache_control = "no-cache"
            self._etag = None
            body = json.dumps(obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/api/feedback":
                return self.send_error(404)
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                return self.send_error(403)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 1048576:
                    return self.send_error(413)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict) or not isinstance(data.get("comments", []), list) or not isinstance(data.get("overall", ""), str):
                    raise ValueError("Invalid feedback")
                for c in data.get("comments", []):
                    if not isinstance(c, dict) or not isinstance(c.get("t"), (int, float)) or not isinstance(c.get("note"), str) or not isinstance(c.get("scene"), str):
                        raise ValueError("Invalid comment")
                    if "category" in c and not isinstance(c["category"], str):
                        raise ValueError("Invalid category")
                    if "chapter" in c and not isinstance(c["chapter"], str):
                        raise ValueError("Invalid chapter")
            except (ValueError, TypeError):
                return self.send_error(400)

            batch_id = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
            context = read_json(os.path.join(work, "review-context.json"), {})
            current_video = context.get("video", video)
            ctx_scenes = context.get("scenes", scenes)
            ctx_words = context.get("words", words)
            ctx_chapters = context.get("chapters", chapters)
            by_scene = {s["id"]: s for s in ctx_scenes}

            frames = save_frames(data, current_video, os.path.join(work, "review-frames", batch_id), max_workers=4)
            enriched_comments = []
            for i, c in enumerate(data.get("comments", [])):
                sc = by_scene.get(c["scene"], {})
                item = {
                    "t": round(float(c["t"]), 3),
                    "scene": c["scene"],
                    "chapter": (c.get("chapter") or sc.get("chapter") or "").strip(),
                    "category": (c.get("category") or "").strip(),
                    "note": c["note"],
                }
                if i in frames:
                    item["frame"] = frames[i]
                enriched_comments.append(item)

            markdown = notes_markdown(data, ctx_scenes, current_video, frames, ctx_words, ctx_chapters)
            folder = os.path.join(work, "feedback-batches")
            markdown_path = os.path.join(folder, batch_id + ".md")
            atomic_text(markdown_path, markdown)
            batch = {
                "status": "feedback",
                "batch_id": batch_id,
                "created_at": datetime.now().strftime("%H:%M:%S"),
                "video": os.path.basename(current_video),
                "feedback_path": markdown_path,
                "feedback": markdown,
                "approved": not data.get("comments") and not data.get("overall", "").strip(),
                "overall": data.get("overall", "").strip(),
                "comments": enriched_comments,
            }
            atomic_text(os.path.join(folder, batch_id + ".json"), json.dumps(batch, ensure_ascii=False))
            atomic_text(feedback, markdown)
            self.reply({"ok": True, "batch_id": batch_id, "agent": agent_status(work)["state"]})
            print(f"Feedback saved: {markdown_path}", flush=True)

        def _serve_media(self, file, head_only=False):
            etag, size = _etag_for(file)
            self._cache_control = "public, max-age=60"
            self._etag = etag
            rng = self.headers.get("Range")

            if not rng:
                if self.headers.get("If-None-Match") == etag:
                    self.send_response(304)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", self.guess_type(file))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(size))
                self.end_headers()
                if not head_only:
                    self._stream_slice(file, 0, size - 1)
                return

            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng)
            if not m or not any(m.groups()):
                return self.range_error(size)
            if not m.group(1):
                start, end = max(0, size - int(m.group(2))), size - 1
            else:
                start = int(m.group(1))
                end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            if start > end or start >= size:
                return self.range_error(size)
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(file))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            if not head_only:
                self._stream_slice(file, start, end)

        def _stream_slice(self, file, start, end):
            with open(file, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    left -= len(chunk)

        def do_HEAD(self):
            path = urlsplit(self.path).path
            file = self.translate_path(path)
            if os.path.isfile(file) and _is_media_file(file):
                return self._serve_media(file, head_only=True)
            self._cache_control = "no-cache"
            self._etag = None
            return super().do_HEAD()

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/version":
                return self.reply({"version": os.stat(page).st_mtime_ns})
            if path == "/api/health":
                return self.reply({"work": work})
            if path == "/api/status":
                return self.reply(agent_status(work))
            if path == "/api/history":
                return self.reply({"batches": list_history(work)})

            file = self.translate_path(path)
            if os.path.isfile(file) and _is_media_file(file):
                return self._serve_media(file, head_only=False)
            self._cache_control = "no-cache"
            self._etag = None
            return super().do_GET()

        def range_error(self, size):
            self._cache_control = "no-cache"
            self._etag = None
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(root, page, feedback, scenes, video, port, open_browser, timeout, words=None, chapters=None):
    """Keep media available across submissions; the agent listens with a separate foreground poll."""
    work = os.path.dirname(os.path.abspath(feedback))
    ctx = {"video": video, "scenes": scenes, "words": words, "chapters": chapters}
    atomic_text(os.path.join(work, "review-context.json"), json.dumps(ctx, ensure_ascii=False))
    info_path = os.path.join(work, "review-server.json")
    info = read_json(info_path, {})
    existing = info.get("url", "")
    if existing.startswith("http://127.0.0.1:"):
        try:
            health = json.load(urlopen(existing.split("/review/")[0] + "/api/health", timeout=1))
            if health.get("work") == work:
                print(f"Review page: {existing}\nReused running review server. Poll for feedback with --poll {work}", flush=True)
                if open_browser:
                    webbrowser.open(existing)
                return
        except (OSError, ValueError):
            pass
    try:
        server = build_server(root, page, feedback, scenes, video, port, words, chapters)
    except OSError:
        server = build_server(root, page, feedback, scenes, video, 0, words, chapters)
    url = f"http://127.0.0.1:{server.server_port}/" + os.path.relpath(page, root)
    atomic_text(info_path, json.dumps({"url": url, "pid": os.getpid()}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Review page: {url}\nMedia stays available after Send. Listen with --poll {work}", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        threading.Event().wait(timeout)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


PAGE = """<!DOCTYPE html>
<html data-theme="light"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Video review</title>
<style>{css}</style></head>
<body>
  <main class="stage">
    <div class="player" id="player">
      <video id="v" src="{src}" playsinline preload="auto"></video>
      <canvas id="picture" aria-label="Video preview"></canvas>
      <img id="poster" src="{poster}" alt="Video loading" />
    </div>
    <div id="media-status" class="media-status" role="status"></div>
    <div class="controls">
      <div class="row">
        <button id="play" class="play" type="button" aria-label="Play or pause">▶</button>
        <span id="tc" class="tc"></span>
        <span id="chap-chip" class="chip accent"></span>
        <span id="scene" class="chip"></span>
        <span id="shuttle-chip" class="chip shuttle" hidden></span>
        <select id="speed" class="speed" aria-label="Playback speed">
          <option value="0.25">0.25×</option><option value="0.5">0.5×</option><option value="0.75">0.75×</option>
          <option value="1">Normal</option><option value="1.25">1.25×</option><option value="1.5">1.5×</option>
          <option value="1.75">1.75×</option><option value="2">2×</option>
        </select>
        <button id="keysbtn" class="icon-btn push" type="button" aria-label="Keyboard shortcuts">?</button>
      </div>
      <div id="keys" class="keys" hidden>
        <div><span>Play / pause</span><kbd>Space</kbd></div>
        <div><span>Step 1 frame</span><span><kbd>,</kbd> <kbd>.</kbd> / <kbd>←</kbd> <kbd>→</kbd></span></div>
        <div><span>Step 1 second</span><span><kbd>Shift</kbd> + <kbd>,</kbd> <kbd>.</kbd></span></div>
        <div><span>Prev / next scene</span><span><kbd>[</kbd> <kbd>]</kbd></span></div>
        <div><span>Prev / next chapter</span><span><kbd>Shift</kbd> + <kbd>[</kbd> <kbd>]</kbd></span></div>
        <div><span>Shuttle (−1× / pause / 1× / 2×)</span><span><kbd>J</kbd> <kbd>K</kbd> <kbd>L</kbd></span></div>
        <div><span>New note at playhead</span><span><kbd>N</kbd> / <kbd>C</kbd></span></div>
        <div><span>Submit note / Back</span><span><kbd>Enter</kbd> / <kbd>Esc</kbd></span></div>
      </div>
      <div class="timeline-stack">
        <div id="chap-bar"><div id="chap-head"></div></div>
        <div class="tier-row">
          <span class="tier-lbl">Scenes</span>
          <div class="zoom-group" role="group" aria-label="Timeline zoom">
            <button type="button" class="zoom-btn" data-zoom="fit">Fit All</button>
            <button type="button" class="zoom-btn" data-zoom="chapter">Chapter</button>
            <button type="button" class="zoom-btn" data-zoom="2x">2×</button>
            <button type="button" class="zoom-btn" data-zoom="4x">4×</button>
          </div>
          <span id="zoom-info" class="zoom-info"></span>
        </div>
        <div id="bar-wrap"><div id="bar-track"><div id="head"></div></div></div>
      </div>
    </div>
  </main>
  <aside class="rail">
    <div class="rail-top">
      <div class="rail-head">
        <span class="section">Video review</span>
        <span id="count" class="dim"></span>
        <button id="theme" class="icon-btn push" type="button" aria-label="Toggle light or dark mode">☀</button>
      </div>
      <div class="tabs" role="tablist">
        <button type="button" class="tab-btn active" data-tab="notes" role="tab">Notes <span id="notes-badge" class="badge"></span></button>
        <button type="button" class="tab-btn" data-tab="transcript" role="tab">Transcript</button>
      </div>
    </div>
    <div class="rail-scroll">
      <div id="panel-notes" class="tab-panel">
        <div class="compose">
          <div class="compose-head"><span class="chip" id="at">0:00.00</span></div>
          <div id="cat-row" class="cat-row" aria-label="Comment category"></div>
          <textarea id="note" placeholder="What should change here?"></textarea>
          <div class="compose-foot"><button id="add" class="btn push" type="button" disabled>Add comment<span class="key">⏎</span></button></div>
        </div>
        <div class="filter-row">
          <select id="chap-filter" class="chap-filter" aria-label="Filter notes by chapter"></select>
        </div>
        <div id="list" class="cards"></div>
        <details id="history-box" class="history-box">
          <summary><span>Sent history (<span id="history-count">0</span>)</span></summary>
          <div id="history-list" class="history-list"></div>
        </details>
      </div>
      <div id="panel-transcript" class="tab-panel" hidden>
        <div class="tx-bar">
          <div class="tx-search-wrap">
            <input id="tx-search" class="search-input" type="search" placeholder="Search transcript… (⌘F)" aria-label="Search transcript" />
            <button id="tx-clear" class="tx-clear" type="button" aria-label="Clear search">✕</button>
          </div>
          <span id="tx-meta" class="tx-meta"></span>
        </div>
        <div id="tx-list"></div>
      </div>
    </div>
    <div class="rail-foot">
      <textarea id="overall" placeholder="Overall note (optional)"></textarea>
      <button id="send" class="send" type="button">Looks good</button>
      <div id="agent-status" class="dim" role="status"></div>
      <div id="status" role="status"></div>
    </div>
  </aside>
  <script>
    const SCENES = {scenes};
    const CHAPTERS = {chapters};
    const TRANSCRIPT = {transcript};
    const DUR = {dur}, FPS = {fps};
    {js}
  </script>
</body></html>"""
