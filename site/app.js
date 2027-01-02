// csv-cli-bench results site. Plain JavaScript, Observable Plot and d3.
// All state lives in the URL (#/view/arg?machine=&size=&mode=&metric=), so every view
// can be linked to and every screenshot traced back to its scenario.
// Untrusted text (commands, tool output) is only ever set with textContent.

"use strict";

const $ = (sel) => document.querySelector(sel);
const view = $("#view");
const tip = $("#tooltip");

// ---- small DOM helper: h("td", {class: "num"}, "text", childNode) -------------
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.setAttribute("style", v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

// The same for SVG.
function svg(tag, attrs = {}, ...children) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== undefined && v !== null && v !== false) el.setAttribute(k, v);
  el.append(...children.filter((c) => c !== null && c !== undefined).map((c) => c instanceof Node ? c : document.createTextNode(String(c))));
  return el;
}

// Shows these parts as the page. replaceChildren itself would write a part that is left out as the text "null".
function show(...parts) {
  view.replaceChildren(...parts.flat(Infinity).filter((p) => p !== null && p !== undefined && p !== false));
}

// ---- formatting ---------------------------------------------------------------
// Three significant digits in the largest unit that keeps the number under 1000 (no "1.00e+3 ms").
function fmtUnits(v, units) {
  for (const [u, f] of units) {
    const t = (v / f).toPrecision(3);
    if (!t.includes("e") && +t < 1000) return `${t} ${u}`;
  }
  const [u, f] = units.at(-1);
  return `${(v / f).toPrecision(3)} ${u}`;
}
function fmtTime(s) {
  if (s === null || s === undefined || !isFinite(s)) return "";
  if (s >= 60) return `${(s / 60).toPrecision(3)} min`;
  return fmtUnits(s, [["µs", 1e-6], ["ms", 1e-3], ["s", 1]]);
}
function fmtBytes(b) {
  if (!isFinite(b)) return "";
  return fmtUnits(b, [["KiB", 1024], ["MiB", 1024 ** 2], ["GiB", 1024 ** 3], ["TiB", 1024 ** 4]]);
}
const fmtRows = (n) => n >= 1e6 ? `${n / 1e6}M` : n >= 1e3 ? `${n / 1e3}K` : `${n}`;
const fmtRatio = (r) => r < 10 ? r.toFixed(1) : r < 1000 ? r.toFixed(0) : d3.format(".2s")(r).replace("k", "K");
const narrow = () => matchMedia("(max-width: 720px)").matches;
// Ticks for a log axis, fewer as it spans more: 1-2-5 or 1-3-10 (of seconds, then of minutes), and powers of two for memory.
function logTicks(lo, hi, metric = state.metric) {
  const span = hi / lo * (narrow() ? 30 : 1), out = [];
  const within = (vs) => { const inside = vs.filter((v) => v >= lo && v <= hi); return inside.length > 1 ? inside : vs.filter((v) => v >= lo / 1.2 && v <= hi * 1.2); };
  if (metric === "rss") {
    const f = span < 30 ? 2 : span < 1000 ? 4 : 16;
    for (let v = 1024; v <= hi * 1.2; v *= f) out.push(v);
    return within(out);
  }
  const steps = span < 30 ? [1, 2, 5] : span < 1000 ? [1, 3] : [1];
  for (let e = -7; e <= 1; e++) for (const b of steps) out.push(b * 10 ** e);
  for (const e of [1, 10]) for (const b of steps) out.push(60 * b * e);
  return within(out.filter((v) => v < 60 || v % 60 === 0));
}
// "10 s" rather than "10.0 s".
const fmtTick = (fmt) => (v) => fmt(v).replace(/\.0+(?= )/, "");
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

const METRICS = {
  // label: as on the Metric buttons; term: the same in a sentence.
  wall: {key: "median", label: "Wall time", term: "wall time", fmt: fmtTime, ci: true},
  cpu: {key: "cpu", label: "CPU time", term: "CPU time", fmt: fmtTime, ci: false},
  rss: {key: "rss", label: "Peak memory", term: "peak memory", fmt: fmtBytes, ci: false},
};
const BAD = new Set(["wrong", "error", "timeout", "oom"]);

// ---- state ----------------------------------------------------------------------
// INDEX: the machines and their runs (data.json). D: the run of the chosen machine.
let INDEX, D, cellIndex, toolsById, tasksById, sizes, dataTasks;
const runs = new Map();  // file -> Promise of the run's data
const state = {view: "overview", arg: null, machine: null, size: null, mode: "multi", metric: "wall", kinds: null, complete: false, relSelected: false, dotLabels: true, hl: null, values: "rel"};

function readHash() {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
  const [v, arg] = (path || "overview").split("/");
  const q = new URLSearchParams(query || "");
  state.view = ["overview", "task", "tool", "correctness", "conclusions", "about"].includes(v) ? v : "overview";
  state.arg = arg ? decodeURIComponent(arg) : null;
  state.machine = INDEX.runs.some((r) => r.machine === q.get("machine")) ? q.get("machine") : INDEX.runs[0].machine;
  state.size = +(q.get("size") || 0);  // checked against the run's sizes once it is loaded
  state.mode = q.get("mode") === "single" ? "single" : "multi";
  state.metric = METRICS[q.get("metric")] ? q.get("metric") : "wall";
  state.values = q.get("values") === "abs" ? "abs" : "rel";
  state.complete = q.get("complete") === "1";
}
async function loadRun() {
  const entry = INDEX.runs.find((r) => r.machine === state.machine);
  if (!runs.has(entry.file)) runs.set(entry.file, fetch(entry.file, {cache: "no-cache"}).then((r) => r.json()));
  D = await runs.get(entry.file);
  D.tasks = INDEX.tasks;
  D.entry = entry;
  cellIndex = new Map(D.cells.map((c) => [key(c.tool, c.task, c.size, c.mode), c]));
  toolsById = new Map(D.tools.map((t) => [t.id, t]));
  tasksById = new Map(D.tasks.map((t) => [t.id, t]));
  sizes = [...new Set(D.cells.filter((c) => c.task !== "t00_one").map((c) => c.size))].sort((a, b) => a - b);
  dataTasks = D.tasks.filter((t) => t.id !== "t00_one");
  if (!sizes.includes(state.size)) state.size = sizes.includes(INDEX.default_size) ? INDEX.default_size : sizes.at(-1);
  if (state.kinds) state.kinds = new Set([...state.kinds].filter((k) => D.tools.some((t) => t.kind === k)));
  if (state.kinds && !state.kinds.size) state.kinds = null;
}
function link(v, arg, extra = {}) {
  const q = new URLSearchParams({machine: state.machine, size: state.size, mode: state.mode, metric: state.metric, ...extra});
  if (state.values === "abs") q.set("values", "abs");
  if (state.complete) q.set("complete", "1");
  return `#/${v}${arg ? "/" + encodeURIComponent(arg) : ""}?${q}`;
}
function go(v, arg) { location.hash = link(v, arg); }

// ---- data helpers -------------------------------------------------------------------
const key = (tool, task, size, mode) => `${tool}|${task}|${size}|${mode}`;
function cell(tool, task, size = state.size, mode = state.mode) {
  // t00 doesn't read data: it's measured once, at the smallest size.
  if (task === "t00_one") size = sizes[0];
  return cellIndex.get(key(tool, task, size, mode));
}
const value = (c) => c && c.status === "ok" ? c[METRICS[state.metric].key] : null;
// The tools "the fastest" is taken from: all of them, or (on the overview, with the toggle on)
// only the kinds selected there.
const relSelected = () => state.view === "overview" && state.relSelected && filtered();
const basePool = () => relSelected() ? shownTools() : D.tools;
// What a ratio is relative to, in the words of the chosen metric: "the lowest peak memory (of the selected tools)".
const lowestOf = () => `the lowest ${METRICS[state.metric].term}${relSelected() ? " of the selected tools" : ""}`;
const timesLowest = () => `times the lowest${relSelected() ? " of the selected tools" : ""}`;
function best(task, size = state.size, mode = state.mode) {
  const vs = basePool().map((t) => value(cell(t.id, task, size, mode))).filter((v) => v > 0);
  return vs.length ? Math.min(...vs) : null;
}
function ratio(c) {
  const v = value(c);
  if (!v) return null;
  return v / best(c.task, c.size, c.mode);
}
function toolScore(tool) {
  const rs = dataTasks.map((t) => ratio(cell(tool, t.id))).filter((r) => r);
  return rs.length ? {gm: Math.exp(d3.mean(rs, Math.log)), n: rs.length} : {gm: null, n: 0};
}
// No cell, but the tool has a command for the task: a run in progress hasn't measured it yet.
// Not measured yet: the tool has a command for the task, but this size hasn't reached it (run in progress).
// Not supported: no command at all. The two look different everywhere.
const pending = (tool, task, c) => !c && (toolsById.get(tool)?.tasks || []).includes(task);
// The cell at this size, or else (not measured yet) the one at the largest size that has it: for its command.
const anyCell = (tool, task, mode = state.mode) => cell(tool, task, state.size, mode)
  || [...sizes].reverse().map((z) => cell(tool, task, z, mode)).find(Boolean);
const NOT_YET = "not measured yet";
function coverage(tool) {
  let ok = 0, bad = 0, na = 0;
  for (const t of dataTasks) {
    const c = cell(tool, t.id);
    if (pending(tool, t.id, c)) continue;  // not counted yet
    if (!c || c.status === "unsupported") na++;
    else if (c.status === "ok") ok++;
    else bad++;  // wrong, error, timeout, oom, skipped
  }
  return {ok, bad, na};
}
function messyScore(tool) {
  const rows = D.messy.filter((m) => m.tool === tool);
  const quirks = d3.group(rows, (m) => m.quirk);
  let pass = 0;
  for (const [, v] of quirks) if (!v.some((m) => BAD.has(m.status)) && v.some((m) => m.status === "ok")) pass++;
  return {pass, total: quirks.size};
}
function ranked(tools) {
  return [...tools].sort((a, b) => (toolScore(a.id).gm ?? Infinity) - (toolScore(b.id).gm ?? Infinity));
}
// The overview's filters: kinds of tools, and only the tools that solve every task at this size and thread setting.
const filtered = () => !!state.kinds || state.complete;
const solvesAll = (tool) => coverage(tool).ok === dataTasks.length;
const shownTools = () => D.tools.filter((t) => (!state.kinds || state.kinds.has(t.kind)) && (!state.complete || solvesAll(t.id)));

// ---- color ---------------------------------------------------------------------------
function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
const rampStops = () => css("--ramp").split(",").map((s) => s.trim());
function heatColor(r, hi) {
  return d3.piecewise(d3.interpolateRgb, rampStops())(Math.max(0, Math.min(1, Math.log(r) / Math.log(hi))));
}
// Dark or light text, whichever stands out more against the cell.
function inkOn(bg) {
  const lum = (x) => { const c = d3.rgb(x), f = (v) => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); };
  const l = lum(bg), contrast = (x) => (Math.max(l, lum(x)) + 0.05) / (Math.min(l, lum(x)) + 0.05);
  return contrast("#fbf7ec") > contrast("#1f1b16") ? "#fbf7ec" : "#1f1b16";
}

// ---- interface: how a cell talks to its tool ------------------------------------------------
// A cell runs another engine than the tool's own commands (qsv's sqlp, csvkit's csvsql, ...).
const otherEngine = (c) => !!(c && c.interface && toolsById.get(c.tool)?.interface && c.interface !== toolsById.get(c.tool).interface);
// Whether a tool's cells in this run use its SQL subcommand at all (not only whether it has one).
const usesSql = (t) => !!t.sql && D.cells.some((c) => c.tool === t.id && c.command && otherEngine(c));
const toolInterface = (t) => usesSql(t) ? `${t.interface}, and SQL (${t.sql.engine}) through ${t.sql.command.split(" ").filter((w) => !w.startsWith("-")).slice(0, 2).join(" ")}` : t.interface;

// ---- tooltip ---------------------------------------------------------------------------
function showTip(evt, nodes, left = false) {  // left: of the pointer, where there is room
  tip.replaceChildren(...nodes);
  tip.hidden = false;
  const pad = 14, r = tip.getBoundingClientRect();
  let x = evt.clientX + pad, y = evt.clientY + pad;
  if (x + r.width > innerWidth || (left && evt.clientX - r.width - pad > 0)) x = evt.clientX - r.width - pad;
  if (y + r.height > innerHeight) y = evt.clientY - r.height - pad;
  tip.style.left = `${x}px`; tip.style.top = `${y}px`;
}
const hideTip = () => { tip.hidden = true; };

// ---- text computed from the results --------------------------------------------------------
// Computed by report/text.py, with links as {tool}, {task} or {view, text}.
const richText = (parts) => parts.map((p) => typeof p === "string" ? p
  : p.tool ? h("a", {href: link("tool", p.tool)}, toolsById.get(p.tool)?.label ?? p.tool)
  : p.task ? h("a", {href: link("task", p.task)}, tasksById.get(p.task)?.short ?? p.task)
  : h("a", {href: link(p.view)}, p.text));

