"use strict";
const $ = (id) => document.getElementById(id);
const CATS = ["Work", "Social", "Communication", "Entertainment", "Learning", "Other"];
const TITLES = { day: "", trends: "Trends", videos: "Videos", history: "History", settings: "Settings" };
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const color = (c) => CATS.includes(c) ? `var(--c-${c})` : "var(--ink2)"; // browsers hold many categories
let view = "day", span = 7, data = null, status = null, request = 0, lastLoad = 0, pressing = false, results = null;
const expanded = new Set(), noIcon = new Set();

// Titles come from websites, so everything is added as text and never as HTML.
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === "style" ? Object.assign(n.style, v) : k in n ? (n[k] = v) : n.setAttribute(k, v);
  n.append(...kids.filter((k) => k != null));
  return n;
}
function svg(tag, attrs = {}, text) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (text != null) n.textContent = text;
  return n;
}
function glyph(id) { const s = svg("svg"); s.append(svg("use", { href: "#" + id })); return s; }
function dur(s) {
  if (s < 60) return `${Math.round(s)}s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m}m` : m % 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m / 60}h`;
}
const date = (t, o) => new Date(t * 1000).toLocaleDateString([], o);
const clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const hour = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "numeric" });
const dayLabel = (t) => date(t, { weekday: "short", day: "numeric", month: "short" });
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const now = () => iso(new Date());
const quiet = (text) => el("p", { className: "quiet" }, text);
const card = (title, ...kids) => el("section", {}, title ? el("div", { className: "head" }, el("h3", {}, title)) : null, ...kids);
const link = (url, text) => /^https?:\/\//.test(url) ? el("a", { href: url, target: "_blank", rel: "noreferrer" }, text) : text;
const dot = (cat) => el("i", { className: "dot", style: { background: color(cat) } });

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "X-Screen-Tracker": "1" }, body: body instanceof File ? body : JSON.stringify(body) });
  if (!r.ok) throw new Error("request failed");
  return r.json();
}

function logo(kind, name) {
  const box = el("span", { className: "logo", "aria-hidden": "true" }), key = kind + ":" + name;
  box.textContent = (name.match(/[\p{L}\p{N}]/u) || ["?"])[0].toUpperCase();
  if (!noIcon.has(key) && !(status && status.demo)) {
    const img = el("img", { alt: "" });
    img.onload = () => { box.replaceChildren(img); box.classList.add("has"); };
    img.onerror = () => { noIcon.add(key); setTimeout(() => noIcon.delete(key), 60000); };
    img.src = `/api/icon?kind=${kind}&name=${encodeURIComponent(name)}`;
  }
  return box;
}

function showTip(x, y, ...kids) {
  const t = $("tip");
  t.replaceChildren(...kids);
  t.hidden = false;
  t.style.left = Math.max(8, Math.min(x + 14, innerWidth - t.offsetWidth - 8)) + "px";
  t.style.top = Math.max(8, Math.min(y + 16, innerHeight - t.offsetHeight - 8)) + "px";
}
const hideTip = () => { $("tip").hidden = true; };
function tip(node, build) {
  node.addEventListener("pointermove", (e) => showTip(e.clientX, e.clientY, ...build()));
  node.addEventListener("focus", () => { if (node.matches(":focus-visible")) { const b = node.getBoundingClientRect(); showTip(b.left + b.width / 2, b.top + 16, ...build()); } });
  node.addEventListener("pointerleave", hideTip);
  node.addEventListener("blur", hideTip);
}

const keys = (cats) => el("div", { className: "keys" }, ...cats.filter((c) => c.seconds >= 1).map((c) => el("button", { title: `Set a daily limit for ${c.name}`, onclick: () => openLimit(c.name) }, dot(c.name), c.name, el("b", {}, dur(c.seconds)))));
const facts = (rows) => el("dl", { className: "facts" }, ...rows.filter(Boolean).map(([k, v]) => el("div", {}, el("dt", {}, k), el("dd", {}, v))));
const versus = (value, base, words) => {
  const d = value - base;
  return Math.abs(d) < 60 ? `About the same as ${words}` : `${dur(Math.abs(d))} ${d > 0 ? "more" : "less"} than ${words}`;
};

// Day ------------------------------------------------------------------
function ribbon(r, width) {
  const names = r.apps.slice(0, 7).map((a) => a.name), W = Math.max(width, 260), narrow = W < 560;
  const L = narrow ? 92 : 148, top = 54, laneY = top + 18, laneH = 25, H = laneY + names.length * laneH + 22;
  let from = r.from + Math.floor((r.first - r.from) / 3600) * 3600;
  let to = Math.min(r.to, r.from + Math.ceil((r.last - r.from) / 3600) * 3600);
  while (to - from < 6 * 3600) { if (to + 3600 <= r.to) to += 3600; else from -= 3600; }
  const x = (t) => L + (W - L) * (t - from) / (to - from);
  const s = svg("svg", { id: "ribbon", class: "chart", viewBox: `0 0 ${W} ${H}`, height: H, role: "img",
    "aria-label": "Timeline of the day. The same activity is listed under History." });
  const step = Math.ceil((to - from) / 3600 / (narrow ? 4 : 9)) * 3600;
  for (let t = from; t <= to; t += step) {
    s.append(svg("line", { x1: x(t), x2: x(t), y1: top + 6, y2: H - 20, stroke: "var(--line)" }));
    s.append(svg("text", { x: x(t), y: H - 4, "text-anchor": t === from ? "start" : t + step > to ? "end" : "middle" }, hour(t)));
  }
  s.append(svg("text", { x: 0, y: top / 2 + 5, class: "name" }, "Everything"));
  s.append(svg("rect", { x: L, y: 0, width: W - L, height: top, rx: 8, fill: "var(--fill)" }));
  const mark = (g, y, h) => svg("rect", { x: x(g.start), y, width: Math.max(1.5, x(g.end) - x(g.start) - (x(g.end) - x(g.start) > 4 ? 1 : 0)), height: h, rx: h > 30 ? 2 : 3, fill: color(g.cat) });
  names.forEach((n, i) => {
    const cut = narrow ? 11 : 19;
    s.append(svg("text", { x: 0, y: laneY + i * laneH + 13, class: "name" }, n.length > cut ? n.slice(0, cut - 1) + "…" : n));
  });
  for (const g of r.segments) {
    s.append(mark(g, 0, top));
    const i = names.indexOf(g.app);
    if (i >= 0) s.append(mark(g, laneY + i * laneH + 2, 15));
  }
  // One pointer area finds the nearest block, so thin ones are easy to reach.
  s.addEventListener("pointermove", (e) => {
    const b = s.getBoundingClientRect(), t = from + ((e.clientX - b.left) / b.width * W - L) / (W - L) * (to - from);
    const lane = Math.floor((e.clientY - b.top - laneY) / laneH), reach = (to - from) / (W - L) * 8;
    let best = null, gap = reach;
    for (const g of r.segments) {
      if (lane >= 0 && g.app !== names[lane]) continue;
      const d = t < g.start ? g.start - t : t > g.end ? t - g.end : 0;
      if (d < gap || (d === 0 && gap !== 0)) { best = g; gap = d; }
    }
    if (!best) return hideTip();
    showTip(e.clientX, e.clientY, dot(best.cat), el("b", {}, best.site || best.app), el("div", {}, best.site ? `${best.app}, ${best.cat}` : best.cat),
      el("div", {}, `${clock(best.start)} – ${clock(best.end)}, ${dur(best.end - best.start)}`));
  });
  s.addEventListener("pointerleave", hideTip);
  return s;
}

function list(id, kind, rows, none, extra) {
  if (!rows.length) return quiet(none);
  const box = el("div"), max = rows[0].seconds, all = expanded.has(id);
  for (const r of all ? rows : rows.slice(0, 8)) {
    const b = el("button", { className: "item" }, logo(kind, r.name), el("span", { className: "name", title: r.name }, r.name),
      el("span", { className: "val" }, dur(r.seconds), extra ? extra(r) : null),
      el("span", { className: "track" }, el("i", { style: { width: r.seconds / max * 100 + "%", background: color(r.cat) } })));
    b.onclick = () => openPanel(kind, r.name);
    box.append(b);
  }
  if (rows.length > 8 && !all) box.append(el("button", { className: "more", onclick: () => { expanded.add(id); draw(); } }, `Show all ${rows.length}`));
  return box;
}

function limitCard(r) {
  if (!r.limits.length) return null;
  return card("Daily limits", el("div", { className: "limits" }, ...r.limits.map((l) => {
    const left = l.minutes * 60 - l.seconds, over = left <= 0;
    const b = el("button", { className: over ? "over" : "" },
      el("span", { className: "line" }, el("span", {}, l.name), el("span", { className: "val" }, over ? (left > -60 ? "Limit reached" : `${dur(-left)} over`) : `${dur(left)} left`)),
      el("div", { className: "meter" }, el("i", { style: { width: Math.min(100, l.seconds / l.minutes / 0.6) + "%" } })),
      el("small", {}, `${dur(l.seconds)} of ${dur(l.minutes * 60)}`));
    b.onclick = () => l.kind === "category" ? openLimit(l.name) : openPanel(l.kind, l.name);
    return b;
  })));
}

function drawDay(r) {
  if (!r.segments.length) return [card("", quiet(r.today ? "Nothing recorded yet today. Use your Mac for a minute and it will appear here." : "Nothing was recorded on this day.")), limitCard(r)];
  const wrap = el("div");
  const main = el("section", {},
    el("div", { className: "hero" },
      el("div", { className: "big" }, el("b", {}, dur(r.total)), el("span", {}, r.usual == null ? "Screen time" : versus(r.total, r.usual, r.today ? "usual by this time" : "usual"))),
      facts([["First use", clock(r.first)], r.longest && ["Longest stretch", dur(r.longest.end - r.longest.start)], ["App switches", r.switches.toLocaleString()], ["Video", dur(r.video_seconds)]])),
    wrap, keys(r.categories));
  requestAnimationFrame(() => { if (wrap.isConnected) wrap.replaceChildren(ribbon(r, wrap.clientWidth)); });
  wrap.style.minHeight = 94 + Math.min(7, r.apps.length) * 25 + "px";
  return [main, limitCard(r), el("div", { className: "two" },
    card("Apps", list("apps", "app", r.apps, "")),
    card("Websites", list("sites", "site", r.sites, "No websites recorded. Add the browser extension to see these.")))];
}

// Trends ---------------------------------------------------------------
function columns(rows, width, key, open) {
  const W = Math.max(width, 260), H = 210, L = 34, B = 24, T = 8, n = rows.length, max = Math.max(...rows.map((d) => d.total), 60);
  const step = [600, 1200, 1800, 3600, 7200, 10800, 14400, 21600].find((s) => max / s <= 4) || 28800, top = Math.ceil(max / step) * step;
  const y = (v) => T + (H - T - B) * (1 - v / top), slot = (W - L) / n, bw = Math.min(24, slot * .66);
  const s = svg("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`, height: H, role: "group", "aria-label": key });
  for (let v = 0; v <= top; v += step) s.append(svg("line", { x1: L, x2: W, y1: y(v), y2: y(v), stroke: v ? "var(--line)" : "var(--edge)" }), svg("text", { x: L - 7, y: y(v) + 4, "text-anchor": "end" }, v ? dur(v) : "0"));
  const every = Math.ceil(n / (W < 560 ? 5 : 10));
  rows.forEach((d, i) => {
    const x = L + slot * i + (slot - bw) / 2;
    if ((n - 1 - i) % every === 0) s.append(svg("text", { x: x + bw / 2, y: H - 5, "text-anchor": "middle" }, n <= 7 ? date(d.start, { weekday: "short" }) : date(d.start, { day: "numeric", month: "short" })));
    const parts = d.cats.map((v, j) => [CATS[j], v]).filter((p) => p[1] > 0);
    const hit = svg("rect", { x: L + slot * i, y: 0, width: slot, height: H - B, fill: "transparent", tabindex: 0, role: open ? "button" : "img", "aria-label": `${dayLabel(d.start)}: ${dur(d.total)}` });
    let sum = 0;
    parts.forEach(([c, v], j) => {
      const base = y(sum) - (j ? 2 : 0); sum += v;
      const t = Math.min(y(sum), base - 1), q = j === parts.length - 1 ? Math.min(4, base - t, bw / 2) : 0;
      s.append(svg("path", { fill: color(c), d: `M${x},${base}V${t + q}Q${x},${t} ${x + q},${t}H${x + bw - q}Q${x + bw},${t} ${x + bw},${t + q}V${base}Z` }));
    });
    tip(hit, () => [el("b", {}, dur(d.total)), ` ${dayLabel(d.start)}`, ...parts.length > 1 || open ? parts.map(([c, v]) => el("div", {}, dot(c), el("b", {}, dur(v)), " " + c)) : []]);
    if (open) { hit.style.cursor = "pointer"; hit.onclick = () => open(d); hit.onkeydown = (e) => { if (e.key === "Enter") open(d); }; }
    s.append(hit);
  });
  return s;
}

