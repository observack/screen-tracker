// Every 5 seconds: is this page in front, and is a real video playing?
(() => {
if (location.host === "127.0.0.1:8765" || location.host === "localhost:8765") return; // our own dashboard
const EVERY = 5000;
let lastTick = Date.now();

let state = ""; // why the page's video is or isn't counted, shown in the dashboard's settings

function playingVideo() {
  let best = null;
  state = "";
  if (NETFLIX && !netflixId()) return null; // trailers on the browse page
  for (const v of document.querySelectorAll("video")) {
    if (v.paused || v.ended) { state ||= "paused"; continue; }
    if (v.readyState < 3) { state = "still loading"; continue; }
    // Skip silent looping previews and short adverts or background clips.
    if (v.muted && (v.loop || !(v.duration > 60))) { state = "a short muted clip"; continue; }
    if (v.duration < 10) { state = "under 10 seconds long"; continue; }
    const size = v.clientWidth * v.clientHeight;
    if (size < 20000 && v.muted) { state = "a small muted clip"; continue; }
    if (!best || size > best.clientWidth * best.clientHeight) best = v;
  }
  if (best) state = "playing";
  return best;
}

// Netflix never puts the name in the page title, so ask Netflix for it, using the page's own sign-in.
// This address isn't documented and has moved before; the player's on-screen title is the fallback.
const NETFLIX = /(^|\.)netflix\.com$/.test(location.hostname);
const names = new Map(); // video id -> name
const tries = new Map(); // video id -> { count, at }
let nameProblem = "";
const netflixId = () => (location.pathname.match(/^\/watch\/(\d+)/) || [])[1];

function netflixName(video, id) {
  if (!video || !video.title) return "";
  if (video.type !== "show") return video.title;
  const find = (want) => {
    for (const s of video.seasons || []) for (const e of s.episodes || [])
      if (String(e.id ?? e.episodeId) === String(want)) return [s, e];
  };
  const hit = find(id) || (String(video.id) === String(id) && find(video.currentEpisode));
  if (!hit) return video.title;
  const [s, e] = hit;
  return [video.title, video.hiddenEpisodeNumbers ? "" : `S${s.seq} E${e.seq}`, e.title].filter(Boolean).join(": ");
}

async function lookUp(id) {
  const t = tries.get(id) || { count: 0, at: 0 };
  if (names.has(id) || t.count >= 5 || Date.now() - t.at < 30000) return;
  tries.set(id, { count: t.count + 1, at: Date.now() });
  try {
    const r = await fetch(`https://www.netflix.com/nq/website/memberapi/release/metadata?movieid=${id}`, { credentials: "include" });
    if (!r.ok) throw new Error(`error ${r.status}`);
    const name = netflixName((await r.json()).video, id);
    if (!name) throw new Error("no name in the reply");
    names.set(id, name);
    nameProblem = "";
    send({ type: "name", url: `https://www.netflix.com/watch/${id}`, title: name });
  } catch (e) {
    nameProblem = String(e.message || e).slice(0, 80);
  }
}

function readNetflix() {
  const id = netflixId();
  if (!id || names.has(id)) return;
  lookUp(id);
  const box = document.querySelector('[data-uia="video-title"]');
  if (!box) return;
  const parts = [...box.children].map((n) => n.textContent.trim()).filter(Boolean);
  const shown = (parts.length ? parts : [box.textContent.trim()]).join(": ");
  if (shown) send({ type: "name", url: location.href, title: shown });
}

// Fill in names for anything recorded earlier without one.
async function nameOlder() {
  const ids = await chrome.runtime.sendMessage({ type: "unnamed" }).catch(() => []);
  for (const id of ids || []) await lookUp(id);
}

function videoInfo() {
  if (NETFLIX) return { title: names.get(netflixId()) || "Netflix", channel: "" };
  const clean = document.title.replace(/^\(\d+\)\s*/, "").replace(/ - YouTube$/, "");
  let title = clean;
  let channel = "";
  if (/(^|\.)youtube\.com$/.test(location.hostname)) {
    const h = document.querySelector("ytd-watch-metadata h1");
    const c = document.querySelector("ytd-watch-metadata ytd-channel-name a");
    title = (h && h.textContent.trim()) || clean;
    channel = (c && c.textContent.trim()) || "";
  }
  return { title, channel };
}

function send(msg) {
  try {
    chrome.runtime.sendMessage(msg).catch(() => {});
  } catch {
    stop(); // the extension was reloaded; this copy is finished
  }
}

let lastSite = 0;
function sendSite() {
  if (window !== window.top || document.visibilityState !== "visible" || !document.hasFocus()) return;
  lastSite = Date.now();
  send({ type: "site", url: location.href, title: (NETFLIX && names.get(netflixId())) || document.title });
}
// Report right after a click, scroll or tab switch. Only the fact that it happened is used.
function onAction() {
  if (Date.now() - lastSite > 1000) sendSite();
}

function tick() {
  const now = Date.now();
  const elapsed = Math.min((now - lastTick) / 1000, 70); // hidden tabs may only tick once a minute
  lastTick = now;
  sendSite();
  const v = playingVideo();
  if (state) send({ type: "check", url: location.href, title: document.title, state,
                    note: NETFLIX && !names.has(netflixId()) ? nameProblem : "" });
  if (v) {
    send({ type: "video", url: location.href, ...videoInfo(), played: elapsed,
           duration: Number.isFinite(v.duration) ? v.duration : null });
  }
}

const ACTIONS = ["click", "scroll", "focus", "visibilitychange"];
const timers = [setInterval(tick, EVERY)];
if (NETFLIX && window === window.top) {
  timers.push(setInterval(readNetflix, 1000));
  readNetflix();
  nameOlder();
}
function stop() {
  timers.forEach(clearInterval);
  for (const a of ACTIONS) window.removeEventListener(a, onAction, true);
}
if (globalThis.screenTrackerStop) globalThis.screenTrackerStop(); // an older copy in this tab
globalThis.screenTrackerStop = stop;
for (const a of ACTIONS) window.addEventListener(a, onAction, { capture: true, passive: true });
})();