// ---- why a cell failed ------------------------------------------------------------------
// What is behind the wrong answers and errors, from the tools' notes. The rest (out of memory, too slow) explains itself.
const SQ_JOIN = "sq looks for a table (data_2) that doesn't exist when it joins two CSV sources: a bug in this version";
const CAUSES = {
  "datafusion|t02_head": "returned 10 rows, but not the first 10 of the file: with several threads it reads a large file in parallel, and LIMIT without ORDER BY takes whichever rows come first (SQL allows that)",
  "frawk|t20_na_fill": "assigning to a field doesn't change the record in CSV mode, so the missing values stay empty: a bug in frawk",
  "frawk|t28_rename": "changing the record doesn't work in CSV mode, so the columns keep their old names: a bug in frawk",
  "sq|t16_join_small": SQ_JOIN,
  "sq|t17_join_large": SQ_JOIN,
  "csvtk|t17_join_large": "returned no rows: most likely the join ran out of memory, which its pipe hides",
};
const projected = (c) => c.status === "skipped" && /^projected/.test(c.detail || "");
// A size is skipped after a failure at a smaller one, which can itself be skipped: follow them to the failure.
function rootFailure(c) {
  for (let i = 0; i < 20 && c.status === "skipped" && !projected(c); i++) {
    const n = +(/ at (\d+) rows$/.exec(c.detail || "")?.[1] ?? 0);
    const next = cellIndex.get(key(c.tool, c.task, n, c.mode)) || cellIndex.get(key(c.tool, c.task, n, "multi"));
    if (!next || next === c || next.status === "ok") break;
    c = next;
  }
  return c;
}
function whyFailed(c) {
  const f = rootFailure(c), limit = `${D.meta.timeout} s`;
  const why = projected(f) ? `not run: it would take more than ${limit}, judging by a smaller size`
    : f.status === "oom" ? `ran out of memory${D.meta.memory_limit > 0 ? ` (the limit is ${fmtBytes(+D.meta.memory_limit)})` : ""}`
    : f.status === "timeout" ? `took more than ${limit}, the time limit`
    : f.status === "skipped" ? `skipped: ${f.detail}`
    : CAUSES[`${f.tool}|${f.task}`] || `${f.status === "wrong" ? "wrong answer" : f.status}${f.detail ? `: ${f.detail.slice(0, 200)}` : ""}`;
  return why + (f.size < c.size && !projected(f) ? `. Failed at ${fmtRows(f.size)} rows, so not run at larger sizes` : "");
}
// Why a tool has no command for a task, from the tools' notes and PLAN.md: the first entry that matches counts.
const AWKS = ["mawk", "bwk-awk", "goawk", "frawk", "busybox-awk"], UNIX = ["coreutils", "gnu-coreutils"];
const UNSUPPORTED = [
  [["zsv"], null, "zsv's own commands only count rows and select rows and columns. For the rest it passes the data to SQLite, which is a separate entry: zsv sql"],
  [["zsv-sql"], ["t07_filter_regex"], "SQLite has no regular expressions of its own, and zsv adds none"],
  [["sq"], ["t07_filter_regex"], "sq's query language has no regular expressions, and neither has the SQLite underneath"],
  [["sq"], ["t22_anti_join"], "it needs a join of two CSV sources, which fails in this version (a bug in sq)"],
  [AWKS, null, "standard AWK can't sort, and this task needs it (GNU Awk can)"],
  [UNIX, null, "it takes calculating with numbers or comparing them, which head, cut, grep, sort, join and the like don't do"],
  [["xsv"], ["t05_filter_num", "t08_derive", "t12_agg", "t13_groupby_low", "t14_groupby_high", "t20_na_fill", "t23_case", "t24_domain", "t30_year"],
    "xsv has no expressions: no numeric filters, computed columns or aggregates per group"],
  [["datamash"], ["t05_filter_num", "t06_filter_str", "t07_filter_regex", "t19_na_filter"], "datamash can't filter rows"],
  [["datamash"], ["t09_sort_num", "t10_sort_multi", "t11_topn"], "datamash has no numeric or descending sort"],
  [["datamash"], ["t16_join_small", "t17_join_large", "t22_anti_join"], "datamash can't join files"],
  [["datamash"], ["t18_na_count", "t21_na_mean"], "datamash doesn't treat an empty field as a missing value"],
  [["datamash"], ["t15_distinct"], "datamash can't leave out the extra result column"],
  [["xan"], ["t10_sort_multi"], "two sorts in a row work, but xan doesn't document that its sort is stable"],
  [["xan"], ["t31_rank"], "xan's ranks either break ties or leave no gaps; this task needs ties to share a rank, with gaps after them"],
];
const whyUnsupported = (tool, task) => UNSUPPORTED.find(([tools, tasks]) => tools.includes(tool) && (!tasks || tasks.includes(task)))?.[2]
  || "no command for it found in the tool's documentation. If you know one, please open an issue on GitHub";
const sentence = (s) => /^(sq|zsv|xsv|xan|datamash)\b/.test(s) ? s : s[0].toUpperCase() + s.slice(1);
// "✗ n" (not solved) and "– n" (not supported): hover, focus or tap for the tasks behind it, grouped by reason.
function reasonPill(tool, kind, tasks, why, attrs = {}) {
  const [sign, cls, what] = kind === "bad" ? ["✗", "bad", "not solved"] : ["–", "na", "not supported"];
  const pill = h("span", {class: `status ${cls} why`, tabindex: 0, "aria-describedby": "tooltip", ...attrs}, `${sign} ${tasks.length}`);
  const nodes = () => [
    h("div", {class: "k"}, `${toolsById.get(tool).label} · ${plural(tasks.length, "task")} ${what}${kind === "bad" ? ` at ${fmtRows(state.size)} rows` : ""}`),
    ...[...d3.group(tasks, why)].map(([reason, ks]) => h("div", {class: "reason"},
      h("div", {}, `${sentence(reason)}.`), h("div", {class: "k"}, ks.map((k) => tasksById.get(k).short).join(" · "))))];
  pill.addEventListener("mousemove", (e) => showTip(e, nodes()));
  pill.addEventListener("mouseleave", hideTip);
  pill.addEventListener("focus", () => { const b = pill.getBoundingClientRect(); showTip({clientX: b.left, clientY: b.bottom - 8}, nodes()); });
  pill.addEventListener("blur", hideTip);
  return pill;
}
const failPill = (tool, cells, attrs) => reasonPill(tool, "bad", cells.map((c) => c.task), (k) => whyFailed(cell(tool, k)), attrs);
const unsupportedPill = (tool, tasks, attrs) => reasonPill(tool, "na", tasks, (k) => whyUnsupported(tool, k), attrs);
const unsupportedTasks = (tool) => dataTasks.map((k) => k.id).filter((k) => {
  const c = cell(tool, k);
  return !pending(tool, k, c) && (!c || c.status === "unsupported");
});
const failedCells = (tool) => dataTasks.map((k) => cell(tool, k.id)).filter((c) => c && c.status !== "ok" && c.status !== "unsupported");
// How much of a cell's time is startup: the time the tool takes to return the value 1. An
// estimate, since a tool can do more (or less) before it starts on a file, so no exact share near 100%.
function startupText(c) {
  if (state.metric === "rss" || c.task === "t00_one") return null;
  if (toolsById.get(c.tool).kind === "Unix tools") return null;  // pipelines of other programs than the one that returns 1
  const s = value(cell(c.tool, "t00_one", c.size, c.mode)), v = value(c);
  if (!s || !v) return null;
  // Some tools use another (sub)command for the value 1 than for this task, such as csvkit's csvsql
  // against csvcut. If the task on the smallest file is clearly faster, that isn't this command's startup.
  if (value(cell(c.tool, c.task, sizes[0], c.mode)) < 0.85 * s) return null;
  const fmt = METRICS[state.metric].fmt, share = s / v;
  if (share >= 0.9) return `Almost all startup (returning the value 1 takes ${fmt(s)})`;
  return `Of which startup: about ${fmt(s)} (${share < 0.01 ? "less than 1" : Math.round(100 * share)}%)`;
}
function cellTip(c) {
  const t = toolsById.get(c.tool), k = tasksById.get(c.task);
  const nodes = [h("div", {class: "k"}, `${t.label} · ${k.short} · ${fmtRows(c.size)} rows`)];
  if (c.status === "ok") {
    const m = METRICS[state.metric];
    nodes.push(h("div", {class: "v"}, m.fmt(value(c)), " ", h("span", {class: "k"}, `${fmtRatio(ratio(c))}× ${lowestOf()}`)));
    if (m.ci) nodes.push(h("div", {class: "k"}, `95% CI ${fmtTime(c.ci_lo)} – ${fmtTime(c.ci_hi)}${c.ci_exact ? "" : " (range: too few runs)"} · ${plural(c.n, "run")}`));
    const st = startupText(c);
    if (st) nodes.push(h("div", {class: "k"}, st));
    if (c.in_file_order === false) nodes.push(h("div", {class: "k"}, "Rows not in file order (allowed for this task)"));
  } else {
    nodes.push(h("div", {class: "v"}, c.status), h("div", {}, `${whyFailed(c)}.`), c.detail ? h("div", {class: "k"}, c.detail.slice(0, 300)) : null);
  }
  if (c.interface) nodes.push(h("div", {class: "k"}, `Interface: ${c.interface}${otherEngine(c) ? " (not the tool's own commands)" : ""}`));
  if (c.command) nodes.push(h("code", {}, c.command));
  return nodes;
}

// ---- the machine -------------------------------------------------------------------------
const shortCpu = (s) => (s || "unknown CPU").replace(/\((R|TM|tm|r)\)|\bCPU\b|\bProcessor\b|@.*$|\d+-Core/g, "").replace(/\s+/g, " ").trim();
const osName = (mc) => {
  const host = (mc.os?.host || "").replace(/\s*\(.*\)$/, ""), v = mc.os?.virtualization;
  return v && v !== "none" ? (host ? `${host} in ${v}` : v) : host || "unknown OS";
};
function coreText(mc) {
  const kinds = mc.cpu?.core_types || [];
  const parts = kinds.length > 1 ? kinds.map((k) => `${k.cores ?? k.threads} ${k.type === "performance" ? "P" : k.type === "efficiency" ? "E" : k.type}`) : [];
  const n = mc.cpu?.threads;
  return [parts.length ? `${parts.join(" + ")} cores` : null, n ? plural(n, "thread") : null].filter(Boolean).join(", ");
}
function machineSummary(mc) {
  const mem = mc.memory?.host_total_bytes || mc.memory?.total_bytes;
  const ct = coreText(mc);
  return `${shortCpu(mc.cpu?.host_model || mc.cpu?.model)}${ct ? ` (${ct})` : ""}${mem ? `, ${fmtBytes(mem)}` : ""} · ${osName(mc)}`;
}
// CPU of a core list like "0-15,32" -> does it contain cpu?
const inCpus = (list, cpu) => (list || "").split(",").some((p) => {
  const [a, b] = p.split("-").map(Number);
  return b === undefined ? a === cpu : cpu >= a && cpu <= b;
});
function machineCard(mc, meta) {
  const cpu = mc.cpu || {}, mem = mc.memory || {}, os = mc.os || {}, st = mc.settings || {}, sys = mc.system || {}, sto = mc.storage || {};
  const list = (xs) => (xs || []).filter(Boolean).join(", ");
  const rows = [
    ["Machine", mc.label],
    ["System", list([sys.sys_vendor, sys.product_name, sys.host_model && sys.host_model !== sys.product_name ? `host ${sys.host_model}` : null])],
    ["Board", list([sys.board_vendor, sys.board_name])],
    ["Firmware", list([sys.bios_vendor, sys.bios_version, sys.bios_date])],
    ["CPU", list([cpu.host_model && cpu.host_model !== cpu.model ? `${cpu.host_model} (host)` : null, cpu.model, cpu.architecture])],
    ["Cores", (cpu.core_types || []).length ? h("ul", {class: "plain"}, cpu.core_types.map((k) => h("li", {},
      `${k.type}: ${k.cores ? `${plural(k.cores, "core")}, ` : ""}${plural(k.threads, "thread")}${k.max_mhz ? `, up to ${k.max_mhz} MHz` : ""} (CPUs ${k.cpus})`)))
      : coreText(mc)],
    ["Caches", list(Object.entries(cpu.caches || {}).map(([k, v]) => `${k} ${v}`))],
    ["CPU flags", list(cpu.flags)], ["Microcode", cpu.microcode],
    ["Memory", list([mem.total_bytes ? `${fmtBytes(mem.total_bytes)}${mem.host_total_bytes && mem.host_total_bytes !== mem.total_bytes ? " visible to Linux" : ""}` : null,
      mem.host_total_bytes && mem.host_total_bytes !== mem.total_bytes ? `${fmtBytes(mem.host_total_bytes)} in the host` : null,
      mem.swap_bytes !== undefined && mem.swap_bytes !== null ? `swap ${fmtBytes(mem.swap_bytes) || "0"}` : null,
      mem.numa_nodes ? plural(mem.numa_nodes, "NUMA node") : null])],
    ["Operating system", os.host], ["Kernel", list([os.kernel, os.kernel_version])],
    ["Virtualization", os.virtualization],
    ["Container", os.container ? list([os.container.runtime, os.container.image_os, os.container.glibc ? `glibc ${os.container.glibc}` : null]) : null],
    ["Frequency", list([st.scaling_driver, (st.governors || []).length ? `governor ${st.governors.join("/")}` : null,
      (st.energy_performance_preference || []).length ? `EPP ${st.energy_performance_preference.join("/")}` : null,
      st.turbo ? `turbo ${st.turbo}` : null])],
    ["SMT", st.smt], ["Transparent huge pages", mem.transparent_hugepages],
    ["Kernel command line", st.kernel_cmdline ? h("code", {}, st.kernel_cmdline) : null],
    ["Data on", list([sto.fstype, ...(sto.device?.layers || []), sto.device?.model,
      sto.device?.size_bytes ? fmtBytes(sto.device.size_bytes) : null, sto.device ? (sto.device.rotational ? "rotational" : "solid state") : null])],
    ["One thread = CPU", meta.pinned_cpu === undefined || meta.pinned_cpu === null ? null :
      `${meta.pinned_cpu}${(cpu.core_types || []).length > 1 ? `, a ${(cpu.core_types.find((k) => inCpus(k.cpus, meta.pinned_cpu)) || {}).type || "?"} core` : ""}`],
  ].filter(([, v]) => v !== null && v !== undefined && v !== "");
  const vulns = Object.entries(mc.vulnerabilities || {});
  return h("div", {class: "card"}, h("h2", {}, "Machine"),
    mc.partial ? h("p", {class: "muted"}, "Recorded before runs saved a full machine description: only what the run's environment file has.") : null,
    h("dl", {class: "meta"}, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    vulns.length ? h("details", {}, h("summary", {}, "CPU vulnerability mitigations"),
      h("dl", {class: "meta"}, vulns.flatMap(([k, v]) => [h("dt", {}, k.replaceAll("_", " ")), h("dd", {}, v)]))) : null,
    mc.raw?.lscpu ? h("details", {}, h("summary", {}, "lscpu"), h("pre", {class: "sql"}, mc.raw.lscpu)) : null,
    mc.raw?.lscpu_extended ? h("details", {}, h("summary", {}, "lscpu --extended"), h("pre", {class: "sql"}, mc.raw.lscpu_extended)) : null,
    mc.partial ? null : h("p", {}, meta.run_in_repo ? h("a", {href: `${meta.repo}/blob/main/${meta.run}/machine.json`}, "machine.json") : "machine.json",
      h("span", {class: "muted"}, ", as the run recorded it. Machine ID "), h("code", {}, mc.id)));
}

// The scenario bar sticks under the header; it gets a shadow once it does.
function stickyScenario() {
  const top = $(".top"), bar = $(".scenario");
  const setTop = () => document.documentElement.style.setProperty("--top-h", `${top.offsetHeight}px`);
  new ResizeObserver(setTop).observe(top);
  setTop();
  let queued = false;
  addEventListener("scroll", () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { bar.classList.toggle("stuck", bar.getBoundingClientRect().top <= top.offsetHeight + 0.5); queued = false; });
  }, {passive: true});
}