function heat(r) {
  const max = Math.max(...r.heat.flat(), 1), box = el("div", { className: "heat", role: "img", "aria-label": "Average use by weekday and hour" });
  const label = (h) => new Date(2026, 0, 1, h).toLocaleTimeString([], { hour: "numeric" });
  r.heat.forEach((row, d) => {
    box.append(el("b", {}, DAYS[d]));
    row.forEach((v, h) => {
      const c = el("i");
      if (v >= 30) c.style.background = `rgba(var(--heat),${(.16 + .84 * v / max).toFixed(2)})`;
      tip(c, () => [el("b", {}, dur(v)), ` ${DAYS[d]}, ${label(h)}`]);
      box.append(c);
    });
  });
  box.append(el("b"));
  for (let h = 0; h < 24; h += 6) box.append(el("b", { style: { gridColumn: "span 6" } }, label(h)));
  return box;
}

function drawTrends(r) {
  if (!r.total) return [card("", quiet("Nothing recorded in this period."))];
  const wrap = el("div", { style: { minHeight: "210px" } });
  requestAnimationFrame(() => { if (wrap.isConnected) wrap.replaceChildren(columns(r.days, wrap.clientWidth, "Screen time by day", (d) => { $("date").value = d.date; location.hash = "day"; })); });
  const change = (x) => x.before == null || Math.abs(x.seconds - x.before) < 60 ? null : el("small", {}, (x.seconds > x.before ? "+" : "−") + dur(Math.abs(x.seconds - x.before)));
  return [el("section", {}, el("div", { className: "hero" },
    el("div", { className: "big" }, el("b", {}, dur(r.average)), el("span", {}, "A day on average" + (r.before == null ? "" : `. ${versus(r.total, r.before, `the ${span} days before`)} in total`))),
    facts([["Total", dur(r.total)], r.busiest && ["Busiest day", `${date(r.busiest.start, { weekday: "short", day: "numeric" })}, ${dur(r.busiest.total)}`], ["Video", dur(r.video_seconds)]])),
  wrap, keys(r.categories)),
  card("When you're on your Mac", heat(r)),
  el("div", { className: "two" }, card("Top apps", list("t-apps", "app", r.apps, "", change)), card("Top websites", list("t-sites", "site", r.sites, "No websites recorded.", change)))];
}

