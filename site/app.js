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
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

// ---- formatting ---------------------------------------------------------------
function fmtTime(s) {
  if (s === null || s === undefined || !isFinite(s)) return "";
  if (s < 1e-3) return `${(s * 1e6).toPrecision(3)} µs`;
  if (s < 1) return `${(s * 1e3).toPrecision(3)} ms`;
  if (s < 60) return `${s.toPrecision(3)} s`;
  return `${(s / 60).toPrecision(3)} min`;
}
function fmtBytes(b) {
  if (!isFinite(b)) return "";
  const mib = b / 1048576;
  return mib < 1024 ? `${mib.toPrecision(3)} MiB` : mib < 1048576 ? `${(mib / 1024).toPrecision(3)} GiB` : `${(mib / 1048576).toPrecision(3)} TiB`;
}
const fmtRows = (n) => n >= 1e6 ? `${n / 1e6}M` : n >= 1e3 ? `${n / 1e3}K` : `${n}`;
const fmtRatio = (r) => r < 10 ? r.toFixed(1) : r < 1000 ? r.toFixed(0) : d3.format(".2s")(r).replace("k", "K");
// Ticks for a log axis: 1-2-5 when it spans little, fewer as it widens.
function logTicks(lo, hi) {
  const span = hi / lo, steps = span < 30 ? [1, 2, 5] : span < 1000 ? [1, 3] : [1];
  const out = [];
  for (let e = Math.floor(Math.log10(lo)) - 1; e <= Math.ceil(Math.log10(hi)) + 1; e++)
    for (const b of steps) { const v = b * 10 ** e; if (v >= lo / 1.2 && v <= hi * 1.2) out.push(v); }
  return out;
}
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

const METRICS = {
  wall: {key: "median", label: "Wall-clock time", fmt: fmtTime, ci: true},
  cpu: {key: "cpu", label: "CPU time (user + system)", fmt: fmtTime, ci: false},
  rss: {key: "rss", label: "Peak memory", fmt: fmtBytes, ci: false},
};
const BAD = new Set(["wrong", "error", "timeout", "oom"]);

// ---- state ----------------------------------------------------------------------
// INDEX: the machines and their runs (data.json). D: the run of the chosen machine.
let INDEX, D, cellIndex, toolsById, tasksById, sizes, dataTasks;
const runs = new Map();  // file -> Promise of the run's data
const state = {view: "overview", arg: null, machine: null, size: null, mode: "multi", metric: "wall", kinds: null, relSelected: false, dotLabels: true, hl: null};