// ---- scenario bar ----------------------------------------------------------------------
// The filters that make no difference on the page in view: greyed out. They keep their value for the other pages.
function unusedFilters() {
  if (state.view === "conclusions" || state.view === "about") return ["size", "mode", "metric"];
  if (state.view === "correctness") return ["metric"];
  return state.view === "task" && state.arg === "t00_one" ? ["size"] : [];  // Return 1 reads no data
}

function renderScenario() {
  const msel = $("#machine"), sel = $("#size");
  if (!msel.options.length) {
    for (const r of INDEX.runs) msel.append(h("option", {value: r.machine}, r.label));
    msel.append(h("option", {value: "add"}, "Add your own timings…"));
    msel.addEventListener("change", () => {
      if (msel.value !== "add") { state.machine = msel.value; location.hash = link(state.view, state.arg); return; }
      msel.value = state.machine;  // not a machine, but the way to the instructions
      if (state.view === "about" && state.arg === "reproduce") toCard();
      else location.hash = link("about", "reproduce");
    });
    sel.addEventListener("change", () => { state.size = +sel.value; location.hash = link(state.view, state.arg); });
    for (const name of ["mode", "metric"]) {
      document.querySelectorAll(`input[name=${name}]`).forEach((el) =>
        el.addEventListener("change", () => { state[name] = el.value; location.hash = link(state.view, state.arg); }));
    }
  }
  if (sel.dataset.run !== D.entry.file) {  // the sizes of this machine's run
    sel.replaceChildren(...sizes.map((s) => h("option", {value: s}, fmtRows(s))));
    sel.dataset.run = D.entry.file;
  }
  msel.value = state.machine;
  sel.value = state.size;
  const unused = unusedFilters();
  for (const id of ["size", "mode", "metric"]) {
    const el = $(`#${id}`), off = unused.includes(id);
    el.disabled = off;
    (el.closest("label") ?? el).title = off ? "Makes no difference on this page" : "";
  }
  document.querySelector(`input[name=mode][value=${state.mode}]`).checked = true;
  document.querySelector(`input[name=metric][value=${state.metric}]`).checked = true;
  $("#download").href = D.entry.file;
  $("#download-results").href = D.entry.results_csv;
  $("#download-runs").href = D.entry.runs_csv;
  const planned = D.meta.sizes_planned || [];
  const todo = planned.filter((z) => !sizes.includes(z));
  // Sizes some tools have reached and others not yet: cells with a command but no result.
  const partial = sizes.map((z) => ({z, n: D.tools.reduce((n, t) => n + dataTasks.filter((k) =>
    (t.tasks || []).includes(k.id) && !cell(t.id, k.id, z, "multi")).length, 0)})).filter((x) => x.n);
  const busy = todo.length || partial.length;
  // Only while a run is in progress: what is not measured yet.
  $("#banner").hidden = !busy;
  $("#banner").replaceChildren(...(busy ? [h("strong", {}, "A run in progress. "),
    partial.length ? `Not measured yet: ${partial.map((x) => `${x.n} cells at ${fmtRows(x.z)} rows`).join(", ")} (shown as …). ` : "",
    todo.length ? `${todo.map(fmtRows).join(", ")} rows are still to come. ` : "",
    "Please don't quote these numbers as final."] : []));
  document.querySelectorAll(".top nav a").forEach((a) => {
    a.classList.toggle("active", a.dataset.view === state.view);
    a.href = link(a.dataset.view);
  });
}

// ---- graphics --------------------------------------------------------------------------------
// The ranking's distributions, all on one log scale from 1x to 1,000x: a thin line per task, a dot for the geometric mean.
const STRIP = {w: 215, h: 18, max: 1000};
const stripX = (r) => 5 + (STRIP.w - 17) * Math.log(Math.min(r, STRIP.max)) / Math.log(STRIP.max);
const stripGuides = (y1, y2) => [1, 10, 100, 1000].map((v) => svg("line", {class: "guide", x1: stripX(v), x2: stripX(v), y1, y2}));
function stripAxis() {
  return svg("svg", {class: "strip", width: STRIP.w, height: 20, "aria-hidden": "true"}, ...stripGuides(16, 20),
    ...[1, 10, 100, 1000].map((v) => svg("text", {x: stripX(v), y: 12, "text-anchor": "middle"}, `${v === 1000 ? "1K" : v}×`)));
}
function strip(tool, mean) {
  const marks = dataTasks.map((k) => cell(tool, k.id)).map((c) => ({c, r: ratio(c)})).filter((d) => d.r)
    .map((d) => ({...d, x: stripX(d.r) + (d.r > STRIP.max ? 9 : 0)}));
  for (const d of marks) d.el = d.r > STRIP.max
    ? svg("path", {class: "task over", d: `M${d.x - 2},${STRIP.h / 2 - 3.5}l5,3.5l-5,3.5z`})
    : svg("line", {class: "task", x1: d.x, x2: d.x, y1: 3.5, y2: STRIP.h - 3.5});
  const el = svg("svg", {class: "strip", width: STRIP.w, height: STRIP.h, role: "img",
    "aria-label": `${fmtRatio(mean)} times the lowest on average; per task from ${fmtRatio(d3.min(marks, (d) => d.r))} to ${fmtRatio(d3.max(marks, (d) => d.r))} times`},
    svg("rect", {width: STRIP.w, height: STRIP.h, fill: "transparent"}), ...stripGuides(-6, STRIP.h + 12),
    ...marks.map((d) => d.el), svg("circle", {class: "mean", cx: stripX(mean), cy: STRIP.h / 2, r: 4.5}));
  const near = (e) => { const x = e.clientX - el.getBoundingClientRect().left; return d3.least(marks, (d) => Math.abs(d.x - x)); };
  const clear = () => marks.forEach((d) => d.el.classList.remove("on"));
  el.addEventListener("mousemove", (e) => { const d = near(e); clear(); d.el.classList.add("on"); showTip(e, cellTip(d.c)); });
  el.addEventListener("mouseleave", () => { clear(); hideTip(); });
  return el;
}
// One mark per task, in the order of the heatmap: solved, failed (red, taller) or not supported (low).
function solvedMarks(tool, label) {
  return svg("svg", {class: "solved", width: 4 * dataTasks.length, height: 13, role: "img", "aria-label": label}, svg("title", {}, label),
    ...dataTasks.map((k, i) => {
      const c = cell(tool, k.id);
      if (pending(tool, k.id, c)) return null;
      const [cls, top] = !c || c.status === "unsupported" ? ["na", 9] : c.status === "ok" ? ["ok", 3] : ["bad", 0];
      return svg("rect", {class: cls, x: 4 * i, y: top, width: 2.6, height: 11 - top});
    }));
}
// Axes with a label at every tick: on a log scale, Plot's own tickFormat leaves out those at 60 s.
const ticksX = (ticks, fmt) => Plot.axisX(ticks, {text: (d) => fmt(d), tickSize: 4, label: null});
const ticksY = (ticks, fmt) => Plot.axisY(ticks, {text: (d) => fmt(d), tickSize: 4, label: null});
// An axis line that covers only the data, so that its ends say what the smallest and largest value are.
const rangeLine = (lo, hi) => (index, {x}, values, {height, marginBottom}) =>
  svg("line", {x1: x(lo), x2: x(hi), y1: height - marginBottom, y2: height - marginBottom, stroke: css("--text-2")});
// Names to the right of the lines, moved apart where they would overlap. A click highlights the tool. The name of a
// line that stops earlier (its tool failed at the next size) is where the line was heading, with a dotted line to it.
// `names` gets the elements of every tool, for pickLine.
const endLabels = (lines, hl, pick, names) => (index, {x, y}, values, {width, height, marginTop, marginRight, marginBottom}) => {
  const right = width - marginRight, gap = 12.5;
  const ds = lines.map((ps) => {
    const d = ps.at(-1), before = ps.at(-2), x0 = x(d.size), yEnd = y(d.v), early = x0 < right - 1;
    const slope = early && before ? (yEnd - y(before.v)) / (x0 - x(before.size)) : 0;
    return {...d, x0, yEnd, early, y0: Math.max(marginTop - 44, yEnd + slope * (right - x0))};
  }).sort((a, b) => a.y0 - b.y0);
  // Names that would overlap form a block, placed around the middle of where its lines end.
  const blocks = [];
  ds.forEach((d, i) => {
    let b = {sum: d.y0 - i * gap, n: 1};
    while (blocks.length && blocks.at(-1).sum / blocks.at(-1).n > b.sum / b.n) { const a = blocks.pop(); b = {sum: a.sum + b.sum, n: a.n + b.n}; }
    blocks.push(b);
  });
  blocks.flatMap((b) => Array(b.n).fill(b.sum / b.n)).forEach((at, i) => { ds[i].y = at + i * gap; });
  ds.forEach((d, i) => { d.y = Math.max(d.y, i ? ds[i - 1].y + gap : marginTop - 44); });
  for (let i = ds.length - 1, max = height - marginBottom + 8; i >= 0; i--) { ds[i].y = Math.min(ds[i].y, max); max = ds[i].y - gap; }
  return svg("g", {}, ...ds.flatMap((d) => {
    const on = d.tool === hl, ink = css(on ? "--text" : "--text-2");
    const text = svg("text", {x: right + 24, y: d.y, dy: ".32em", "text-anchor": "start", "font-size": 13, fill: ink, "font-weight": on ? 700 : 400, style: "cursor:pointer"}, d.label);
    text.addEventListener("click", () => pick(d.tool));
    const leader = svg("path", {d: `M${d.x0 + 5},${d.yEnd}L${right + 20},${d.y}`, stroke: css(on ? "--text" : d.early ? "--faint" : "--rule"),
      "stroke-dasharray": d.early ? "1.5,3" : "none", fill: "none"});
    names.set(d.tool, {text, leader});
    return [leader, text];
  }));
};
// The line nearest to the pointer: darker, as is its name, with the value at the nearest size. A click highlights its tool.
// The pointer on a name does the same for its line.
const pickLine = (lines, pick, tip, names) => (index, {x, y}, values, {width, height, marginTop, marginRight, marginBottom, marginLeft}) => {
  const ls = lines.map((ps) => ps.map((d) => ({d, px: x(d.size), py: y(d.v)})));
  const toSegment = (mx, my, a, b) => {
    const dx = b.px - a.px, dy = b.py - a.py, t = Math.max(0, Math.min(1, ((mx - a.px) * dx + (my - a.py) * dy) / (dx * dx + dy * dy || 1)));
    return Math.hypot(mx - a.px - t * dx, my - a.py - t * dy);
  };
  const nearest = (e) => {
    const [mx, my] = d3.pointer(e, area);
    const [best] = ls.map((l) => ({l, r: d3.min(l, (p, i) => toSegment(mx, my, l[Math.max(0, i - 1)], p))})).sort((a, b) => a.r - b.r);
    return best.r <= 14 ? {tool: best.l[0].d.tool, line: best.l, point: d3.least(best.l, (p) => Math.abs(p.px - mx)).d} : null;
  };
  const hover = svg("path", {fill: "none", stroke: css("--text"), "stroke-width": 1.5, "pointer-events": "none"});
  const area = svg("rect", {x: marginLeft - 10, y: marginTop - 10, width: width - marginLeft - marginRight + 20,
    height: height - marginTop - marginBottom + 10, fill: "none", "pointer-events": "all", class: "pick"});
  const ink = {stroke: css("--text"), fill: css("--text"), fontWeight: 700};
  let lit = null;
  const light = (line) => {
    const tool = line?.[0].d.tool ?? null;
    if (tool === lit) return;
    const set = (id, on) => {
      const {text, leader} = names.get(id);
      Object.assign(text.style, {fill: on ? ink.fill : "", fontWeight: on ? ink.fontWeight : ""});
      leader.style.stroke = on ? ink.stroke : "";
    };
    if (lit) set(lit, false);
    if (tool) set(tool, true);
    lit = tool;
    if (line) hover.setAttribute("d", `M${line.map((p) => `${p.px},${p.py}`).join("L")}`);
    else hover.removeAttribute("d");
  };
  for (const l of ls) {
    const {text} = names.get(l[0].d.tool);
    text.addEventListener("mouseenter", () => light(l));
    text.addEventListener("mouseleave", () => light(null));
  }
  const leave = () => { light(null); area.style.cursor = ""; hideTip(); };
  area.addEventListener("mousemove", (e) => {
    const n = nearest(e);
    if (!n) return leave();
    light(n.line);
    area.style.cursor = "pointer";
    showTip(e, tip(n.point), true);  // the names are on the right
  });
  area.addEventListener("mouseleave", leave);
  area.addEventListener("click", (e) => { const n = nearest(e); if (n) pick(n.tool); });
  return svg("g", {}, hover, area);
};
// The width for a chart: that of the page, without the column of margin notes.
function figureWidth(max) {
  const w = view.clientWidth - 2 * parseFloat(getComputedStyle(view).paddingLeft);
  return Math.min(max, matchMedia("(min-width: 1100px)").matches ? w - 21 * 16 : w);
}