// Videos and history -----------------------------------------------------
function table(heads, rows) {
  return el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, ...heads.map(([h, c]) => el("th", { className: c || "" }, h)))), el("tbody", {}, ...rows)));
}
const started = (v) => v.source === "netflix" ? "No time" : clock(v.start);
const watched = (v) => v.seconds == null ? "Unknown" : (v.source === "safari" ? "~" : "") + dur(v.seconds);

function drawVideos(r) {
  if (!r.videos.length) return [card("", quiet("No videos recorded on this day."))];
  const timed = r.videos.filter((v) => v.watched != null);
  return [el("section", {}, el("div", { className: "hero" }, el("div", { className: "big" }, el("b", {}, dur(r.video_seconds)),
    el("span", {}, `Watched across ${timed.length} ${timed.length === 1 ? "video" : "videos"}`))),
  table([["Started"], ["Video"], ["Watched", "n"], ["Length", "n"]], r.videos.map((v) => el("tr", {},
    el("td", { className: "t" }, started(v)),
    el("td", { className: "wrap" }, el("div", { className: "cell" }, logo("site", v.site), el("div", {}, link(v.url, v.title), el("small", {}, [v.channel, v.site].filter(Boolean).join(", "))))),
    el("td", { className: "n" }, watched({ seconds: v.watched, source: v.source })), el("td", { className: "n" }, v.duration ? dur(v.duration) : "")))))];
}