function readHash() {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
  const [v, arg] = (path || "overview").split("/");
  const q = new URLSearchParams(query || "");
  state.view = ["overview", "task", "tool", "correctness", "about"].includes(v) ? v : "overview";
  state.arg = arg ? decodeURIComponent(arg) : null;
  state.machine = INDEX.runs.some((r) => r.machine === q.get("machine")) ? q.get("machine") : INDEX.runs[0].machine;
  state.size = +(q.get("size") || 0);  // checked against the run's sizes once it is loaded
  state.mode = q.get("mode") === "single" ? "single" : "multi";
  state.metric = METRICS[q.get("metric")] ? q.get("metric") : "wall";
}
async function loadRun() {
  const entry = INDEX.runs.find((r) => r.machine === state.machine);
  if (!runs.has(entry.file)) runs.set(entry.file, fetch(entry.file).then((r) => r.json()));
  D = await runs.get(entry.file);
  D.tasks = INDEX.tasks;
  D.entry = entry;
  cellIndex = new Map(D.cells.map((c) => [key(c.tool, c.task, c.size, c.mode), c]));
  toolsById = new Map(D.tools.map((t) => [t.id, t]));
  tasksById = new Map(D.tasks.map((t) => [t.id, t]));
  sizes = [...new Set(D.cells.filter((c) => c.task !== "t00_one").map((c) => c.size))].sort((a, b) => a - b);
  dataTasks = D.tasks.filter((t) => t.id !== "t00_one");
  if (!sizes.includes(state.size)) state.size = sizes.at(-1);
  if (state.kinds) state.kinds = new Set([...state.kinds].filter((k) => D.tools.some((t) => t.kind === k)));
  if (state.kinds && !state.kinds.size) state.kinds = null;
}
function link(v, arg, extra = {}) {
  const q = new URLSearchParams({machine: state.machine, size: state.size, mode: state.mode, metric: state.metric, ...extra});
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
const relSelected = () => state.view === "overview" && state.relSelected && !!state.kinds;
const basePool = () => relSelected() ? shownTools() : D.tools;
const fastestName = () => relSelected() ? "the fastest selected tool" : "the fastest";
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
const pending = (tool, task, c) => !c && (toolsById.get(tool)?.tasks || []).includes(task);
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
const shownTools = () => D.tools.filter((t) => !state.kinds || state.kinds.has(t.kind));

// ---- color ---------------------------------------------------------------------------
function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
function heatColor(r, hi) {
  const ramp = css("--ramp").split(",").map((s) => s.trim());
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const stops = dark ? [...ramp].reverse().slice(1) : ramp;
  const t = Math.min(1, Math.log(r) / Math.log(hi));
  return d3.piecewise(d3.interpolateRgb, stops)(Math.max(0, t));
}
function inkOn(bg) {
  const c = d3.color(bg);
  const l = (0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b) / 255;
  return l < 0.55 ? "#ffffff" : "#0b0b0b";
}

// ---- interface: how a cell talks to its tool ------------------------------------------------
// A cell runs another engine than the tool's own commands (qsv's sqlp, csvkit's csvsql, ...).
const otherEngine = (c) => !!(c && c.interface && toolsById.get(c.tool)?.interface && c.interface !== toolsById.get(c.tool).interface);
// Whether a tool's cells in this run use its SQL subcommand at all (not only whether it has one).
const usesSql = (t) => !!t.sql && D.cells.some((c) => c.tool === t.id && c.command && otherEngine(c));
const toolInterface = (t) => usesSql(t) ? `${t.interface}, and SQL (${t.sql.engine}) through ${t.sql.command.split(" ").filter((w) => !w.startsWith("-")).slice(0, 2).join(" ")}` : t.interface;

// ---- tooltip ---------------------------------------------------------------------------
function showTip(evt, nodes) {
  tip.replaceChildren(...nodes);
  tip.hidden = false;
  const pad = 14, r = tip.getBoundingClientRect();
  let x = evt.clientX + pad, y = evt.clientY + pad;
  if (x + r.width > innerWidth) x = evt.clientX - r.width - pad;
  if (y + r.height > innerHeight) y = evt.clientY - r.height - pad;
  tip.style.left = `${x}px`; tip.style.top = `${y}px`;
}
const hideTip = () => { tip.hidden = true; };
function cellTip(c) {
  const t = toolsById.get(c.tool), k = tasksById.get(c.task);
  const nodes = [h("div", {class: "k"}, `${t.label} · ${k.short} · ${fmtRows(c.size)} rows`)];
  if (c.status === "ok") {
    const m = METRICS[state.metric];
    nodes.push(h("div", {class: "v"}, m.fmt(value(c)), " ", h("span", {class: "k"}, `${fmtRatio(ratio(c))}× ${fastestName()}`)));
    if (m.ci) nodes.push(h("div", {class: "k"}, `95% CI ${fmtTime(c.ci_lo)} – ${fmtTime(c.ci_hi)}${c.ci_exact ? "" : " (range: too few runs)"} · ${plural(c.n, "run")}`));
    if (c.in_file_order === false) nodes.push(h("div", {class: "k"}, "Rows not in file order (allowed for this task)"));
  } else {
    nodes.push(h("div", {class: "v"}, c.status), c.detail ? h("div", {class: "k"}, c.detail.slice(0, 300)) : null);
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
    mc.partial ? null : h("p", {}, h("a", {href: `${meta.repo}/blob/main/${meta.run}/machine.json`}, "machine.json"),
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
function renderScenario() {
  const msel = $("#machine"), sel = $("#size");
  if (!msel.options.length) {
    for (const r of INDEX.runs) msel.append(h("option", {value: r.machine}, r.label));
    msel.disabled = INDEX.runs.length < 2;
    msel.addEventListener("change", () => { state.machine = msel.value; location.hash = link(state.view, state.arg); });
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
  document.querySelector(`input[name=mode][value=${state.mode}]`).checked = true;
  document.querySelector(`input[name=metric][value=${state.metric}]`).checked = true;
  $("#download").href = D.entry.file;
  const planned = D.meta.sizes_planned || [];
  const pending = planned.filter((z) => !sizes.includes(z));
  $("#banner").replaceChildren(h("strong", {}, pending.length ? "A run in progress. " : "Preliminary results. "),
    pending.length ? `Sizes up to ${fmtRows(sizes.at(-1))} rows are done; ${pending.map(fmtRows).join(", ")} rows are still to come. ` : "",
    "Please don't quote these numbers as final.");
  const m = D.meta;
  $("#setup").replaceChildren(
    `${machineSummary(D.machine)} · `,
    `${m.hyperfine} · ${plural(m.rounds, "round")}${m.schedule?.large && m.schedule.large_rounds !== m.rounds && sizes.some((z) => z >= m.schedule.large) ? ` (${m.schedule.large_rounds} from ${fmtRows(m.schedule.large)} rows)` : ""} · ${(m.started || "").slice(0, 10)} · image `,
    h("code", {}, (m.image || "").replace("sha256:", "").slice(0, 12)), " · ",
    h("a", {href: link("about")}, "full setup"));
  document.querySelectorAll(".top nav a").forEach((a) => {
    a.classList.toggle("active", a.dataset.view === state.view);
    a.href = link(a.dataset.view);
  });
}

// ---- views -----------------------------------------------------------------------------------
function viewOverview() {
  const m = METRICS[state.metric];
  const tools = ranked(shownTools());
  const kinds = [...new Set(D.tools.map((t) => t.kind))];
  const chips = h("div", {class: "chips", role: "group", "aria-label": "Kinds of tools"},
    h("button", {"aria-pressed": String(!state.kinds), onclick: () => { state.kinds = null; render(); }}, "All tools"),
    kinds.map((k) => h("button", {
      "aria-pressed": String(!!state.kinds && state.kinds.has(k)),
      onclick: () => {
        state.kinds = state.kinds || new Set();
        state.kinds.has(k) ? state.kinds.delete(k) : state.kinds.add(k);
        if (!state.kinds.size) state.kinds = null;
        render();
      }}, k)),
    h("label", {class: "toggle", title: state.kinds ? "" : "Select one or more kinds first"},
      h("input", {type: "checkbox", checked: state.relSelected, disabled: !state.kinds,
        onchange: (e) => { state.relSelected = e.target.checked; render(); }}),
      " Compare with the fastest of the selected tools"));

  // Leaderboard
  let sortKey = "score", asc = true;
  const table = h("table", {class: "data"});
  const cols = [
    {id: "rank", label: "#", num: true},
    {id: "tool", label: "Tool", sort: (t) => t.label},
    {id: "kind", label: "Kind", sort: (t) => t.kind},
    {id: "interface", label: "Interface", sort: (t) => toolInterface(t)},
    {id: "score", label: `Times slower than ${fastestName()} (geometric mean)`, sort: (t) => toolScore(t.id).gm ?? Infinity},
    {id: "solved", label: "Tasks solved", sort: (t) => -coverage(t.id).ok},
    {id: "startup", label: "Startup", num: true, sort: (t) => value(cell(t.id, "t00_one", sizes[0], "multi")) ?? Infinity},
    {id: "messy", label: "Messy CSV", num: true, sort: (t) => -messyScore(t.id).pass},
    {id: "version", label: "Version", sort: (t) => t.version},
  ];
  const maxLog = Math.log(d3.max(tools, (t) => toolScore(t.id).gm) || 2);
  function fill() {
    const col = cols.find((c) => c.id === sortKey);
    const rows = sortKey === "score" || !col.sort ? tools : [...tools].sort((a, b) => d3.ascending(col.sort(a), col.sort(b)));
    if (!asc) rows.reverse();
    const head = h("tr", {}, cols.map((c) => h("th", {
      class: [c.num ? "num" : "", c.sort ? "sortable" : "", c.id === sortKey ? "sorted" : "", c.id === sortKey && !asc ? "asc" : ""].join(" "),
      onclick: c.sort ? () => { asc = sortKey === c.id ? !asc : true; sortKey = c.id; fill(); } : null,
      scope: "col"}, c.label)));
    const body = rows.map((t, i) => {
      const s = toolScore(t.id), cov = coverage(t.id), ms = messyScore(t.id);
      const st = cell(t.id, "t00_one", sizes[0], "multi");
      const w = s.gm ? Math.max(2, 100 * Math.log(Math.max(s.gm, 1.0001)) / maxLog) : 0;
      return h("tr", {},
        h("td", {class: "num muted"}, i + 1),
        h("td", {}, h("a", {href: link("tool", t.id)}, t.label),
          t.url ? h("a", {href: t.url, class: "ext", title: `${t.label} website`, "aria-label": `${t.label} website`}, "↗") : null),
        h("td", {class: "muted"}, t.kind),
        h("td", {class: "muted", title: toolInterface(t)}, usesSql(t) ? `${t.interface} + SQL` : t.interface),
        h("td", {}, s.gm ? h("div", {class: "barcell"},
          h("span", {style: "min-width:3.2rem;text-align:right"}, `${fmtRatio(s.gm)}×`),
          h("span", {class: "bar-track"}, h("span", {class: "bar", style: `width:${w}%`})),
          h("small", {}, `over ${s.n}`)) : h("span", {class: "muted"}, "–")),
        h("td", {}, h("span", {class: "cov", title: `${cov.ok} correct, ${cov.bad} failed, ${cov.na} not supported`},
            h("span", {class: "ok", style: `width:${100 * cov.ok / dataTasks.length}%`}),
            h("span", {class: "bad", style: `width:${100 * cov.bad / dataTasks.length}%`})),
          " ", `${cov.ok}/${dataTasks.length}`, cov.bad ? h("span", {class: "status bad", style: "margin-left:.4rem"}, `✗ ${cov.bad}`) : null),
        h("td", {class: "num"}, st && st.status === "ok" ? fmtTime(st.median) : "–"),
        h("td", {class: "num"}, ms.total ? `${ms.pass}/${ms.total}` : "–"),
        h("td", {class: "muted", title: t.version_output || ""}, t.version || ""));
    });
    table.replaceChildren(h("thead", {}, head), h("tbody", {}, body));
  }
  fill();

  view.replaceChildren(
    h("h1", {}, "Command-line tools for CSV, benchmarked"),
    h("p", {class: "lede"}, `${D.tools.length} tools, ${dataTasks.length + 1} tasks, from ${fmtRows(sizes[0])} to ${fmtRows(sizes.at(-1))} rows. `,
      `Every answer is validated before it is timed. Showing ${m.label.toLowerCase()} at ${fmtRows(state.size)} rows, `,
      state.mode === "multi" ? "default threads." : "one thread."),
    h("div", {class: "card"},
      h("h2", {}, "Ranking"),
      h("p", {class: "muted"}, `Ranked by the geometric mean of each tool's time relative to ${relSelected() ? "the fastest of the selected tools" : "the fastest tool"}, per task, `,
        "over the tasks the tool solves. A tool that solves few tasks can rank high: read the ranking together with ",
        h("em", {}, "Tasks solved"), ". ", h("a", {href: link("about", "faq")}, "Why doesn't the first tool show 1.0×?"),
        " Startup is the time to print the value 1, which dominates at small sizes. ",
        "Messy CSV: quirks (of 8) for which every supported task was answered correctly."),
      chips, table),
    h("div", {class: "card"},
      h("h2", {}, "Every tool, every task"),
      heatLegend(), heatTable(tools)));
}

function heatLegend() {
  const ramp = css("--ramp").split(",").map((s) => s.trim());
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const stops = dark ? [...ramp].reverse().slice(1) : ramp;
  return h("div", {class: "legend"},
    h("span", {}, `Times slower than ${fastestName()}: 1 `, h("span", {class: "ramp", style: `background:linear-gradient(90deg,${stops.join(",")})`}), " 100+"),
    h("span", {}, h("span", {class: "swatch", style: "background:var(--empty)"}), "– not supported"),
    D.tools.some((t) => dataTasks.some((k) => pending(t.id, k.id, cell(t.id, k.id)))) ? h("span", {}, "… not measured yet (run in progress)") : null,
    h("span", {}, h("span", {class: "swatch", style: "background:color-mix(in srgb, var(--bad) 25%, var(--surface))"}), "✗ wrong, error or timeout"),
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
      if (pending(t.id, k.id, c)) return h("td", {class: "na pending", title: `${t.label}: ${k.short} not measured yet at this size`}, "…");
      if (!c || c.status === "unsupported") return h("td", {class: "na", title: `${t.label}: ${k.short} not supported`}, "–");
      if (c.status !== "ok") {
        const skipped = c.status === "skipped";  // failed at a smaller size: not a new failure
        const td = h("td", {class: `${skipped ? "na" : "bad"}${otherEngine(c) ? " alt" : ""}`, tabindex: 0}, skipped ? "·" : "✗");
        td.addEventListener("mousemove", (e) => showTip(e, cellTip(c)));
        td.addEventListener("mouseleave", hideTip);
        td.addEventListener("click", () => go("task", k.id));
        return td;
      }
      const r = ratio(c), bg = heatColor(r, hi);
      const td = h("td", {style: `background:${bg};color:${inkOn(bg)}`, class: otherEngine(c) ? "alt" : null, tabindex: 0}, fmtRatio(r));
      td.addEventListener("mousemove", (e) => showTip(e, cellTip(c)));
      td.addEventListener("mouseleave", hideTip);
      td.addEventListener("click", () => go("task", k.id));
      td.addEventListener("keydown", (e) => { if (e.key === "Enter") go("task", k.id); });
      return td;
    })));
  return h("table", {class: "heat"}, h("thead", {}, head), h("tbody", {}, rows));
}

function taskPicker(current) {
  const groups = d3.group(D.tasks, (t) => t.group);
  return h("div", {class: "picker"}, [...groups].flatMap(([g, ts]) => [
    h("span", {class: "group"}, g),
    ...ts.map((t) => h("a", {href: link("task", t.id), class: t.id === current ? "active" : ""}, t.short))]));
}

function viewTask() {
  const id = tasksById.has(state.arg) ? state.arg : D.tasks[1].id;
  const task = tasksById.get(id);
  const m = METRICS[state.metric];
  const size = id === "t00_one" ? sizes[0] : state.size;
  const cs = D.tools.map((t) => cell(t.id, id, size)).filter(Boolean);
  const ok = cs.filter((c) => c.status === "ok").sort((a, b) => value(a) - value(b));
  const other = cs.filter((c) => c.status !== "ok");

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
    chart = Plot.plot({
      width: Math.min(1100, view.clientWidth - 40), height: 40 + 26 * ok.length,
      marginLeft: 120, marginRight: state.dotLabels ? 180 : 40, style: {fontSize: "12px", background: "transparent"},
      x: {type: "log", label: `${m.label} (log scale) →`, grid: true, tickFormat: (d) => m.fmt(d),
        ticks: logTicks(d3.min(rows, (d) => m.ci ? Math.min(d.ci_lo, d.min) : d.v), d3.max(rows, (d) => m.ci ? Math.max(d.ci_hi, d.max) : d.v))},
      y: {domain: order, label: null},
      marks: [
        m.ci ? Plot.dot(pts, {x: "v", y: "label", r: 1.6, fill: "currentColor", fillOpacity: 0.22}) : null,
        m.ci ? Plot.ruleY(rows, {y: "label", x1: "ci_lo", x2: "ci_hi", stroke: css("--accent"), strokeWidth: 3, strokeLinecap: "round"}) : null,
        Plot.dot(rows, {x: "v", y: "label", r: 4.5, fill: css("--accent"), stroke: css("--surface"), strokeWidth: 1.5}),
        state.dotLabels ? Plot.text(rows, {x: (d) => m.ci ? Math.max(d.ci_hi, d.v) : d.v, y: "label", text: (d) => `${m.fmt(d.v)} · ${plural(d.n, "run")}${d.ci_exact ? "" : "*"}`, dx: 38, textAnchor: "start", fill: "currentColor"}) : null,
        Plot.tip(rows, Plot.pointerY({x: "v", y: "label", title: (d) =>
          `${d.label}: ${m.fmt(d.v)} (${fmtRatio(ratio(d))}× the fastest)` +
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
  const scaling = id === "t00_one" ? null : Plot.plot({
    width: Math.min(1100, view.clientWidth - 40), height: 380, marginLeft: 70, marginRight: 120,
    style: {fontSize: "12px", background: "transparent"},
    x: {type: "log", label: "Rows (log scale) →", ticks: sizes, tickFormat: fmtRows},
    y: {type: "log", label: `↑ ${m.label} (log scale)`, grid: true, tickFormat: (d) => m.fmt(d),
      ticks: scaleData.length ? logTicks(d3.min(scaleData, (d) => d.v), d3.max(scaleData, (d) => d.v)) : undefined},
    marks: [
      Plot.line(scaleData.filter((d) => d.tool !== hl), {x: "size", y: "v", z: "tool", stroke: css("--axis"), strokeWidth: 1.2}),
      Plot.line(scaleData.filter((d) => d.tool === hl), {x: "size", y: "v", stroke: css("--accent"), strokeWidth: 2.5}),
      Plot.dot(scaleData.filter((d) => d.tool === hl), {x: "size", y: "v", fill: css("--accent"), r: 4, stroke: css("--surface"), strokeWidth: 1.5}),
      Plot.text(scaleData.filter((d) => d.tool === hl && d.size === d3.max(scaleData.filter((e) => e.tool === hl), (e) => e.size)),
        {x: "size", y: "v", text: "label", dx: 8, textAnchor: "start", fill: "currentColor", fontWeight: 600}),
      Plot.tip(scaleData, Plot.pointer({x: "size", y: "v", title: (d) => `${d.label}: ${m.fmt(d.v)} at ${fmtRows(d.size)} rows`})),
    ],
  });

  // The Rosetta Stone: every tool's command.
  const cmds = h("table", {class: "data"},
    h("thead", {}, h("tr", {}, h("th", {}, "Tool"), h("th", {}, "Interface"), h("th", {}, "Command"))),
    h("tbody", {}, [...D.tools].sort((a, b) => a.label.localeCompare(b.label, "en", {sensitivity: "base"})).map((t) => {
      const c = cell(t.id, id, size);
      return h("tr", {}, h("td", {}, h("a", {href: link("tool", t.id)}, t.label)),
        h("td", {class: otherEngine(c) ? "" : "muted"}, c && c.command ? c.interface : ""),
        h("td", {class: "wrap"}, c && c.command ? h("span", {class: "cmd"}, c.command.replaceAll("/bench/data/", "")) : h("span", {class: "muted"}, "not supported")));
    })));

  view.replaceChildren(taskPicker(id), spec,
    h("div", {class: "card"},
      h("h2", {}, `${ok.length} of ${D.tools.length} tools, at ${fmtRows(size)} rows`),
      m.ci ? h("p", {class: "muted"}, "Dot: median of all timed runs, from all rounds (their number is next to it). Bar: its 95% confidence interval; ",
        "* = fewer than 6 runs, so the bar is their range. Faint dots: every individual run. ",
        h("a", {href: link("about")}, "How often each command runs")) : null,
      ok.length ? h("label", {class: "toggle"}, h("input", {type: "checkbox", checked: state.dotLabels,
        onchange: (e) => { state.dotLabels = e.target.checked; render(); }}), " Show the time and number of runs next to each tool") : null,
      h("figure", {class: "plot"}, chart), failed ? h("h3", {}, "Not timed") : null, failed),
    scaling ? h("div", {class: "card"}, h("h2", {}, "How it grows with the number of rows"),
      h("p", {}, "Highlight ", hlSel, h("span", {class: "muted"}, " (the other tools in gray; hover for names)")),
      h("figure", {class: "plot"}, scaling)) : null,
    h("div", {class: "card"}, h("h2", {}, "The command, for every tool"),
      h("p", {class: "muted"}, "Exactly what was timed (paths shortened). Implementations are idiomatic: what the tool's documentation would suggest."),
      cmds));
}

function toolPicker(current) {
  const groups = d3.group(D.tools, (t) => t.kind);
  return h("div", {class: "picker"}, [...groups].flatMap(([g, ts]) => [
    h("span", {class: "group"}, g),
    ...ts.map((t) => h("a", {href: link("tool", t.id), class: t.id === current ? "active" : ""}, t.label))]));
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
      cov.bad ? `, fails ${cov.bad}` : "", s.gm ? `; ${fmtRatio(s.gm)}× the fastest tool on average (geometric mean).` : ".",
      ms.total ? ` Messy CSV: ${ms.pass} of ${ms.total} quirks handled.` : ""),
    t.notes ? h("div", {class: "notes"}, h("h3", {}, "Notes"), t.notes.split("\n\n").map((p) => h("p", {}, p))) : null);

  // Per task: every size, with the selected one in bold.
  const table = h("table", {class: "data"},
    h("thead", {}, h("tr", {}, h("th", {}, "Task"), sizes.map((sz) => h("th", {class: "num"}, `${fmtRows(sz)} rows`)),
      h("th", {class: "num"}, "× fastest"), h("th", {}, "Interface"), h("th", {}, "Command"))),
    h("tbody", {}, D.tasks.map((k) => {
      const cur = cell(id, k.id);
      return h("tr", {},
        h("td", {}, h("a", {href: link("task", k.id)}, k.short)),
        sizes.map((sz) => {
          const c = cell(id, k.id, sz);
          if (k.id === "t00_one" && sz !== sizes[0]) return h("td", {});
          const inner = !c || c.status === "unsupported" ? h("span", {class: "muted"}, "–")
            : c.status !== "ok" ? h("span", {class: "status bad"}, c.status)
            : m.fmt(value(c));
          const td = h("td", {class: "num", style: sz === state.size ? "font-weight:600" : ""}, inner);
          if (c && c.status !== "unsupported") {
            td.addEventListener("mousemove", (e) => showTip(e, cellTip(c)));
            td.addEventListener("mouseleave", hideTip);
          }
          return td;
        }),
        h("td", {class: "num"}, cur && cur.status === "ok" ? `${fmtRatio(ratio(cur))}×` : ""),
        h("td", {class: otherEngine(cur) ? "" : "muted"}, cur && cur.command ? cur.interface : ""),
        h("td", {class: "wrap"}, cur && cur.command ? h("span", {class: "cmd"}, cur.command.replaceAll("/bench/data/", "")) : null));
    })));

  // Threads: default vs one thread, per task, at this size.
  let threads = null;
  if (t.multithreaded) {
    const rows = dataTasks.map((k) => ({k, a: cell(id, k.id, state.size, "multi"), b: cell(id, k.id, state.size, "single")}))
      .filter((r) => r.a?.status === "ok" && r.b?.status === "ok")
      .map((r) => ({task: r.k.short, multi: r.a.median, single: r.b.median}));
    if (rows.length) {
      threads = h("div", {class: "card"}, h("h2", {}, "Default threads vs one thread"),
        h("p", {class: "muted"}, `Wall-clock time at ${fmtRows(state.size)} rows. Filled: default threads. Open: pinned to one CPU, with the tool's own thread setting.`),
        h("figure", {class: "plot"}, Plot.plot({
          width: Math.min(1000, view.clientWidth - 40), height: 40 + 24 * rows.length, marginLeft: 150, marginRight: 60,
          style: {fontSize: "12px", background: "transparent"},
          x: {type: "log", label: "Wall-clock time (log scale) →", grid: true, tickFormat: fmtTime,
            ticks: logTicks(d3.min(rows, (r) => Math.min(r.multi, r.single)), d3.max(rows, (r) => Math.max(r.multi, r.single)))},
          y: {domain: rows.map((r) => r.task), label: null},
          marks: [
            Plot.ruleY(rows, {y: "task", x1: "multi", x2: "single", stroke: css("--axis"), strokeWidth: 2}),
            Plot.dot(rows, {x: "single", y: "task", r: 4.5, stroke: css("--accent"), strokeWidth: 2, fill: css("--surface")}),
            Plot.dot(rows, {x: "multi", y: "task", r: 4.5, fill: css("--accent")}),
            Plot.tip(rows, Plot.pointerY({x: "multi", y: "task", title: (d) => `${d.task}\ndefault: ${fmtTime(d.multi)}\none thread: ${fmtTime(d.single)} (${(d.single / d.multi).toFixed(2)}×)`})),
          ],
        })));
    }
  }

  view.replaceChildren(toolPicker(id), header,
    h("div", {class: "card"}, h("h2", {}, `${m.label}, per task and size`),
      h("p", {class: "muted"}, "Medians of all timed runs; hover for the confidence interval and number of runs. The selected size is in bold."),
      table),
    threads);
}

function viewCorrectness() {
  // Validation at the selected size.
  const tools = ranked(D.tools);
  const counts = tools.map((t) => {
    const cs = dataTasks.map((k) => cell(t.id, k.id)).filter(Boolean);
    const n = (s) => cs.filter((c) => c.status === s).length;
    return {t, ok: n("ok"), wrong: n("wrong"), error: n("error") + n("timeout") + n("oom"), skipped: n("skipped"), na: dataTasks.length - cs.filter((c) => c.status !== "unsupported").length};
  });
  const valTable = h("table", {class: "data"},
    h("thead", {}, h("tr", {}, ["Tool", "Correct", "Wrong", "Error / timeout", "Skipped", "Not supported"].map((s, i) => h("th", {class: i ? "num" : ""}, s)))),
    h("tbody", {}, counts.map((r) => h("tr", {},
      h("td", {}, h("a", {href: link("tool", r.t.id)}, r.t.label)),
      h("td", {class: "num"}, r.ok),
      h("td", {class: "num"}, r.wrong ? h("span", {class: "status bad"}, `✗ ${r.wrong}`) : "0"),
      h("td", {class: "num"}, r.error ? h("span", {class: "status bad"}, `✗ ${r.error}`) : "0"),
      h("td", {class: "num"}, r.skipped || "0"),
      h("td", {class: "num muted"}, r.na)))));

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

  view.replaceChildren(
    h("h1", {}, "Correctness"),
    h("p", {class: "lede"}, "Before anything is timed, every command runs once and its output is compared, value by value, ",
      "with a reference answer computed in DuckDB and cross-checked with an independent Polars implementation. ",
      "Numbers compare as numbers (relative tolerance 10⁻⁹; means need 5 significant digits), and missing values are never zero."),
    h("div", {class: "card"}, h("h2", {}, `Validation at ${fmtRows(state.size)} rows`),
      h("p", {class: "muted"}, "Skipped: failed or would exceed the time limit at a smaller size."), valTable),
    h("div", {class: "card"}, h("h2", {}, "Messy CSV"),
      h("p", {}, "The benchmark data is deliberately clean, so that tools that don't understand CSV can take part. ",
        "These small files have one real-world quirk each. They are validated, not timed. ",
        "Each cell: tasks answered correctly, of those the tool supports (count, select, two filters, group by, distinct)."),
      h("div", {class: "legend"},
        h("span", {}, h("span", {class: "swatch", style: "background:var(--good)"}), "✓ all correct"),
        h("span", {}, h("span", {class: "swatch", style: "background:var(--bad)"}), "✗ at least one wrong answer or error")),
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
  const rule = s.max_runs ? h("table", {class: "data"},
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
  return h("div", {class: "card"}, h("h2", {}, "How often each command runs"),
    h("p", {}, "A ", h("em", {}, "cell"), " is one tool doing one task, at one size, with default threads or one thread. ",
      "A ", h("em", {}, "round"), " is one pass over every cell of a size, in a newly shuffled order. In each round, hyperfine ",
      "first runs the command a few times without timing it (warmup: the file is then in the page cache), and then times it ",
      `several times in a row. This run has ${plural(m.rounds, "round")} per size.${large} Rounds of the same size are hours apart, `,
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

// Frequently asked questions. The first answer uses the numbers of the current scenario.
function faqCard() {
  const tools = ranked(D.tools), top = tools[0], s = toolScore(top.id);
  const solved = dataTasks.filter((t) => ratio(cell(top.id, t.id)));
  const fastestOn = solved.filter((t) => ratio(cell(top.id, t.id)) === 1).length;
  const worst = solved.map((t) => ({t, r: ratio(cell(top.id, t.id))})).sort((a, b) => b.r - a.r)[0];
  const second = tools[1] ? toolScore(tools[1].id) : null;
  const scen = `at ${fmtRows(state.size)} rows, ${state.mode === "multi" ? "default threads" : "one thread"}, ${METRICS[state.metric].label.toLowerCase()}`;
  const qa = [
    ["Why doesn't the first tool in the ranking show 1.0×?",
      [`Because its number is not "times slower than the first tool". For every task, each tool is compared with the fastest tool `,
       `for that task, and the ranking is the geometric mean of those ratios over the tasks the tool solves. A tool only gets 1.0× `,
       `if it is the fastest at every task it does, and none is.`],
      s.gm ? [`Right now (${scen}): ${top.label} ranks first with ${fmtRatio(s.gm)}×. It is the fastest at ${fastestOn} of the `,
       `${solved.length} tasks it solves; further from the fastest at others`,
       worst && worst.r > 1 ? ` (most at ${worst.t.short}: ${fmtRatio(worst.r)}× the fastest tool for it)` : "", `. `,
       second && second.gm ? `${tools[1].label} comes second with ${fmtRatio(second.gm)}×. ` : "",
       `So read ${fmtRatio(s.gm)}× as "on average ${Math.round((s.gm - 1) * 100)}% slower than the best tool for each job".`] : null],
    ["What does a number in the heatmap mean?",
      [`How many times slower the tool is than the fastest tool for that task, at the chosen size, threads and metric: 1.0 is the fastest. `,
       `Hover over a cell for the time itself, its confidence interval, the number of runs and the exact command. On the overview, `,
       `"Compare with the fastest of the selected tools" makes 1.0 the fastest of the kinds you selected instead.`]],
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
       `process fast only show their strength on large files. Use the Rows menu, and the "How it grows" charts on the task pages.`]],
    ["What does \"one thread\" mean?",
      [`Multi-threaded tools also run pinned to one CPU (a performance core), with their own thread setting at 1. The difference `,
       `with default threads shows how much a tool gains from more cores. Single-threaded tools run only once.`]],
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

function viewAbout() {
  const m = D.meta;
  const rows = [
    ["Run", h("a", {href: `${m.repo}/tree/main/${m.run}`}, m.run)],
    ["Started", m.started],
    ["Run by", m.github && !["anonymous", "ci"].includes(m.github) ? h("a", {href: `https://github.com/${encodeURIComponent(m.github)}`}, m.github) : (m.github || "anonymous")],
    ["Machine", machineSummary(D.machine)], ["Platform", m.platform],
    ["Memory limit", m.memory_limit && m.memory_limit !== "max" ? fmtBytes(+m.memory_limit) : m.memory_limit],
    ["Container image", h("code", {}, m.image)], ["Code", h("a", {href: `${m.repo}/commit/${m.git}`}, m.git)],
    ["Timer", m.hyperfine], ["Rounds", m.rounds], ["Timeout per run", `${m.timeout} s`], ["Shuffle seed", m.seed],
    ["Messy-CSV check", m.messy_run],
  ];
  const merged = (m.merged || []).map((x) => h("li", {}, `${x.tools.join(", ")}: rerun ${x.from} (${x.at}) with image `,
    h("code", {}, (x.image || "").replace("sha256:", "").slice(0, 12)), ", merged into this run."));
  view.replaceChildren(
    h("h1", {}, "How this was measured"),
    h("div", {class: "grid2"},
      h("div", {class: "card"}, h("h2", {}, "Setup"), h("dl", {class: "meta"}, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v ?? "")])),
        merged.length ? [h("h3", {}, "Reruns merged into this run"), h("ul", {}, merged)] : null),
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
    faqCard(),
    runsCard(m),
    machineCard(D.machine, m),
    h("div", {class: "card"}, h("h2", {}, "Reproduce it"),
      h("p", {}, "Everything runs in one container image with every tool pinned. With Docker (or Podman) and ", h("code", {}, "just"), ":"),
      h("pre", {class: "sql"}, "git clone https://github.com/jeroenjanssens/csv-cli-bench\ncd csv-cli-bench\njust validate   # check every command on small data, in minutes\njust all        # everything: build, generate, validate, time, report"),
      h("p", {}, "The raw data behind this page: ", h("a", {href: D.entry.file}, D.entry.file), ", and every run in ",
        h("a", {href: `${m.repo}/tree/main/${m.run}`}, m.run), ".")),
    h("div", {class: "card"}, h("h2", {}, "Caveats"), h("ul", {},
      INDEX.runs.length > 1 ? h("li", {}, "Each machine is its own run, with its own tools and settings: compare tools on one machine, not one machine against another.") : null,
      /WSL/.test(D.machine.os?.virtualization || "") ? h("li", {}, `${shortCpu(D.machine.cpu?.host_model || D.machine.cpu?.model)} under WSL2: Windows decides which physical core runs each of Linux's CPUs, so pinning to one CPU doesn't pin to one core. That adds variance, most of all on a CPU with P- and E-cores.`)
        : D.machine.os?.virtualization && D.machine.os.virtualization !== "none" ? h("li", {}, `A virtual machine (${D.machine.os.virtualization}): the hypervisor decides which physical core runs each of Linux's CPUs.`) : null,
      h("li", {}, "Up to 100,000 rows, startup time decides most rankings. Large files are where engines differ; those sizes come in the full run."),
      h("li", {}, "The data is synthetic and clean. Real files are messier: see Correctness."))));
}

// ---- router ----------------------------------------------------------------------------------
function render() {
  hideTip();
  renderScenario();
  ({overview: viewOverview, task: viewTask, tool: viewTool, correctness: viewCorrectness, about: viewAbout})[state.view]();
}

async function main() {
  INDEX = await (await fetch("data.json")).json();
  readHash();
  await loadRun();
  render();
  addEventListener("hashchange", async () => {
    const v = state.view;
    readHash();
    await loadRun();
    render();
    if (v !== state.view) scrollTo(0, 0);
    toFaq();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
  stickyScenario();
  toFaq();
}
// #/about/faq: scroll to the questions, below the sticky bars.
function toFaq() {
  if (state.view !== "about" || state.arg !== "faq") return;
  const el = $("#faq"), bar = $(".scenario");
  if (el) scrollTo(0, el.getBoundingClientRect().top + scrollY - bar.getBoundingClientRect().bottom - 12);
}
main().catch((e) => { view.replaceChildren(h("p", {}, `Could not load the results: ${e.message}`)); console.error(e); });