// ---- views -----------------------------------------------------------------------------------
// Filtering makes the ranking shorter or longer: when the heatmap is what the reader looks at, keep it in place.
function refilter() {
  const top = () => $("#heatmap")?.getBoundingClientRect().top;
  const before = top();
  render();
  const after = top();
  if (before < innerHeight / 2 && after !== undefined) scrollBy(0, after - before);
}
function viewOverview() {
  const m = METRICS[state.metric];
  const tools = ranked(shownTools());
  const kinds = [...new Set(D.tools.map((t) => t.kind))];
  const chips = h("div", {class: "chips", role: "group", "aria-label": "Kinds of tools"},
    h("button", {"aria-pressed": String(!state.kinds), onclick: () => { state.kinds = null; refilter(); }}, "All tools"),
    kinds.map((k) => h("button", {
      "aria-pressed": String(!!state.kinds && state.kinds.has(k)),
      onclick: () => {
        state.kinds = state.kinds || new Set();
        state.kinds.has(k) ? state.kinds.delete(k) : state.kinds.add(k);
        if (!state.kinds.size) state.kinds = null;
        refilter();
      }}, k)),
    h("label", {class: "toggle", title: `At ${fmtRows(state.size)} rows, ${state.mode === "multi" ? "default threads" : "one thread. Single-threaded tools are only timed with default threads, so they don't count here"}`},
      h("input", {type: "checkbox", checked: state.complete,
        onchange: (e) => { state.complete = e.target.checked; history.replaceState(null, "", link(state.view, state.arg)); refilter(); }}),
      ` Only tools that solve all ${dataTasks.length} tasks (${D.tools.filter((t) => solvesAll(t.id)).length})`),
    h("label", {class: "toggle", title: filtered() ? "" : "Select one or more kinds, or only the tools that solve all tasks, first"},
      h("input", {type: "checkbox", checked: state.relSelected, disabled: !filtered(),
        onchange: (e) => { state.relSelected = e.target.checked; refilter(); }}),
      " Compare with the lowest of the selected tools"));

  // Leaderboard
  let sortKey = "score", asc = true;
  const table = h("table", {class: "data"});
  const cols = [
    {id: "rank", label: "#", num: true},
    {id: "tool", label: "Tool", sort: (t) => t.label},
    {id: "kind", label: "Kind", sort: (t) => t.kind},
    {id: "interface", label: "Interface", sort: (t) => toolInterface(t)},
    {id: "score", label: `${METRICS[state.metric].label}, ${timesLowest()}`, axis: true, sort: (t) => toolScore(t.id).gm ?? Infinity},
    {id: "solved", label: "Tasks solved", sort: (t) => -coverage(t.id).ok},
    {id: "startup", label: "Startup", num: true, sort: (t) => value(cell(t.id, "t00_one", sizes[0], "multi")) ?? Infinity},
    {id: "messy", label: "Messy CSV", num: true, sort: (t) => -messyScore(t.id).pass},
    {id: "version", label: "Version", sort: (t) => t.version},
  ];
  function fill() {
    const col = cols.find((c) => c.id === sortKey);
    const rows = sortKey === "score" || !col.sort ? tools : [...tools].sort((a, b) => d3.ascending(col.sort(a), col.sort(b)));
    if (!asc) rows.reverse();
    const head = h("tr", {}, cols.map((c) => h("th", {
      class: [c.num ? "num" : "", c.sort ? "sortable" : "", c.id === sortKey ? "sorted" : "", c.id === sortKey && !asc ? "asc" : ""].join(" "),
      onclick: c.sort ? () => { asc = sortKey === c.id ? !asc : true; sortKey = c.id; fill(); } : null,
      "data-col": c.id, scope: "col"}, h("span", {class: "name"}, c.label), c.axis ? h("div", {class: "barcell"}, h("span", {class: "x"}), stripAxis()) : null)));
    const body = rows.map((t, i) => {
      const s = toolScore(t.id), cov = coverage(t.id), ms = messyScore(t.id);
      const st = cell(t.id, "t00_one", sizes[0], "multi");
      return h("tr", {},
        h("td", {class: "num muted"}, i + 1),
        h("td", {}, h("a", {href: link("tool", t.id)}, t.label),
          t.url ? h("a", {href: t.url, class: "ext", title: `${t.label} website`, "aria-label": `${t.label} website`}, "↗") : null),
        h("td", {class: "muted", "data-col": "kind"}, t.kind),
        h("td", {class: "muted", "data-col": "interface", title: toolInterface(t)}, usesSql(t) ? `${t.interface} + SQL` : t.interface),
        h("td", {class: "graphic"}, s.gm ? h("div", {class: "barcell"}, h("span", {class: "x"}, `${fmtRatio(s.gm)}×`), strip(t.id, s.gm)) : h("span", {class: "muted"}, "–")),
        h("td", {class: "graphic"}, h("span", {class: "cov"}, solvedMarks(t.id, `${cov.ok} correct, ${cov.bad} failed, ${cov.na} not supported`),
          h("span", {}, `${cov.ok}/${dataTasks.length}`), cov.bad ? failPill(t.id, failedCells(t.id)) : null,
          cov.na ? unsupportedPill(t.id, unsupportedTasks(t.id)) : null)),
        h("td", {class: "num"}, st && st.status === "ok" ? fmtTime(st.median) : "–"),
        h("td", {class: "num"}, ms.total ? `${ms.pass}/${ms.total}` : "–"),
        h("td", {class: "muted", title: t.version_output || ""}, t.version || ""));
    });
    table.replaceChildren(h("thead", {}, head), h("tbody", {}, body));
  }
  fill();

  // In the sticky bar: the filters apply to the ranking and to the heatmap below it.
  const x = $("#filters .chips")?.scrollLeft || 0;  // on a phone the row scrolls sideways
  $("#filters").replaceChildren(chips);
  chips.scrollLeft = x;
  show(
    h("header", {class: "title"}, h("h1", {}, "Command-line tools for CSV, benchmarked"),
    h("p", {class: "byline"}, h("a", {href: "https://jeroenjanssens.com", rel: "author"}, "Jeroen Janssens"), ", ",
      h("span", {title: "Date of the latest measurements"}, D.text.date)),
    h("p", {class: "lede"}, richText(D.text.summary), ` Currently showing ${m.term} at ${fmtRows(state.size)} rows, `,
      state.mode === "multi" ? "default threads. " : "one thread. ",
      `Use the filters above to change ${INDEX.runs.length > 1 ? "machine, " : ""}rows, threads or metric, or show only some tools.`)),
    h("div", {class: "card"},
      h("h2", {}, "Ranking"),
      h("div", {class: "notes3"},
        h("p", {class: "note"}, `Ranked by the geometric mean of each tool's ${m.term} relative to ${lowestOf()} for each task, `,
          "over the tasks the tool solves. A tool that solves few tasks can rank high: read the ranking together with ",
          h("em", {}, "Tasks solved"), ". ", h("a", {href: link("about", "faq")}, "Why doesn't the first tool show 1.0×?")),
        h("p", {class: "note"}, "In the graphic, every thin line is one task and the dot is their geometric mean, on a log scale. ",
          "▸ stands for tasks beyond 1,000×. Hover over a line for the task, the time and the command."),
        h("p", {class: "note"}, h("em", {}, "Tasks solved"), " has one mark per task, in the order of the table below: red failed, low is not supported. ",
          "Hover over ✗ and – for the reasons. ", h("em", {}, "Startup"), " is the wall time to print the value 1. ",
          h("em", {}, "Messy CSV"), " counts the quirks (of 8) handled correctly.")),
      tools.length ? table : h("p", {}, !D.tools.some((t) => coverage(t.id).ok) ? `Nothing was measured at ${fmtRows(state.size)} rows${state.mode === "single" ? " with one thread" : ""}.` : `No ${state.kinds ? "tool of the selected kinds" : "tool"} solves all ${dataTasks.length} tasks at ${fmtRows(state.size)} rows${state.mode === "single" ? " with one thread" : ""}.`)),
    tools.length ? h("div", {class: "card", id: "heatmap"},
      h("h2", {}, state.complete ? "Tools that solve every task" : "Every tool, every task"),
      valuesSwitch(), heatLegend(), heatTable(tools)) : "");
}

// Relative (× the lowest) or absolute numbers in the heatmap; the colors stay relative.
function valuesSwitch() {
  const m = METRICS[state.metric];
  const opt = (v, text) => h("label", {}, h("input", {type: "radio", name: "values", value: v, checked: state.values === v,
    onchange: () => { state.values = v; history.replaceState(null, "", link(state.view, state.arg)); render(); }}), text);
  return h("fieldset", {class: "seg values"}, h("legend", {}, "Numbers"),
    opt("rel", "Relative"), opt("abs", `Absolute ${m.term}`));
}

function heatLegend() {
  return h("div", {class: "legend"},
    h("span", {}, state.values === "abs" ? `Numbers: ${METRICS[state.metric].term}. Color: ${METRICS[state.metric].term}, ${timesLowest()}: 1 `
      : `${METRICS[state.metric].label}, ${timesLowest()}: 1 `, h("span", {class: "ramp", style: `background:linear-gradient(90deg,${rampStops().join(",")})`}), " 100+"),
    h("span", {}, "– not supported (no command for the task)"),
    D.tools.some((t) => dataTasks.some((k) => pending(t.id, k.id, cell(t.id, k.id)))) ? h("span", {}, h("span", {class: "swatch pending-swatch"}), "… not measured yet (run in progress)") : null,
    h("span", {}, h("span", {class: "cross"}, "✗"), " wrong, error or timeout"),
    h("span", {}, "· skipped (failed at a smaller size)"),
    h("span", {}, h("span", {class: "swatch alt-swatch"}), "SQL through the tool (qsv sqlp, csvsql, sq sql), not its own commands"),
    h("span", {}, "Click a cell for the task, hover for the numbers and the command."));
}

function heatTable(tools) {
  const hi = 100;
  const head = h("tr", {}, h("th", {}), dataTasks.map((t) => h("th", {class: "task", scope: "col"},
    h("a", {href: link("task", t.id), class: "turn"}, t.short))));
  const rows = tools.map((t) => h("tr", {},
    h("th", {class: "tool", scope: "row"}, h("a", {href: link("tool", t.id)}, t.label)),
    dataTasks.map((k) => {
      const c = cell(t.id, k.id);
      if (pending(t.id, k.id, c)) return h("td", {class: "pending", title: `${t.label}: ${k.short} ${NOT_YET} at ${fmtRows(state.size)} rows (run in progress)`}, "…");
      if (!c || c.status === "unsupported") {
        const td = h("td", {class: "na", tabindex: 0}, "–");
        td.addEventListener("mousemove", (e) => showTip(e, [h("div", {class: "k"}, `${t.label} · ${k.short}`), h("div", {class: "v"}, "not supported"), h("div", {}, `${whyUnsupported(t.id, k.id)}.`)]));
        td.addEventListener("mouseleave", hideTip);
        return td;
      }
      if (c.status !== "ok") {
        const skipped = c.status === "skipped";  // failed at a smaller size: not a new failure
        const td = h("td", {class: `${skipped ? "na" : "bad"}${otherEngine(c) ? " alt" : ""}`, tabindex: 0}, skipped ? "·" : "✗");
        td.addEventListener("mousemove", (e) => showTip(e, cellTip(c)));
        td.addEventListener("mouseleave", hideTip);
        td.addEventListener("click", () => go("task", k.id));
        return td;
      }
      const r = ratio(c), bg = heatColor(r, hi);
      const text = state.values === "abs" ? METRICS[state.metric].fmt(value(c)).replace(" ", "\u00a0") : fmtRatio(r);
      const td = h("td", {style: `background:${bg};color:${inkOn(bg)}`, class: otherEngine(c) ? "alt" : null, tabindex: 0}, text);
      td.addEventListener("mousemove", (e) => showTip(e, cellTip(c)));
      td.addEventListener("mouseleave", hideTip);
      td.addEventListener("click", () => go("task", k.id));
      td.addEventListener("keydown", (e) => { if (e.key === "Enter") go("task", k.id); });
      return td;
    })));
  return h("table", {class: state.values === "abs" ? "heat abs" : "heat"}, h("thead", {}, head), h("tbody", {}, rows));
}

function taskPicker(current) {
  const groups = d3.group(D.tasks, (t) => t.group);
  return h("div", {class: "picker"}, [...groups].flatMap(([g, ts]) => [
    h("span", {class: "group"}, g),
    h("span", {class: "links"}, ts.map((t) => h("a", {href: link("task", t.id), class: t.id === current ? "active" : ""}, t.short)))]));
}