function drawHistory(r) {
  const rows = results || [
    ...r.segments.map((g) => ({ type: g.site ? "site" : "app", name: g.site ? g.title : g.app, sub: g.site || g.cat, domain: g.site, start: g.start, seconds: g.end - g.start })),
    ...r.videos.map((v) => ({ type: "video", name: v.title, sub: v.channel || v.site, domain: v.site, url: v.url, start: v.start, seconds: v.watched, source: v.source })),
  ].sort((a, b) => b.start - a.start);
  if (!rows.length) return [card("", quiet(results ? "Nothing matches that search." : "Nothing was recorded on this day."))];
  const shown = expanded.has("history") ? rows : rows.slice(0, 100);
  return [el("section", {}, table([["When"], ["What"], ["For", "n"]], shown.map((x) => el("tr", {},
    el("td", { className: "t" }, (results ? dayLabel(x.start) + ", " : "") + started(x)),
    el("td", { className: "wrap" }, el("div", { className: "cell" }, logo(x.type === "app" ? "app" : "site", x.type === "app" ? x.name : x.domain || x.sub),
      el("div", {}, link(x.url || "", x.name), el("small", {}, (x.type === "video" ? "Video, " : "") + x.sub)))),
    el("td", { className: "n" }, watched(x))))),
  rows.length > shown.length ? el("button", { className: "more", onclick: () => { expanded.add("history"); draw(); } }, `Show all ${rows.length}`) : null)];
}

// Details panel -----------------------------------------------------------
const LIMITS = [0, 15, 30, 45, 60, 90, 120, 180, 240, 360, 480];
function limitPicker(kind, name, minutes, done) {
  const options = [...new Set([...LIMITS, minutes])].sort((a, b) => a - b);
  const s = el("select", {}, ...options.map((m) => el("option", { value: m, selected: m === minutes }, m ? dur(m * 60) : "No limit")));
  s.onchange = async () => { await save("/api/limit", { kind, name, minutes: +s.value }); if (done) done(); };
  return el("label", { className: "row" }, el("span", {}, "Daily limit", el("small", {}, "Your Mac sends a notification when you reach it.")), s);
}
async function save(path, body) {
  try { await api(path, body); } catch { alert("That couldn't be saved. Try again."); }
  loadStatus();
  load(true, true);
}
function panelHead(name, mark) {
  const close = el("button", { className: "icon", "aria-label": "Close" }, glyph("i-close"));
  close.onclick = () => $("panel").close();
  return el("div", { className: "who" }, mark, el("h2", { id: "panel-name" }, name), close);
}
function openLimit(name) {
  const set = status && status.limits.find((l) => l.kind === "category" && l.name === name);
  $("panel").replaceChildren(panelHead(name, null), limitPicker("category", name, set ? set.minutes : 0));
  if (!$("panel").open) $("panel").showModal();
}
async function openPanel(kind, name) {
  hideTip();
  let d;
  try { d = await api(`/api/detail?kind=${kind}&name=${encodeURIComponent(name)}&date=${$("date").value}`); } catch { return; }
  const chart = el("div", { style: { minHeight: "210px" } }), used = d.days.filter((x) => x.seconds > 0);
  const rows = d.days.map((x) => ({ start: x.start, total: x.seconds, cats: CATS.map((c) => c === d.cat ? x.seconds : 0) }));
  const pick = el("select", {}, ...CATS.map((c) => el("option", { selected: c === d.cat }, c)));
  pick.onchange = async () => { await save("/api/category", { kind, name, category: pick.value }); openPanel(kind, name); };
  $("panel").replaceChildren(panelHead(name, logo(kind, name)),
    el("div", { className: "big" }, el("b", { style: { fontSize: "38px" } }, dur(d.days.at(-1).seconds)),
      el("span", {}, `${dayLabel(d.days.at(-1).start)}. Usually ${dur(used.reduce((a, b) => a + b.seconds, 0) / (used.length || 1))} on days you use it.`)),
    el("h3", {}, "Last 14 days"), chart,
    el("h3", {}, "Options"),
    d.browser ? el("div", { className: "row" }, el("span", {}, "Category", el("small", {}, "Browser time is sorted by website instead."))) : el("label", { className: "row" }, el("span", {}, "Category"), pick),
    limitPicker(kind, name, d.limit),
    ...(d.titles.length ? [el("h3", {}, `${d.browser ? "Websites" : kind === "site" ? "Pages" : "Windows"}, last 14 days`), el("table", {}, el("tbody", {}, ...d.titles.map((t) => el("tr", {}, el("td", { className: "wrap" }, t.name), el("td", { className: "n" }, dur(t.seconds))))))] : []));
  if (!$("panel").open) $("panel").showModal();
  chart.replaceChildren(columns(rows, chart.clientWidth, "Last 14 days"));
}
$("panel").onclick = (e) => { if (e.target === $("panel")) { const b = $("panel").getBoundingClientRect(); if (e.clientX < b.left) $("panel").close(); } };
$("panel").onclose = hideTip;