function viewTask() {
  const id = tasksById.has(state.arg) ? state.arg : D.tasks[1].id;
  const task = tasksById.get(id);
  const m = METRICS[state.metric];
  const size = id === "t00_one" ? sizes[0] : state.size;
  const cs = D.tools.map((t) => cell(t.id, id, size)).filter(Boolean);
  const ok = cs.filter((c) => c.status === "ok").sort((a, b) => value(a) - value(b));
  const other = cs.filter((c) => c.status !== "ok");
  const notYet = D.tools.filter((t) => pending(t.id, id, cell(t.id, id, size)));

  const spec = h("div", {class: "card"},
    h("h1", {}, task.title),
    h("p", {}, task.description),
    h("p", {class: "muted"}, task.order_by ? `Rows must be sorted on ${task.order_by.join(", ")}; ties may come in any order.`
      : task.ordered ? "Rows must come in the order of the reference." : "Rows may come in any order."),
    task.reference_sql ? h("details", {}, h("summary", {}, "Reference query (DuckDB, cross-checked with Polars)"),
      h("pre", {class: "sql"}, task.reference_sql)) : null);

  // Ranked dot plot with CI and every run.
  let chart = h("p", {class: "muted"}, "No tool solved this task at this size.");
  if (ok.length) {
    const order = ok.map((c) => toolsById.get(c.tool).label);
    const pts = m.ci ? ok.flatMap((c) => c.runs.map((v) => ({label: toolsById.get(c.tool).label, v}))) : [];
    const rows = ok.map((c) => ({...c, label: toolsById.get(c.tool).label, v: value(c)}));
    const lo = d3.min(rows, (d) => m.ci ? Math.min(d.ci_lo, d.min) : d.v), hi = d3.max(rows, (d) => m.ci ? Math.max(d.ci_hi, d.max) : d.v);
    chart = Plot.plot({
      width: figureWidth(960), height: 50 + 22 * ok.length,
      marginLeft: narrow() ? 125 : 150, marginRight: !state.dotLabels ? 30 : narrow() ? 74 : 150, marginBottom: 44, style: {fontSize: "14px", background: "transparent"},
      x: {type: "log", label: null, axis: null},
      y: {domain: order, label: null, tickSize: 0},
      marks: [
        rangeLine(lo, hi), ticksX(logTicks(lo, hi), fmtTick(m.fmt)),
        Plot.ruleY(rows, {y: "label", x1: lo, x2: (d) => m.ci ? d.ci_lo : d.v, stroke: css("--faint"), strokeDasharray: "1,4"}),
        m.ci ? Plot.tickX(pts, {x: "v", y: "label", stroke: css("--text"), strokeOpacity: 0.25, insetTop: 6, insetBottom: 6}) : null,
        m.ci ? Plot.ruleY(rows, {y: "label", x1: "ci_lo", x2: "ci_hi", stroke: css("--text"), strokeWidth: 1.5}) : null,
        Plot.dot(rows, {x: "v", y: "label", r: 4, fill: css("--text"), stroke: css("--paper"), strokeWidth: 1.5}),
        state.dotLabels ? Plot.text(rows, {x: (d) => m.ci ? Math.max(d.ci_hi, d.max) : d.v, y: "label", text: (d) => `${m.fmt(d.v)}${narrow() ? "" : `, ${plural(d.n, "run")}`}${d.ci_exact ? "" : "*"}`, dx: 12, textAnchor: "start", fill: css("--text-2")}) : null,
        Plot.tip(rows, Plot.pointerY({x: "v", y: "label", title: (d) =>
          `${d.label}: ${m.fmt(d.v)} (${fmtRatio(ratio(d))}× ${lowestOf()})` +
          (m.ci ? `\n95% CI ${fmtTime(d.ci_lo)} – ${fmtTime(d.ci_hi)}, ${plural(d.n, "run")}` : "")})),
      ],
    });
  }
  const failed = other.length ? h("table", {class: "data"},
    h("thead", {}, h("tr", {}, h("th", {}, "Tool"), h("th", {}, "Result"), h("th", {}, "Detail"))),
    h("tbody", {}, other.sort((a, b) => d3.ascending(a.status, b.status)).map((c) => h("tr", {},
      h("td", {}, h("a", {href: link("tool", c.tool)}, toolsById.get(c.tool).label)),
      h("td", {}, h("span", {class: `status ${c.status === "unsupported" ? "na" : "bad"}`}, c.status === "unsupported" ? "not supported" : c.status)),
      h("td", {class: "wrap muted"}, c.status === "unsupported" ? "No idiomatic way to do this task with this tool." : (c.detail || "").slice(0, 240)))))) : null;

  // Scaling: all tools in gray, one highlighted.
  const scaleData = D.tools.flatMap((t) => sizes.map((s) => cell(t.id, id, s)).filter((c) => c && c.status === "ok")
    .map((c) => ({tool: t.id, label: t.label, size: c.size, v: value(c)})));
  const hl = state.hl && toolsById.has(state.hl) ? state.hl : ok[0]?.tool;
  const hlSel = h("select", {"aria-label": "Highlight a tool", onchange: (e) => { state.hl = e.target.value; render(); }},
    [...D.tools].sort((a, b) => a.label.localeCompare(b.label, "en", {sensitivity: "base"}))
      .map((t) => h("option", {value: t.id, selected: t.id === hl}, t.label)));
  const lines = d3.groups(scaleData, (d) => d.tool).map(([, ps]) => ps);
  const pick = (tool) => { state.hl = tool; render(); };
  const names = new Map();
  const scaling = id === "t00_one" || !scaleData.length ? null : Plot.plot({
    width: figureWidth(960), height: 560, marginLeft: 60, marginRight: narrow() ? 150 : 175, marginTop: 50, marginBottom: 40,
    style: {fontSize: "14px", background: "transparent"},
    x: {type: "log", label: null, ticks: narrow() ? sizes.filter((z, i) => i % 2 === 0) : sizes, tickFormat: fmtRows, tickSize: 4},
    y: {type: "log", label: null, axis: null},
    marks: [
      rangeLine(sizes[0], sizes.at(-1)), ticksY(logTicks(d3.min(scaleData, (d) => d.v), d3.max(scaleData, (d) => d.v)), fmtTick(m.fmt)),
      Plot.line(scaleData.filter((d) => d.tool !== hl), {x: "size", y: "v", z: "tool", stroke: css("--faint"), strokeWidth: 0.9}),
      Plot.line(scaleData.filter((d) => d.tool === hl), {x: "size", y: "v", stroke: css("--text"), strokeWidth: 2}),
      Plot.dot(scaleData.filter((d) => d.tool === hl), {x: "size", y: "v", fill: css("--text"), r: 3.5, stroke: css("--paper"), strokeWidth: 1.5}),
      endLabels(lines, hl, pick, names),
      pickLine(lines, pick, (d) => [h("div", {class: "k"}, d.label), h("div", {}, `${m.fmt(d.v)} at ${fmtRows(d.size)} rows`)], names),
    ],
  });

  // The Rosetta Stone: every tool's command.
  const cmds = h("table", {class: "data"},
    h("thead", {}, h("tr", {}, h("th", {}, "Tool"), h("th", {}, "Interface"), h("th", {}, "Command"))),
    h("tbody", {}, [...D.tools].sort((a, b) => a.label.localeCompare(b.label, "en", {sensitivity: "base"})).map((t) => {
      const here = cell(t.id, id, size), c = here || anyCell(t.id, id);
      return h("tr", {}, h("td", {}, h("a", {href: link("tool", t.id)}, t.label)),
        h("td", {class: otherEngine(c) ? "" : "muted"}, c && c.command ? c.interface : ""),
        h("td", {class: "wrap"}, c && c.command ? [h("span", {class: "cmd"}, c.command.replaceAll("/bench/data/", "").replace(/(rows|keys|dups)_\d+/g, `$1_${size}`)),
          here ? null : h("span", {class: "muted"}, ` (${NOT_YET} at ${fmtRows(size)} rows)`)] : h("span", {class: "muted"}, "not supported")));
    })));

  show(taskPicker(id), spec,
    h("div", {class: "card"},
      h("h2", {}, `${ok.length} of ${D.tools.length} tools, at ${fmtRows(size)} rows`),
      notYet.length ? h("p", {class: "pending-note"}, `${NOT_YET[0].toUpperCase()}${NOT_YET.slice(1)} at ${fmtRows(size)} rows (run in progress): `,
        notYet.map((t, i) => [i ? ", " : "", h("a", {href: link("tool", t.id)}, t.label)]), ".") : null,
      h("div", {class: "aside"}, h("div", {class: "notes-col"},
        h("p", {class: "note"}, `${m.label} on a log scale. `, m.ci ? ["The dot is the median of all timed runs, from all rounds. The line through it is the 95% confidence interval, ",
          "and the faint ticks are the individual runs. An asterisk means fewer than 6 runs, where the line is their range instead. ",
          h("a", {href: link("about")}, "How often each command runs"), "."] : null),
        ok.length ? h("label", {class: "toggle note"}, h("input", {type: "checkbox", checked: state.dotLabels,
          onchange: (e) => { state.dotLabels = e.target.checked; render(); }}), " Show the numbers") : null),
      h("figure", {class: "plot"}, chart)), failed ? h("h3", {}, "Not timed") : null, failed),
    scaling ? h("div", {class: "card"}, h("h2", {}, `How ${m.term} grows with the number of rows`),
      h("div", {class: "aside"}, h("div", {class: "notes-col"},
        h("p", {class: "note"}, `${m.label} against the number of rows, both on a log scale. One line per tool, with its name at the right.`,
          lines.some((ps) => ps.at(-1).size < sizes.at(-1)) ? " A dotted line leads to the name of a tool that has no result at the larger sizes." : ""),
        h("p", {class: "note"}, "Highlight ", hlSel, ", or click on a line or a name.")),
      h("figure", {class: "plot"}, scaling))) : null,
    h("div", {class: "card"}, h("h2", {}, "The command, for every tool"),
      h("p", {class: "muted"}, "Exactly what was timed (paths shortened). Implementations are idiomatic: what the tool's documentation would suggest."),
      cmds));
}

function toolPicker(current) {
  const groups = d3.group(D.tools, (t) => t.kind);
  return h("div", {class: "picker"}, [...groups].flatMap(([g, ts]) => [
    h("span", {class: "group"}, g),
    h("span", {class: "links"}, ts.map((t) => h("a", {href: link("tool", t.id), class: t.id === current ? "active" : ""}, t.label)))]));
}

function viewTool() {
  const id = toolsById.has(state.arg) ? state.arg : ranked(D.tools)[0].id;
  const t = toolsById.get(id);
  const m = METRICS[state.metric];
  const cov = coverage(id), s = toolScore(id), ms = messyScore(id);

  const header = h("div", {class: "card"},
    h("h1", {}, t.label, h("span", {class: "tag"}, t.kind), t.multithreaded ? h("span", {class: "tag"}, "multi-threaded") : null),
    h("p", {class: "muted"}, `Version ${t.version}`, " · ", `Interface: ${toolInterface(t)}`, " · ", t.url ? h("a", {href: t.url}, t.url) : null),
    t.version_output ? h("details", {}, h("summary", {}, "What the tool reports about itself"),
      h("pre", {class: "sql"}, t.version_output)) : null,
    h("p", {}, `At ${fmtRows(state.size)} rows: solves ${cov.ok} of ${dataTasks.length} tasks`,
      cov.bad ? `, fails ${cov.bad}` : "", s.gm ? `; ${fmtRatio(s.gm)}× ${lowestOf()} on average (geometric mean over its tasks).` : ".",
      ms.total ? ` Messy CSV: ${ms.pass} of ${ms.total} quirks handled.` : ""),
    t.notes ? h("div", {class: "notes"}, h("h3", {}, "Notes"), t.notes.split("\n\n").map((p) => h("p", {}, p))) : null);

  // Per task: every size, with the selected one in bold.
  const table = h("table", {class: "data"},
    h("thead", {}, h("tr", {}, h("th", {}, "Task"), sizes.map((sz) => h("th", {class: "num"}, `${fmtRows(sz)} rows`)),
      h("th", {class: "num"}, `× ${lowestOf()}`), h("th", {}, "Interface"), h("th", {}, "Command"))),
    h("tbody", {}, D.tasks.map((k) => {
      const cur = cell(id, k.id), cmd = anyCell(id, k.id);
      return h("tr", {},
        h("td", {}, h("a", {href: link("task", k.id)}, k.short)),
        sizes.map((sz) => {
          const c = cell(id, k.id, sz);
          if (k.id === "t00_one" && sz !== sizes[0]) return h("td", {});
          const inner = pending(id, k.id, c) ? h("span", {class: "muted pending-text", title: `${NOT_YET} at ${fmtRows(sz)} rows`}, "…")
            : !c || c.status === "unsupported" ? h("span", {class: "muted", title: "not supported"}, "–")
            : c.status !== "ok" ? h("span", {class: "status bad"}, c.status)
            : m.fmt(value(c));
          const td = h("td", {class: "num", style: sz === state.size ? "font-weight:600" : ""}, inner);
          if (c && c.status !== "unsupported") {
            td.addEventListener("mousemove", (e) => showTip(e, cellTip(c)));
            td.addEventListener("mouseleave", hideTip);
          }
          return td;
        }),
        h("td", {class: "num"}, cur && cur.status === "ok" ? `${fmtRatio(ratio(cur))}×` : pending(id, k.id, cur) ? h("span", {class: "muted"}, NOT_YET) : ""),
        h("td", {class: otherEngine(cmd) ? "" : "muted"}, cmd && cmd.command ? cmd.interface : ""),
        h("td", {class: "wrap"}, cmd && cmd.command ? h("span", {class: "cmd"}, cmd.command.replaceAll("/bench/data/", "").replace(/(rows|keys|dups)_\d+/g, `$1_${state.size}`)) : null));
    })));

  // Threads: default vs one thread, per task, at this size.
  let threads = null;
  if (t.multithreaded) {
    const rows = dataTasks.map((k) => ({k, a: cell(id, k.id, state.size, "multi"), b: cell(id, k.id, state.size, "single")}))
      .filter((r) => r.a?.status === "ok" && r.b?.status === "ok")
      .map((r) => ({task: r.k.short, multi: r.a.median, single: r.b.median}));
    if (rows.length) {
      const lo = d3.min(rows, (r) => Math.min(r.multi, r.single)), hi = d3.max(rows, (r) => Math.max(r.multi, r.single));
      const left = narrow() ? 142 : 160;
      threads = h("div", {class: "card"}, h("h2", {}, "Default threads vs one thread"),
        h("div", {class: "aside"}, h("div", {class: "notes-col"}, h("p", {class: "note"}, `Wall time at ${fmtRows(state.size)} rows (whatever the metric), on a log scale. One thread: pinned to one CPU, with the tool's own thread setting at 1.`)),
        h("figure", {class: "plot"},
          h("div", {class: "legend", style: `margin-left:${left}px`},
            h("span", {}, h("i", {class: "dot"}), "Default threads"), h("span", {}, h("i", {class: "dot open"}), "One thread")),
          Plot.plot({
          width: figureWidth(960), height: 40 + 22 * rows.length, marginTop: 0, marginLeft: left, marginRight: 30, marginBottom: 40,
          style: {fontSize: "14px", background: "transparent"},
          x: {type: "log", label: null, axis: null},
          y: {domain: rows.map((r) => r.task), label: null, tickSize: 0},
          marks: [
            rangeLine(lo, hi), ticksX(logTicks(lo, hi, "wall"), fmtTick(fmtTime)),
            Plot.ruleY(rows, {y: "task", x1: "multi", x2: "single", stroke: css("--text-2"), strokeWidth: 1}),
            Plot.dot(rows, {x: "single", y: "task", r: 4, stroke: css("--text"), strokeWidth: 1.3, fill: css("--paper")}),
            Plot.dot(rows, {x: "multi", y: "task", r: 4, fill: css("--text")}),
            Plot.tip(rows, Plot.pointerY({x: "multi", y: "task", title: (d) => `${d.task}\ndefault: ${fmtTime(d.multi)}\none thread: ${fmtTime(d.single)} (${(d.single / d.multi).toFixed(2)}×)`})),
          ],
        }))));
    }
  }

  show(toolPicker(id), header,
    h("div", {class: "card"}, h("h2", {}, `${m.label}, per task and size`),
      h("p", {class: "muted"}, "Medians of all timed runs; hover for the confidence interval and number of runs. The selected size is in bold."),
      table),
    threads);
}