// Loading -----------------------------------------------------------------
function draw() {
  if (view === "settings" || !data) return;
  hideTip();
  $("view").replaceChildren(...({ day: drawDay, trends: drawTrends, videos: drawVideos, history: drawHistory })[view](data).filter(Boolean));
}
// Redrawing while someone is pointing at, selecting or pressing something would get in the way.
const busy = () => pressing || !$("tip").hidden || !getSelection().isCollapsed || $("view").contains(document.activeElement) && document.activeElement.matches(":focus-visible");
async function load(background = false, force = false) {
  if (view === "settings") return;
  lastLoad = Date.now();
  const mine = ++request, q = $("search").value.trim();
  if (!background) $("view").style.opacity = .6;
  try {
    const found = view === "history" && q ? await api(`/api/search?q=${encodeURIComponent(q)}`) : null;
    const r = await api(view === "trends" ? `/api/trends?date=${$("date").value}&days=${span}` : `/api/day?date=${$("date").value}`);
    if (mine === request && (force || !(background && busy()))) { data = r; results = found; draw(); }
  } catch { /* loadStatus shows the problem */ }
  if (mine === request) $("view").style.opacity = 1;
}
async function loadStatus() {
  let problem = "";
  try {
    const first = !status;
    status = await api("/api/status");
    if (first && status.demo) draw();
    $("demo").hidden = !status.demo;
    $("pause").textContent = status.paused ? "Resume" : "Pause";
    $("state").textContent = status.paused ? "Paused" : status.tracking ? "Recording" : "Not recording";
    const e = status.errors;
    if (!status.paused && !status.tracking) problem = "The tracker can't read the current app. " + (e.tracker || "");
    else if (e.title) problem = "Window titles need permission: System Settings > Privacy & Security > Accessibility and Automation.";
    else if (e.safari) problem = "Couldn't read Safari. Open a Safari window and check System Settings > Privacy & Security > Automation.";
    else if (e.notify) problem = "A limit was reached, but the notification couldn't be shown. " + e.notify;
    $("ext").textContent = status.extension ? "Connected" : "Not seen in the last 2 minutes";
    const c = status.video_check;
    $("video-check").textContent = c ? `Latest video on ${c.site}: ${c.state}${c.state === "playing" ? " (being recorded)" : " (not counted)"}${c.note ? `. Netflix didn't give its name: ${c.note}` : ""}` : "";
    if (!$("settings").contains(document.activeElement)) showSettings();
  } catch {
    $("state").textContent = "Not running";
    problem = "Screen Tracker isn't running. Run the installer again to restart it.";
  }
  $("problem").textContent = problem;
  $("problem").hidden = !problem;
}
function showSettings() {
  for (const n of document.querySelectorAll("[data-setting]")) {
    const v = status.settings[n.dataset.setting];
    n.type === "checkbox" ? (n.checked = v === "1") : (n.value = v);
  }
}
function heading() {
  const today = $("date").value === now();
  $("title").textContent = view === "day" ? (today ? "Today" : date(shown() / 1000, { weekday: "long", day: "numeric", month: "long" })) : TITLES[view];
  $("dates").hidden = view === "settings";
  $("range").hidden = view !== "trends";
  $("search").hidden = view !== "history";
  $("next").disabled = $("date").value >= now();
  $("today").hidden = today;
  for (const b of $("range").children) b.setAttribute("aria-pressed", +b.dataset.days === span);
}
function go() {
  const v = location.hash.slice(1);
  view = v in TITLES ? v : "day";
  for (const a of document.querySelectorAll("nav a")) a.hash === "#" + view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  $("settings").hidden = view !== "settings";
  $("view").hidden = view === "settings";
  data = null; expanded.clear(); $("view").replaceChildren(); hideTip(); heading(); load(); scrollTo(0, 0);
}
const shown = () => new Date($("date").value + "T12:00:00");
const change = () => { if (!$("date").value) $("date").value = now(); expanded.clear(); heading(); load(); };
const move = (sign) => { const d = shown(); d.setDate(d.getDate() + sign * (view === "trends" ? span : 1)); $("date").value = iso(d) > now() ? now() : iso(d); change(); };
$("date").onchange = change;
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
$("today").onclick = () => { $("date").value = now(); change(); };
for (const b of $("range").children) b.onclick = () => { span = +b.dataset.days; change(); };
let typing;
$("search").oninput = () => { clearTimeout(typing); typing = setTimeout(() => load(true, true), 200); };
$("pause").onclick = async () => { await api("/api/pause", { paused: !(status && status.paused) }).catch(() => {}); loadStatus(); load(true); };
for (const n of document.querySelectorAll("[data-setting]")) n.onchange = async () => {
  try { await api("/api/settings", { [n.dataset.setting]: n.type === "checkbox" ? (n.checked ? "1" : "0") : n.value }); } catch { alert("That setting couldn't be saved."); }
  await loadStatus(); showSettings();
};
function importer(id, done, hint) {
  $(id).onchange = async () => {
    const f = $(id).files[0];
    if (!f) return;
    $(id + "-status").textContent = "Importing…";
    try { $(id + "-status").textContent = done(await api("/api/import-" + id, f)); }
    catch { $(id + "-status").textContent = "That file couldn't be read. " + hint; }
    $(id).value = "";
  };
}
importer("youtube", (r) => `Added ${r.added} ${r.added === 1 ? "video" : "videos"}.`, "Choose the JSON version of watch-history.");
importer("netflix", (r) => `Added ${r.added} ${r.added === 1 ? "title" : "titles"}.` + (r.known ? ` ${r.known} already here.` : "") +
  (r.blocked ? ` Left out ${r.blocked} from days you paused or deleted.` : ""), "Choose NetflixViewingHistory.csv.");