function viewCorrectness() {
  // Validation at the selected size.
  const counts = D.tools.map((t) => {
    const cs = dataTasks.map((k) => cell(t.id, k.id)).filter(Boolean);
    const n = (s) => cs.filter((c) => c.status === s).length;
    return {t, ok: n("ok"), wrong: n("wrong"), error: n("error") + n("timeout") + n("oom"), skipped: n("skipped"), na: dataTasks.length - cs.filter((c) => c.status !== "unsupported").length};
  }).sort((a, b) => b.ok - a.ok || a.na - b.na || d3.ascending(a.t.label.toLowerCase(), b.t.label.toLowerCase()));
  const zero = () => h("span", {class: "zero"}, "0");
  const valTable = h("table", {class: "data narrow"},
    h("thead", {}, h("tr", {}, ["Tool", "Correct", "Wrong", "Error / timeout", "Skipped", "Not supported"].map((s, i) => h("th", {class: i ? "num" : ""}, s)))),
    h("tbody", {}, counts.map((r) => h("tr", {},
      h("td", {}, h("a", {href: link("tool", r.t.id)}, r.t.label)),
      h("td", {class: "num"}, r.ok),
      h("td", {class: "num"}, r.wrong ? failPill(r.t.id, failedCells(r.t.id).filter((c) => c.status === "wrong")) : zero()),
      h("td", {class: "num"}, r.error ? failPill(r.t.id, failedCells(r.t.id).filter((c) => ["error", "timeout", "oom"].includes(c.status))) : zero()),
      h("td", {class: "num"}, r.skipped || zero()),
      h("td", {class: "num muted"}, unsupportedTasks(r.t.id).length ? unsupportedPill(r.t.id, unsupportedTasks(r.t.id)) : zero())))));

  // Messy CSV
  const quirkOrder = ["quoted_comma", "embedded_newline", "escaped_quote", "all_quoted", "crlf", "bom", "utf8", "no_final_newline"]
    .filter((q) => D.messy.some((m) => m.quirk === q));
  const by = d3.group(D.messy, (m) => m.tool, (m) => m.quirk);
  const score = (tool) => quirkOrder.filter((q) => (by.get(tool)?.get(q) || []).some((m) => BAD.has(m.status))).length;
  const mtools = [...by.keys()].sort((a, b) => score(b) - score(a) || d3.ascending(toolsById.get(a)?.label, toolsById.get(b)?.label));
  const matrix = h("table", {class: "heat matrix"},
    h("thead", {}, h("tr", {}, h("th", {}), quirkOrder.map((q) => h("th", {class: "task", scope: "col", title: D.quirks[q] || q}, h("span", {class: "turn"}, q.replaceAll("_", " ")))))),
    h("tbody", {}, mtools.map((tool) => h("tr", {},
      h("th", {class: "tool", scope: "row"}, h("a", {href: link("tool", tool)}, toolsById.get(tool)?.label || tool)),
      quirkOrder.map((q) => {
        const rs = by.get(tool)?.get(q) || [];
        const ok = rs.filter((m) => m.status === "ok").length, bad = rs.filter((m) => BAD.has(m.status));
        const cls = bad.length ? "fail" : ok ? "pass" : "none";
        const td = h("td", {class: cls, tabindex: 0}, bad.length ? `✗ ${ok}/${ok + bad.length}` : ok ? `✓ ${ok}/${ok}` : "–");
        td.addEventListener("mousemove", (e) => showTip(e, [
          h("div", {class: "k"}, `${toolsById.get(tool)?.label} · ${D.quirks[q] || q}`),
          ...(bad.length ? bad.map((m) => h("div", {}, `${tasksById.get(m.task)?.short}: ${m.status} ${(m.detail || "").slice(0, 160)}`))
            : [h("div", {}, "Every supported task answered correctly")])]));
        td.addEventListener("mouseleave", hideTip);
        return td;
      })))));

  show(
    h("h1", {}, "Correctness"),
    h("p", {class: "lede"}, "Before anything is timed, every command runs once and its output is compared, value by value, ",
      "with a reference answer computed in DuckDB and cross-checked with an independent Polars implementation. ",
      "Numbers compare as numbers (relative tolerance 10⁻⁹; means need 5 significant digits), and missing values are never zero. ",
      "Above 1M rows the reference comes from DuckDB alone, and outputs over 100K rows are compared in DuckDB on disk, with numbers rounded to 6 decimals."),
    h("div", {class: "card"}, h("h2", {}, `Validation at ${fmtRows(state.size)} rows`),
      h("p", {class: "muted"}, "Skipped: failed or would exceed the time limit at a smaller size."), valTable),
    h("div", {class: "card"}, h("h2", {}, "Messy CSV"),
      h("p", {}, "The benchmark data is deliberately clean, so that tools that don't understand CSV can take part. ",
        "These small files have one real-world quirk each. They are validated, not timed. ",
        "Each cell: tasks answered correctly, of those the tool supports (count, select, two filters, group by, distinct)."),
      h("div", {class: "legend"}, h("span", {}, "✓ all correct"),
        h("span", {}, h("span", {class: "cross"}, "✗"), " at least one wrong answer or error"), h("span", {}, "– not supported")),
      matrix,
      h("dl", {class: "meta", style: "margin-top:1rem"}, quirkOrder.flatMap((q) => [h("dt", {}, q.replaceAll("_", " ")), h("dd", {}, D.quirks[q] || "")]))));
}

// How often each command runs: the rule (from the run's settings) and what each size actually got.
function runsCard(m) {
  const s = m.schedule || {};
  const timed = D.cells.filter((c) => c.status === "ok" && c.n);
  const bySize = d3.group(timed, (c) => c.size);
  const rows = [...bySize].sort((a, b) => a[0] - b[0]).map(([size, cs]) => {
    const ns = cs.map((c) => c.n);
    return h("tr", {},
      h("td", {class: "num"}, size === sizes[0] && cs.some((c) => c.task === "t00_one") ? `${fmtRows(size)} (and Return 1)` : fmtRows(size)),
      h("td", {class: "num"}, cs.length.toLocaleString("en-US")),
      h("td", {class: "num"}, d3.max(cs, (c) => c.rounds)),
      h("td", {class: "num"}, d3.sum(ns).toLocaleString("en-US")),
      h("td", {class: "num"}, d3.median(ns)),
      h("td", {class: "num"}, d3.min(ns)),
      h("td", {class: "num"}, cs.filter((c) => !c.ci_exact).length || "–"));
  });
  const fmtS = (x) => (x === undefined || x === null ? "?" : `${x} s`);
  const rule = s.max_runs ? h("table", {class: "data narrow"},
    h("thead", {}, h("tr", {}, ["One run takes", "Warmup runs (not timed)", "Timed runs per round"].map((t) => h("th", {}, t)))),
    h("tbody", {},
      h("tr", {}, h("td", {}, "under 1 s"), h("td", {}, "3"),
        h("td", {}, Math.max(10, s.min_runs) >= s.max_runs ? `${s.max_runs}`
          : `${Math.max(10, s.min_runs)} to ${s.max_runs}: hyperfine aims for about 3 s, so very fast commands get ${s.max_runs}`)),
      h("tr", {}, h("td", {}, `1 to ${fmtS(s.slow)}`), h("td", {}, `1 (none over ${fmtS(s.no_warmup)})`),
        h("td", {}, `${fmtS(s.cell_budget)} divided by the time of one run, at least ${s.min_runs} and at most ${s.max_runs}`)),
      h("tr", {}, h("td", {}, `over ${fmtS(s.slow)}`), h("td", {}, "none"), h("td", {}, "1")))) : null;
  const large = s.large && s.large_rounds !== undefined && s.large_rounds !== m.rounds && sizes.some((z) => z >= s.large)
    ? ` From ${fmtRows(s.large)} rows on: ${plural(s.large_rounds, "round")}.` : "";
  // Sizes where some tools got fewer rounds than others (merged runs: 3 rounds at 100M would not fit the time budget).
  const mixed = sizes.map((z) => {
    const cs = D.cells.filter((c) => c.size === z && c.status === "ok" && c.rounds);
    const most = d3.max(cs, (c) => c.rounds);
    const fewer = [...new Set(cs.filter((c) => c.rounds < most).map((c) => c.tool))];
    return {z, most, least: d3.min(cs, (c) => c.rounds), fewer};
  }).filter((x) => x.fewer.length);
  const mixedNote = mixed.map((x) => ` At ${fmtRows(x.z)} rows, ${plural(x.fewer.length, "tool")} got ${plural(x.least, "round")} instead of ${x.most}: `
    + `timing all of them ${x.most} times would have taken more than the run's time budget. The number of runs behind every value is on its task page.`).join("");
  return h("div", {class: "card"}, h("h2", {}, "How often each command runs"),
    h("p", {}, "A ", h("em", {}, "cell"), " is one tool doing one task, at one size, with default threads or one thread. ",
      "A ", h("em", {}, "round"), " is one pass over every cell of a size, in a newly shuffled order. In each round, hyperfine ",
      "first runs the command a few times without timing it (warmup: the file is then in the page cache), and then times it ",
      `several times in a row. This run has ${plural(m.rounds, "round")} per size.${large}${mixedNote} Rounds of the same size are hours apart, `,
      "so slow drift (heat, background work) spreads over all tools instead of landing on a few."),
    h("p", {}, "How many timed runs a cell gets per round follows from how long its validation run took:"),
    rule,
    h("p", {}, "Every number on this site is the median of all of a cell's timed runs, from all rounds together. Its 95% confidence ",
      "interval needs at least 6 runs; a cell with fewer (the slowest commands at the largest sizes) shows the range of its runs ",
      "instead, and says so. What this run got:"),
    h("table", {class: "data"},
      h("thead", {}, h("tr", {}, ["Rows", "Timed cells", "Rounds", "Timed runs", "Per cell, median", "Per cell, fewest", "Range only (< 6 runs)"]
        .map((t) => h("th", {class: "num"}, t)))),
      h("tbody", {}, rows)),
    h("p", {class: "muted"}, "Cells that failed validation, or were skipped, are not timed and not counted here."));
}

// The spread of a cell's timed runs: (third quartile - first quartile) / median, the median over the
// cells of a mode with at least 6 runs. And whether the machine has two kinds of cores.
function spread(mode) {
  const xs = D.cells.filter((c) => c.mode === mode && c.status === "ok" && c.n >= 6 && c.median > 0).map((c) => (c.q3 - c.q1) / c.median);
  return xs.length ? d3.median(xs) : null;
}
function hybridNote() {
  const kinds = D.machine?.cpu?.core_types || [];
  if (kinds.length < 2) return null;
  const m = spread("multi"), s = spread("single");
  const pct = (x) => `${(100 * x).toFixed(1)}%`;
  return {kinds, m, s, text: `This CPU has two kinds of cores (${kinds.map((k) => `${k.cores ?? k.threads} ${k.type}`).join(", ")}). ` +
    `Runs with default threads are not pinned, so Linux puts each run on a fast or a slower core, and they vary more` +
    (m && s ? `: the runs of a cell spread by a median ${pct(m)} (between the first and third quartile), against ${pct(s)} for runs pinned to one performance core.` : ".")};
}

// Frequently asked questions. The first answer uses the numbers of the current scenario.
function faqCard() {
  const tools = ranked(D.tools), top = tools[0], s = toolScore(top.id);
  const solved = dataTasks.filter((t) => ratio(cell(top.id, t.id)));
  const fastestOn = solved.filter((t) => ratio(cell(top.id, t.id)) === 1).length;
  const worst = solved.map((t) => ({t, r: ratio(cell(top.id, t.id))})).sort((a, b) => b.r - a.r)[0];
  const second = tools[1] ? toolScore(tools[1].id) : null;
  const M = METRICS[state.metric];
  const scen = `at ${fmtRows(state.size)} rows, ${state.mode === "multi" ? "default threads" : "one thread"}, ${M.term}`;
  const qa = [
    ["Why doesn't the first tool in the ranking show 1.0×?",
      [`Because its number is not "times the first tool". For every task, each tool's ${M.term} is compared with the lowest ${M.term} `,
       `of any tool for that task, and the ranking is the geometric mean of those ratios over the tasks the tool solves. A tool only `,
       `gets 1.0× if it has the lowest ${M.term} at every task it does, and none has.`],
      s.gm ? [`Right now (${scen}): ${top.label} ranks first with ${fmtRatio(s.gm)}×. It has the lowest ${M.term} at ${fastestOn} of the `,
       `${solved.length} tasks it solves, and more at the others`,
       worst && worst.r > 1 ? ` (most at ${worst.t.short}: ${fmtRatio(worst.r)}× the lowest ${M.term} for it)` : "", `. `,
       second && second.gm ? `${tools[1].label} comes second with ${fmtRatio(second.gm)}×. ` : "",
       `So read ${fmtRatio(s.gm)}× as "on average ${Math.round((s.gm - 1) * 100)}% ${state.metric === "wall" ? "slower" : `more ${M.term}`} than the best tool for each job".`] : null],
    ["What does a number in the heatmap mean?",
      [`The tool's ${M.term} divided by the lowest ${M.term} of any tool for that task, at the chosen size and threads: 1.0 is the lowest. `,
       `The Metric buttons choose wall time (how long you wait), CPU time (user plus system time, over all threads) or peak memory. `,
       `Hover over a cell for the time itself, its confidence interval, the number of runs and the exact command. On the overview, `,
       `"Compare with the lowest of the selected tools" makes 1.0 the lowest of the kinds you selected instead.`]],
    ["Why a geometric mean, and not an average of times?",
      [`Tasks take very different times, so an average of times would mostly measure the slowest tasks. Ratios put every task on `,
       `the same footing, and the geometric mean is the average that fits ratios: being 2× slower on one task and 2× faster on `,
       `another cancels out, and one extreme task doesn't dominate.`]],
    ["Why can a tool that solves few tasks rank high?",
      [`The ranking only averages over the tasks a tool solves. A tool that does a few simple tasks very fast can rank above a tool `,
       `that does everything. That's why the ranking shows "Tasks solved" next to it: read them together.`]],
    ["What does \"not supported\" mean?",
      [`The tool has no idiomatic way to do the task: nothing its documentation would suggest, without help from another program. `,
       `Every such case has been checked, and a tool's notes say why where it isn't obvious (AWK has no sort, xsv has no `,
       `expressions, and so on). Implementations by the tools' authors are welcome.`]],
    ["What does the corner mark in a heatmap cell mean?",
      [`The cell runs SQL through the tool, with another engine than the tool's own commands: qsv's sqlp (Polars), csvkit's csvsql `,
       `(SQLite), sq's sql (SQLite). Every cell's interface is in its tooltip, and in the command tables.`]],
    ["Why are some answers wrong?",
      [`Every command's output is checked against a reference before anything is timed; a wrong answer gets no time. Most are tools `,
       `that don't parse CSV quoting, on the messy files, or real bugs (see Correctness and each tool's notes). Some are behaviours: `,
       `DataFusion with several threads returns 10 rows for "head", but not the first 10 of the file.`]],
    ["Why are the smallest sizes so different from the largest?",
      [`At 100 or 1K rows, starting the tool takes most of the time: Return 1 shows that cost alone. Engines that start slowly but `,
       `process fast only show their strength on large files. Use the Rows menu on the Overview, and the charts on the task pages that show how the time grows with the number of rows.`]],
    ["What does \"one thread\" mean?",
      [`Multi-threaded tools also run pinned to one CPU (a performance core), with their own thread setting at 1. The difference `,
       `with default threads shows how much a tool gains from more cores. Single-threaded tools run only once.`]],
    ...(hybridNote() ? [["Why do runs with default threads vary more than runs on one thread?",
      [hybridNote().text],
      [`The medians and the number of runs per cell keep the results usable, but "default threads" means "wherever the operating system `,
       `puts it", as it does for anyone with such a CPU. Runs on one thread are pinned to a performance core and are the precise ones. `,
       `Restricting default threads to the performance cores, or switching off the efficiency cores, would reduce the spread but change `,
       `what default threads means; this run doesn't.`]]] : []),
    ["Is a GPU used?",
      [`No. Every tool runs on the CPU: none of these command-line tools uses a GPU (Polars has a GPU engine, but only from `,
       `Python), and the container has no access to one, even on a machine that has one.`]],
    ["Can I compare machines?",
      [`Each machine is its own run, with its own versions, settings and limits. Compare tools within a machine; across machines, `,
       `look at whether the conclusions hold, not at the numbers.`]],
  ];
  const open = state.arg === "faq";
  return h("div", {class: "card", id: "faq"}, h("h2", {}, "Frequently asked questions"),
    qa.map(([q, ...ps], i) => h("details", {class: "faq", open: open && i === 0},
      h("summary", {}, q), ps.filter(Boolean).map((p) => h("p", {}, p)))));
}