async function remove(what, body) {
  if (!confirm(`Permanently delete ${what}? This can't be undone.`)) return;
  try { await api("/api/delete", body); } catch { alert("Nothing was deleted. Try again."); }
}
$("delete-day").onclick = () => {
  const d = prompt("Which day should be deleted? (YYYY-MM-DD)", $("date").value);
  if (d == null) return;
  if (!/^\d{4}-\d\d-\d\d$/.test(d) || isNaN(new Date(d))) return alert("Enter the date like 2026-12-28.");
  remove(`everything recorded on ${new Date(d + "T12:00:00").toLocaleDateString([], { dateStyle: "full" })}`, { date: d });
};
$("delete-all").onclick = () => remove("all recorded activity", { all: true });

// Keep itself up to date: every 5 seconds, and at once when you come back, click or scroll.
function live(gap) {
  if (document.hidden || busy() || Date.now() - lastLoad < gap) return;
  if (view === "settings") lastLoad = Date.now();
  loadStatus();
  if ($("date").value === now() && !(view === "trends" && gap > 2000 && Date.now() - lastLoad < 30000)) load(true);
}
let today = now(), resizing;
setInterval(() => {
  if (now() !== today) { if ($("date").value === today) { $("date").value = now(); heading(); } today = now(); } // past midnight
  live(4000);
}, 5000);
addEventListener("pointerdown", () => { pressing = true; }, true);
for (const e of ["pointerup", "pointercancel", "blur"]) addEventListener(e, () => { pressing = false; }, true);
for (const e of ["click", "scroll", "focus", "visibilitychange"]) addEventListener(e, () => live(1500), { capture: true, passive: true });
addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(draw, 100); });
addEventListener("hashchange", go);
$("date").value = now();
loadStatus();
go();