// How to run it, and how to get the timings of another machine on this site.
function reproduceCard(m) {
  const code = (x) => h("code", {}, x);
  return h("div", {class: "card", id: "reproduce"}, h("h2", {}, "Reproduce it, or add your own timings"),
    h("p", {}, "Everything runs in one container image, with every tool pinned. You need Docker or Podman, and ",
      h("a", {href: "https://just.systems"}, "just"), ":"),
    h("pre", {class: "sql"}, "git clone https://github.com/jeroenjanssens/csv-cli-bench\ncd csv-cli-bench\n" +
      "just quick   # a first try: up to 100K rows, one round\njust all     # everything, up to 100M rows"),
    h("p", {}, code("just all"), " can take days, and the largest file alone is about 10 GB. To stop earlier, choose the sizes yourself: ",
      h("a", {href: `${m.repo}/blob/main/CONTRIBUTING.md`}, "all commands"), ". For reliable timings, close other programs and, on Linux, set the CPU governor to ",
      code("performance"), "."),
    h("h3", {}, "Add your machine to this site"),
    h("ol", {},
      h("li", {}, "Your results are in ", code("results/<you>/<machine>/<time>/"), ". Add that path as a new line at the end of ", code("report/site-runs.txt"), "."),
      h("li", {}, "Run ", code("just serve"), " (this needs ", h("a", {href: "https://docs.astral.sh/uv/"}, "uv"), ") and choose your machine in the menu at the top of ", code("http://localhost:8000"), "."),
      h("li", {}, "Commit everything, and open a pull request on ", h("a", {href: m.repo}, "GitHub"), ".")),
    h("p", {}, "The results describe your hardware and system, and include your GitHub name, but no hostname or serial number. To leave out your name, set ",
      code("BENCH_GITHUB=anonymous"), " before you start."));
}

// The files of the chosen machine's run, and what their columns mean.
function dataCard() {
  const e = D.entry, runs = d3.sum(D.cells, (c) => c.n || 0), code = (s) => h("code", {}, s);
  const file = (href, name, ...text) => h("li", {}, h("a", {href, download: ""}, name), ": ", ...text);
  return h("div", {class: "card", id: "data"}, h("h2", {}, "Download the data"),
    h("ul", {},
      file(e.results_csv, "Results (CSV, gzipped)", `one row per tool, task, size and thread setting (${d3.format(",")(D.cells.length)} rows): the status, `,
        "the medians with their spread, and the command. Tasks that a tool doesn't support or didn't solve are in it too, without times."),
      file(e.runs_csv, "Every run (CSV, gzipped)", `one row per timed run (${d3.format(",")(runs)} rows): wall, user, system and CPU time, and peak memory.`),
      file(e.file, "Everything (JSON)", "what this site reads: the results, wall times of every run, tools, machine and messy-CSV check.")),
    h("p", {}, "Join the two CSV files on ", code("tool"), ", ", code("task"), ", ", code("rows"), " and ", code("threads"), ". ",
      "Columns that end in ", code("_s"), " are seconds, and in ", code("_bytes"), " bytes. ", code("threads"), " is ", code("default"), " or ", code("one"),
      ". The confidence interval (", code("wall_ci_low_s"), ", ", code("wall_ci_high_s"), ") is the range of the runs if there are fewer than 6."));
}

function viewAbout() {
  const m = D.meta;
  const rows = [
    ["Run", m.run_in_repo ? h("a", {href: `${m.repo}/tree/main/${m.run}`}, m.run) : `${m.run} (in the repository once the run is complete)`],
    ["Measured", D.text.period],
    ["Run by", m.github && !["anonymous", "ci"].includes(m.github) ? h("a", {href: `https://github.com/${encodeURIComponent(m.github)}`}, m.github) : (m.github || "anonymous")],
    ["Machine", machineSummary(D.machine)], ["Platform", m.platform],
    ["Memory limit", m.memory_limit && m.memory_limit !== "max" ? fmtBytes(+m.memory_limit) : m.memory_limit],
    ["Container image", h("code", {}, m.image)], ["Code", h("a", {href: `${m.repo}/commit/${m.git}`}, m.git)],
    ["Timer", m.hyperfine], ["Rounds", m.rounds], ["Timeout per run", `${m.timeout} s`], ["Shuffle seed", m.seed],
    ["Messy-CSV check", m.messy_run],
  ];
  show(
    h("h1", {}, "How this was measured"),
    h("div", {class: "grid2"},
      h("div", {class: "card"}, h("h2", {}, "Setup"), h("dl", {class: "meta"}, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v ?? "")]))),
      h("div", {class: "card"}, h("h2", {}, "Method, in short"), h("ul", {},
        h("li", {}, "Every tool reads the CSV file at run time and writes the complete result as CSV to standard output. No indexes, caches or preview modes."),
        h("li", {}, "Implementations are idiomatic. A task a tool can't do without another program is marked not supported."),
        h("li", {}, "Every answer is validated against a reference before it is timed; wrong answers get no time."),
        h("li", {}, "Timed with hyperfine, without a shell (unless the command is a pipeline). Output goes through a pipe. Warm file cache."),
        h("li", {}, "The order of all commands is shuffled, and the schedule repeats for several rounds (see below)."),
        h("li", {}, "Medians of all runs with 95% confidence intervals (order statistics; at least 6 runs). Rankings use geometric means of ratios."),
        h("li", {}, "Multi-threaded tools also run on one thread: pinned to one CPU, plus the tool's own thread setting."),
        h("li", {}, `Limits: ${m.timeout ? `${m.timeout / 60} minutes` : "a timeout"} and ${m.memory_limit && m.memory_limit !== "max" ? fmtBytes(+m.memory_limit) : "no memory limit"} per run, no swap.`)),
        h("p", {}, h("a", {href: `${m.repo}/blob/main/report/methodology.qmd`}, "The full methodology"), " · ",
          h("a", {href: `${m.repo}/blob/main/PLAN.md`}, "design notes and findings")))),
    dataCard(),
    faqCard(),
    runsCard(m),
    machineCard(D.machine, m),
    reproduceCard(m),
    h("div", {class: "card"}, h("h2", {}, "Caveats"), h("ul", {},
      toolsById.has("quixote") ? h("li", {}, "The author of this benchmark also works on one of the tools. The Quixote here is ",
        h("a", {href: "https://github.com/jeroenjanssens/quixote/tree/feature/csv-cli"}, "the author's fork"), " of ",
        h("a", {href: "https://github.com/kenn-io/quixote"}, "Quixote"), ", a query engine. The engine, with its joins, groupings and sorts, is from the original project. The fork ",
        h("a", {href: "https://github.com/jeroenjanssens/quixote/pull/1"}, "adds"), " a CSV reader (also for gzip and pipes), a CSV writer, the ",
        h("code", {}, "quixote"), " command-line program and ", h("code", {}, "SELECT * RENAME"), ". None of that is in a release of Quixote yet.") : null,
      INDEX.runs.length > 1 ? h("li", {}, "Each machine is its own run, with its own tools and settings: compare tools on one machine, not one machine against another.") : null,
      hybridNote() ? h("li", {}, hybridNote().text, " ", h("a", {href: link("about", "faq")}, "More in the questions.")) : null,
      /WSL/.test(D.machine.os?.virtualization || "") ? h("li", {}, `${shortCpu(D.machine.cpu?.host_model || D.machine.cpu?.model)} under WSL2: Windows decides which physical core runs each of Linux's CPUs, so pinning to one CPU doesn't pin to one core. That adds variance, most of all on a CPU with P- and E-cores.`)
        : D.machine.os?.virtualization && D.machine.os.virtualization !== "none" ? h("li", {}, `A virtual machine (${D.machine.os.virtualization}): the hypervisor decides which physical core runs each of Linux's CPUs.`) : null,
      sizes.at(-1) <= 100000 ? h("li", {}, `Up to ${fmtRows(sizes.at(-1))} rows, startup time decides most rankings. Large files are where engines differ.`) : null,
      h("li", {}, "The data is synthetic and clean. Real files are messier: see Correctness."))));
}

// ---- conclusions: every statement computed from the chosen machine's run -------------------------------
// Wall-clock time and default threads unless a section says otherwise. A statement only appears
// when the run has the data for it, so the page stays correct while a run is still in progress.
function viewConclusions() {
  const S = sizes[0], L = sizes.at(-1), P = sizes.length > 1 ? sizes.at(-2) : null;
  const lab = (id) => toolsById.get(id)?.label ?? id;
  const tl = (id) => h("a", {href: link("tool", id)}, lab(id));
  const kl = (id) => h("a", {href: link("task", id)}, tasksById.get(id)?.short ?? id);
  const med = (tool, task, size, mode = "multi", key = "median") => {
    const c = cellIndex.get(key_(tool, task, size, mode));
    return c && c.status === "ok" && c[key] > 0 ? c[key] : null;
  };
  const key_ = (tool, task, size, mode) => key(tool, task, task === "t00_one" ? S : size, mode);
  const fastest = (task, size, pool = D.tools.map((t) => t.id), mode = "multi") => {
    let best = null;
    for (const id of pool) { const v = med(id, task, size, mode); if (v && (!best || v < best.v)) best = {id, v}; }
    return best;
  };
  const gm = (xs) => xs.length ? Math.exp(d3.mean(xs, Math.log)) : null;
  // Geometric mean of each tool's ratio to the fastest tool of the pool, per task, over the tasks it solves.
  const score = (id, size, pool) => {
    const rs = dataTasks.map((k) => { const v = med(id, k.id, size), f = fastest(k.id, size, pool); return v && f ? v / f.v : null; }).filter(Boolean);
    return {gm: gm(rs), n: rs.length};
  };
  const rankAt = (size, pool = D.tools.map((t) => t.id)) =>
    pool.map((id) => ({id, ...score(id, size, pool)})).filter((r) => r.gm).sort((a, b) => a.gm - b.gm);
  const list = (items) => items.flatMap((x, i) => [i ? (i === items.length - 1 ? " and " : ", ") : "", x]);
  const listText = (items) => list(items).join("");
  const card = (title, ...body) => h("div", {class: "card concl"}, h("h2", {}, title), ...body);
  const p = (...xs) => h("p", {}, ...xs);
  // Numbers (plain text) to the right; names (links and other elements) to the left, like the first column.
  const table = (head, rows) => {
    const align = (i) => i && !rows.some((r) => r[i] instanceof Node) ? "num" : "";
    return h("table", {class: "data narrow"}, h("thead", {}, h("tr", {}, head.map((x, i) => h("th", {class: align(i)}, x)))),
      h("tbody", {}, rows.map((r) => h("tr", {}, r.map((x, i) => h("td", {class: align(i)}, x))))));
  };
  const supported = (id, task) => (toolsById.get(id)?.tasks || []).includes(task);
  const pendingAt = (size) => D.tools.reduce((n, t) => n + dataTasks.filter((k) => supported(t.id, k.id) && !cellIndex.get(key(t.id, k.id, size, "multi"))).length, 0);
  const out = [];

  // 1. What this covers
  const m = D.meta, planned = m.sizes_planned || [], pendingSizes = planned.filter((z) => !sizes.includes(z));
  const pendL = pendingAt(L);
  out.push(card("What this covers",
    p(`${D.tools.length} tools, ${dataTasks.length} tasks and the startup time, at ${listText(sizes.map(fmtRows))} rows, `,
      `on ${machineSummary(D.machine)}. Every cell was validated before it was timed, then timed in ${plural(m.rounds, "round")}. `,
      `Unless a section says otherwise, the numbers are medians of wall time with each tool's default threads.`),
    pendingSizes.length || pendL ? p(h("strong", {}, "The run is still in progress. "),
      pendingSizes.length ? `${listText(pendingSizes.map(fmtRows))} rows are not measured yet. ` : "",
      pendL ? `At ${fmtRows(L)} rows, ${plural(pendL, "cell")} that tools support are not measured yet, so statements about ${fmtRows(L)} rows leave those out. ` : "",
      "This page changes as results come in.") : null));

  // 2. Startup
  const st = D.tools.map((t) => ({id: t.id, v: med(t.id, "t00_one", S)})).filter((x) => x.v).sort((a, b) => a.v - b.v);
  if (st.length > 4) {
    const fast = st.filter((x) => x.v < 0.010), slow = st.filter((x) => x.v > 0.100);
    out.push(card("Small files are mostly startup",
      p(`Printing the value 1 takes ${fmtTime(st[0].v)} with `, tl(st[0].id), ` and ${fmtTime(st.at(-1).v)} with `, tl(st.at(-1).id),
        `: a factor of ${fmtRatio(st.at(-1).v / st[0].v)}. ${fast.length} of ${st.length} tools start in under 10 ms; `,
        slow.length ? [`${slow.length} take more than 100 ms: `, list(slow.map((x) => tl(x.id))), ". "] : "no tool takes more than 100 ms. "),
      p(`At ${fmtRows(S)} rows that fixed cost is most of the time for every task, so the ranking at small sizes is close to a ranking of startup. `,
        `Startup is a fixed cost per command: it doesn't grow with the file. For many short commands, as in a shell loop, it adds up.`)));
  }

  // 3. Overall, small against large
  const rS = rankAt(S), rL = rankAt(L);
  if (rS.length && rL.length && S !== L) {
    const row = (r, i) => [h("span", {}, `${i + 1}. `, tl(r.id)), `${fmtRatio(r.gm)}×`, `${r.n}`];
    out.push(card(`Overall: ${fmtRows(S)} against ${fmtRows(L)} rows`,
      p(`The ranking is the geometric mean of each tool's wall time relative to the fastest tool for each task, over the tasks it solves `,
        `(`, h("a", {href: link("about", "faq")}, "why the first tool isn't 1.0×"), `). It changes with size:`),
      h("div", {class: "grid2"},
        h("div", {}, h("h3", {}, `${fmtRows(S)} rows`), table(["Tool", "Score", "Tasks"], rS.slice(0, 5).map(row))),
        h("div", {}, h("h3", {}, `${fmtRows(L)} rows`), table(["Tool", "Score", "Tasks"], rL.slice(0, 5).map(row)))),
      (() => { const moved = rL.slice(0, 5).filter((r) => !rS.slice(0, 5).some((x) => x.id === r.id));
        return moved.length ? p(list(moved.map((r) => tl(r.id))), moved.length === 1 ? " is" : " are", ` in the top five at ${fmtRows(L)} rows but not at ${fmtRows(S)}: `,
          `startup matters less as files grow.`) : null; })(),
      p(`A high place with few tasks solved means fast at what the tool does, not that it does everything; the overview shows both.`)));
  }

  // 4. Fastest per task at L
  const wins = dataTasks.map((k) => {
    const ranked = D.tools.map((t) => ({id: t.id, v: med(t.id, k.id, L)})).filter((x) => x.v).sort((a, b) => a.v - b.v);
    return ranked.length ? {k, first: ranked[0], second: ranked[1]} : null;
  }).filter(Boolean);
  if (wins.length) {
    const count = d3.rollups(wins, (v) => v.length, (w) => w.first.id).sort((a, b) => b[1] - a[1]);
    const close = wins.filter((w) => w.second && w.second.v / w.first.v < 1.1).length;
    out.push(card(`Fastest per task at ${fmtRows(L)} rows`,
      p(list(count.slice(0, 4).map(([id, n]) => [tl(id), ` (${n})`])), ` are the fastest at the most tasks, of ${wins.length}. `,
        `In ${close} tasks the runner-up is within 10%, which is close to the variation between runs: those wins are not decisive.`),
      table(["Task", "Fastest", "Time", "Runner-up", "Slower by"], wins.map((w) => [kl(w.k.id), tl(w.first.id), fmtTime(w.first.v),
        w.second ? tl(w.second.id) : "–", w.second ? `${fmtRatio(w.second.v / w.first.v)}×` : "–"]))));
  }

  // 5. Growth with size
  if (P) {
    const f = L / P, perTool = [], outliers = [];
    for (const t of D.tools) {
      const rs = [];
      for (const k of dataTasks) {
        const a = med(t.id, k.id, P), b = med(t.id, k.id, L);
        if (a && b) { rs.push(b / a); if (b / a > 2.5 * f && b > 0.05) outliers.push({id: t.id, k: k.id, r: b / a, b}); }
      }
      if (rs.length) perTool.push({id: t.id, r: d3.median(rs)});
    }
    perTool.sort((a, b) => a.r - b.r);
    outliers.sort((a, b) => b.r - a.r);
    out.push(card(`From ${fmtRows(P)} to ${fmtRows(L)} rows`,
      p(`${f}× the rows. If startup were free and the work grew linearly, times would grow ${f}×. `,
        `The median growth per tool runs from ${fmtRatio(perTool[0].r)}× (`, tl(perTool[0].id), `) to ${fmtRatio(perTool.at(-1).r)}× (`, tl(perTool.at(-1).id), `). `,
        `Growth well below ${f}× means startup still dominates at ${fmtRows(P)} rows; the tools with the highest growth are the ones whose own work dominates.`),
      outliers.length ? [p(`Cells that grew more than ${2.5 * f}× (much faster than the rows), the largest first. They point at work that grows faster than linearly, `,
        `such as joins without an index:`),
        table(["Tool", "Task", `Growth`, `Time at ${fmtRows(L)}`], outliers.slice(0, 8).map((o) => [tl(o.id), kl(o.k), `${fmtRatio(o.r)}×`, fmtTime(o.b)]))] :
        p(`No cell grew much faster than the rows (more than ${2.5 * f}×).`)));
  }

  // 6. Threads
  const T = [...sizes].reverse().find((z) => D.cells.some((c) => c.size === z && c.mode === "single" && c.status === "ok"));
  if (T) {
    const th = D.tools.filter((t) => t.multithreaded).map((t) => {
      const rs = dataTasks.map((k) => { const a = med(t.id, k.id, T), b = med(t.id, k.id, T, "single"); return a && b ? b / a : null; }).filter(Boolean);
      return rs.length ? {id: t.id, r: d3.median(rs), n: rs.length} : null;
    }).filter(Boolean).sort((a, b) => b.r - a.r);
    if (th.length) out.push(card(`Threads at ${fmtRows(T)} rows`,
      p(`Multi-threaded tools also ran on one thread (pinned to one performance core). The table shows how much longer one thread takes, `,
        `as the median over the tool's tasks: 1.0× means no gain from more cores.`),
      table(["Tool", "One thread takes", "Tasks"], th.map((x) => [tl(x.id), `${fmtRatio(x.r)}×`, `${x.n}`])),
      p(`${th.filter((x) => x.r < 1.2).length} of ${th.length} gain less than 20%. The gain differs per task; each tool's page shows it per task.`)));
  }

  // 7. Memory
  const mem = D.tools.map((t) => {
    const vs = dataTasks.map((k) => med(t.id, k.id, L, "multi", "rss")).filter(Boolean);
    return vs.length ? {id: t.id, v: d3.median(vs), max: d3.max(vs)} : null;
  }).filter(Boolean).sort((a, b) => a.v - b.v);
  if (mem.length > 4) out.push(card(`Memory at ${fmtRows(L)} rows`,
    p(`Median peak memory over a tool's tasks ranges from ${fmtBytes(mem[0].v)} (`, tl(mem[0].id), `) to ${fmtBytes(mem.at(-1).v)} (`, tl(mem.at(-1).id), `). `,
      `Streaming tools keep a few rows at a time and stay flat; tools that load the whole file into memory grow with it. `,
      `The highest single cell: ${fmtBytes(d3.max(mem, (x) => x.max))} (`, tl(mem.reduce((a, b) => (b.max > a.max ? b : a)).id), `).`),
    h("div", {class: "grid2"},
      h("div", {}, h("h3", {}, "Least"), table(["Tool", "Median peak"], mem.slice(0, 5).map((x) => [tl(x.id), fmtBytes(x.v)]))),
      h("div", {}, h("h3", {}, "Most"), table(["Tool", "Median peak"], mem.slice(-5).reverse().map((x) => [tl(x.id), fmtBytes(x.v)]))))));

  // 8. Front ends against their engines
  const pairs = [["zsv-sql", "sqlite3"], ["q", "sqlite3"], ["trdsql", "sqlite3"], ["sqlite-utils", "sqlite3"], ["sq", "sqlite3"],
    ["qsv-sqlp", "polars"], ["rush-sql", "duckdb"]].filter(([a, b]) => toolsById.has(a) && toolsById.has(b));
  const wrap = (a, b, size) => gm(dataTasks.map((k) => { const x = med(a, k.id, size), y = med(b, k.id, size); return x && y ? x / y : null; }).filter(Boolean));
  const wr = pairs.map(([a, b]) => ({a, b, s: wrap(a, b, S), l: wrap(a, b, L)})).filter((x) => x.s || x.l);
  if (wr.length) out.push(card("Front ends against the engine they use",
    p(`Several tools hand the query to an embedded engine. Comparing them with that engine's own command line shows what the wrapping costs `,
      `(loading the CSV, converting types, starting another runtime). Ratios are geometric means over the tasks both solve; above 1 means the front end is slower.`),
    table(["Front end", "Engine", `At ${fmtRows(S)}`, `At ${fmtRows(L)}`],
      wr.map((x) => [tl(x.a), tl(x.b), x.s ? `${fmtRatio(x.s)}×` : "–", x.l ? `${fmtRatio(x.l)}×` : "–"])),
    p(`Below 1 means the front end is faster than the engine's own command line. The SQLite CLI imports into typed tables before it queries; the front ends each load the CSV their own way.`)));

  // 9. Within families
  const fam = (title, ids) => {
    ids = ids.filter((id) => toolsById.has(id));
    const common = dataTasks.filter((k) => ids.every((id) => med(id, k.id, L)));
    if (ids.length < 2 || common.length < 3) return null;
    const r = ids.map((id) => ({id, g: gm(common.map((k) => med(id, k.id, L) / Math.min(...ids.map((j) => med(j, k.id, L)))))})).sort((a, b) => a.g - b.g);
    return h("div", {}, h("h3", {}, title), p(`Over the ${common.length} tasks all of them solve, relative to the fastest of them per task: `,
      list(r.map((x) => [tl(x.id), ` ${fmtRatio(x.g)}×`])), "."));
  };
  const fams = [
    fam("uutils against GNU coreutils", ["gnu-coreutils", "coreutils"]),
    fam("The AWKs", ["mawk", "gawk", "bwk-awk", "goawk", "busybox-awk", "frawk"]),
    fam("dplyr against data.table (both through rush)", ["rush-run-dplyr", "rush-run-datatable"]),
    fam("xsv and its successors", ["xsv", "qsv", "xan"]),
    fam("The SQL engines", ["duckdb", "polars", "datafusion", "clickhouse", "sqlite3", "csvq"]),
  ].filter(Boolean);
  if (fams.length) out.push(card(`Within families, at ${fmtRows(L)} rows`, ...fams));

  // 10. Correctness
  const mq = d3.group(D.messy, (x) => x.tool);
  const failing = [...mq].filter(([, rows]) => rows.some((r) => BAD.has(r.status)));
  out.push(card(D.text.correctness.title, D.text.correctness.paragraphs.map((x) => p(richText(x)))));

  // 11. What to take away
  const half = Math.ceil(dataTasks.length / 2);
  const kinds = d3.groups(D.tools, (t) => t.kind).map(([kind, ts]) => {
    const r = rankAt(L, D.tools.map((t) => t.id)).filter((x) => x.n >= half && ts.some((t) => t.id === x.id));
    return r.length ? {kind, id: r[0].id, gm: r[0].gm} : null;
  }).filter(Boolean);
  const notCsv = failing.map(([id]) => id);
  out.push(card("What to take away",
    h("ul", {},
      st.length ? h("li", {}, `For small files and many short commands, startup decides: `, list(st.slice(0, 3).map((x) => [tl(x.id), ` (${fmtTime(x.v)})`])), ` start fastest.`) : null,
      rL.length ? h("li", {}, `At ${fmtRows(L)} rows the strongest all-round results come from `, list(rL.slice(0, 3).map((x) => tl(x.id))),
        `. Check "Tasks solved" before choosing one: a tool that ranks high may not do the task you need.`) : null,
      kinds.length ? h("li", {}, `Best of each kind at ${fmtRows(L)} rows, among tools that solve at least ${half} of the ${dataTasks.length} tasks: `,
        list(kinds.map((x) => [x.kind, ": ", tl(x.id)])), ".") : null,
      notCsv.length ? h("li", {}, `If your files have quoted fields, line breaks inside fields or a byte-order mark, look up your tool in the `,
        h("a", {href: link("correctness")}, "messy-CSV check"), ` first: ${notCsv.length} of ${mq.size} tools give a wrong answer on at least one such quirk, without an error.`) : null,
      st.some((x) => x.v > 0.1) ? h("li", {}, `Tools that start slowly (`, list(st.filter((x) => x.v > 0.1).map((x) => tl(x.id))),
        `) are a poor fit for loops over many small files, and can still be reasonable for one large file.`) : null)));

  // 12. Limits
  out.push(card("What this data doesn't show",
    h("ul", {},
      h("li", {}, `One machine (${shortCpu(D.machine.cpu?.host_model || D.machine.cpu?.model)}), CPU only, warm file cache. Other hardware, a cold cache or a network drive can change the order.`),
      hybridNote() ? h("li", {}, hybridNote().text) : null,
      h("li", {}, "Synthetic, clean data with 11 columns. Wide files, long text fields or unusual encodings are not covered, beyond the small messy-CSV check."),
      h("li", {}, "Idiomatic commands as written here. A tool's author may know a faster way; contributions are welcome."),
      h("li", {}, "Default settings. Tuning (more memory, other thread counts, indexes, a database file instead of CSV) is left out on purpose."))));

  show(h("h1", {}, "Conclusions"),
    h("p", {class: "lede"}, `Computed from the results of this machine, with wall time and default threads unless a section says otherwise. `,
      `Every statement links to the tool or task it is based on.`), ...out);
}

// ---- router ----------------------------------------------------------------------------------
function render() {
  hideTip();
  renderScenario();
  $("#filters").hidden = state.view !== "overview";
  view.dataset.view = state.view;
  ({overview: viewOverview, task: viewTask, tool: viewTool, correctness: viewCorrectness, conclusions: viewConclusions, about: viewAbout})[state.view]();
}

// Light or dark: as the system, until the reader chooses; the choice is kept in this browser.
function themeToggle() {
  const root = document.documentElement, button = $("#theme");
  const set = (theme) => { root.dataset.theme = theme; button.textContent = theme === "dark" ? "Light mode" : "Dark mode"; };
  const saved = () => { try { return localStorage.getItem("theme"); } catch { return null; } };
  set(root.dataset.theme);
  button.addEventListener("click", () => {
    set(root.dataset.theme === "dark" ? "light" : "dark");
    try { localStorage.setItem("theme", root.dataset.theme); } catch { /* then only for this visit */ }
    render();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", (e) => { if (!saved()) { set(e.matches ? "dark" : "light"); render(); } });
}

async function main() {
  INDEX = await (await fetch("data.json", {cache: "no-cache"})).json();
  readHash();
  await loadRun();
  render();
  addEventListener("hashchange", async () => {
    const v = state.view;
    readHash();
    await loadRun();
    render();
    if (v !== state.view || (state.view === "about" && !state.arg)) scrollTo(0, 0);
    toCard();
  });
  themeToggle();
  stickyScenario();
  toCard();
}
// #/about/faq, #/about/data and #/about/reproduce: scroll to that card, below the sticky bars.
function toCard() {
  if (state.view !== "about" || !["faq", "data", "reproduce"].includes(state.arg)) return;
  const el = $(`#${state.arg}`), bar = $(".scenario");
  if (el) scrollTo(0, el.getBoundingClientRect().top + scrollY - bar.getBoundingClientRect().bottom - 12);
}
main().catch((e) => { show(h("p", {}, `Could not load the results: ${e.message}`)); console.error(e); });
