/* Pocket Huddle: static, offline-capable phone app. All data is synthetic and precomputed by `python run_all.py`. */
"use strict";

const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (v, d = 1) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const num = (v, d = 0) => (v == null ? "–" : Number(v).toFixed(d));
const parseDate = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const iso = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
const fmtDay = (s, opts = { weekday: "short", month: "short", day: "numeric" }) => parseDate(s).toLocaleDateString("en-US", opts);
const fmtWeek = (s) => parseDate(s).toLocaleDateString("en-US", { month: "short", day: "numeric" });
const weekStart = (s) => { const d = parseDate(s); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return iso(d); };

const MOD = { in_person: "In-person", video: "Video", audio: "Audio-only" };
const MOD_SHORT = { in_person: "In-person", video: "Video", audio: "Audio" };
const TYPE = { chronic_followup: "Chronic follow-up", acute: "Acute", preventive: "Preventive", new_patient: "New patient" };
const TABS = ["today", "yesterday", "trends", "about"];

const state = { meta: null, clinic: "C05", date: null, tab: "today", filter: "action", reveal: false, showAll: false, cache: {} };

/* ---------------- data ---------------- */
async function getJSON(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}
async function clinicData(id) {
  if (!state.cache[id]) state.cache[id] = getJSON(`data/clinic_${id}.json`);
  return state.cache[id];
}
const clinicMeta = (id) => state.meta.clinics.find((c) => c.clinic_id === id);
const provider = (i) => state.meta.providers[i];

/* ---------------- url state ---------------- */
function readURL() {
  const q = new URLSearchParams(location.search);
  const ids = state.meta.clinics.map((c) => c.clinic_id);
  if (ids.includes(q.get("clinic"))) state.clinic = q.get("clinic");
  const d = q.get("date");
  state.date = d && state.meta.demo_dates.includes(d) ? d : state.meta.default_date;
  const t = location.hash.slice(1);
  if (TABS.includes(t)) state.tab = t;
}
function writeURL() {
  const q = new URLSearchParams({ clinic: state.clinic, date: state.date });
  history.replaceState(null, "", `?${q}#${state.tab}`);
}

/* ---------------- chrome ---------------- */
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), 1800);
}
function renderChrome() {
  const c = clinicMeta(state.clinic);
  $("#clinicName").textContent = c.clinic_name;
  $("#clinicSub").textContent = `${c.clinic_id} · ${c.setting} · synthetic demo`;
  $("#clinicChips").innerHTML = state.meta.clinics.map((x) =>
    `<button class="chip" data-clinic="${x.clinic_id}" aria-pressed="${x.clinic_id === state.clinic}">${esc(x.short_name)} <small>${x.clinic_id}</small></button>`).join("");
  const chips = $("#clinicChips"), active = $(`.chip[data-clinic="${state.clinic}"]`);
  if (active) chips.scrollLeft = active.offsetLeft - chips.offsetLeft - (chips.clientWidth - active.offsetWidth) / 2;
  const input = $("#demoDate");
  input.value = state.date;
  const dates = state.meta.demo_dates;
  $("#prevDay").disabled = state.date === dates[0];
  $("#nextDay").disabled = state.date === dates[dates.length - 1];
  document.querySelectorAll(".tab").forEach((b) => {
    if (b.dataset.tab === state.tab) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  document.querySelectorAll(".screen").forEach((s) => { s.hidden = s.dataset.tab !== state.tab; });
}

/* ---------------- Today ---------------- */
function reasons(a) {
  const r = [];
  if (a.prior_ns > 0) r.push(`<b>${a.prior_ns} no-show${a.prior_ns > 1 ? "s" : ""}</b> in the past year (strongest driver)`);
  if (a.lead >= 14) r.push(`Booked <b>${a.lead} days</b> ago (long lead time raises risk)`);
  else if (a.lead <= 3) r.push(`Booked only ${a.lead} day${a.lead === 1 ? "" : "s"} ago (lowers risk)`);
  if (a.mod === "in_person") r.push("In-person visit (virtual visits are missed less often)");
  else r.push(`${MOD[a.mod]} visit (lowers risk vs in-person)`);
  if (a.payer === "Medicaid" || a.payer === "Self-pay") r.push(`${a.payer} patients miss more often: offer transport or a virtual option`);
  if (a.age === "18-44") r.push("Age 18-44 group has a higher no-show rate");
  if (state.clinic === "C05") r.push("Riverbend's baseline no-show rate is the network's highest");
  if (a.type === "new_patient") r.push("New-patient visits are missed slightly more often");
  return r;
}
function apptRow(a, i) {
  const p = provider(a.prov);
  const outcome = state.reveal ? `<span class="outcome ${a.outcome}">${a.outcome === "no_show" ? "No-show" : "Arrived"}</span>` : "";
  return `<li class="appt" data-i="${i}">
    <button aria-expanded="false">
      <span class="time">${a.time}<small>${p.role}</small></span>
      <span class="who">
        <b>${esc(a.patient)}</b> <span class="muted small">${esc(a.age)} · ${esc(a.payer)}</span>${outcome}
        <div class="meta"><span class="mod ${a.mod}">${MOD_SHORT[a.mod]}</span>${TYPE[a.type]} · ${esc(p.provider_name)}</div>
        <div class="act ${a.action}">${esc(state.meta.action_text[a.action])}</div>
      </span>
      <span class="badge ${a.tier}">${Math.round(a.p * 100)}%<small>${a.tier === "medium" ? "med" : a.tier}</small></span>
    </button>
    <div class="why">Why this score:<ul>${reasons(a).map((x) => `<li>${x}</li>`).join("")}</ul>
      Lead time ${a.lead} d · prior no-shows ${a.prior_ns} · predicted no-show ${pct(a.p)}</div>
  </li>`;
}
async function renderToday() {
  const data = await clinicData(state.clinic);
  const day = data.days[state.date];
  const el = $("#screen-today");
  if (!day || !day.summary.template_slots) {
    el.innerHTML = `<h2>Today · ${fmtDay(state.date)}</h2><div class="card"><p class="empty">No provider sessions at ${esc(clinicMeta(state.clinic).short_name)} today. Check Yesterday and Trends, or pick another date.</p></div>`;
    return;
  }
  const cols = data.appt_cols;
  const appts = day.appts.map((r) => Object.fromEntries(cols.map((c, j) => [c, r[j]])));
  const s = day.summary;
  const nAct = appts.filter((a) => a.action !== "none").length;
  const counts = appts.reduce((m, a) => ((m[a.action] = (m[a.action] || 0) + 1), m), {});
  let list = [...appts].sort((a, b) => b.p - a.p);
  if (state.filter === "action") list = list.filter((a) => a.action !== "none");
  if (state.filter === "high") list = list.filter((a) => a.tier === "high");
  if (state.filter === "all") list = [...appts];
  const LIMIT = 8;
  const shown = state.showAll ? list : list.slice(0, LIMIT);
  const caught = appts.filter((a) => a.outcome === "no_show");
  const caughtFlag = caught.filter((a) => a.tier !== "low").length;
  const m = s.mods, tot = s.booked || 1;
  el.innerHTML = `
    <h2>Today · ${fmtDay(state.date)}</h2>
    <p class="lede">8am huddle for ${esc(clinicMeta(state.clinic).short_name)}. Scores come from a model trained only on earlier dates.</p>
    <div class="stats">
      <div class="stat"><b>${s.booked}</b><span>booked of ${s.template_slots}</span></div>
      <div class="stat"><b>${s.open}</b><span>open slots</span></div>
      <div class="stat"><b>${pct(s.virtual_share, 0)}</b><span>virtual</span></div>
      <div class="stat"><b>${num(s.expected_no_shows, 1)}</b><span>expected no-shows</span></div>
    </div>
    <div class="card">
      <div class="row"><h3 style="margin:0">Schedule mix</h3><span class="small muted">${s.tiers.high} high · ${s.tiers.medium} med · ${s.tiers.low} low risk</span></div>
      <div class="modbar" role="img" aria-label="In-person ${m.in_person}, video ${m.video}, audio-only ${m.audio}">
        <i style="width:${(100 * m.in_person) / tot}%;background:var(--inp)"></i><i style="width:${(100 * m.video) / tot}%;background:var(--vid)"></i><i style="width:${(100 * m.audio) / tot}%;background:var(--aud)"></i>
      </div>
      <div class="legend"><span style="--c:var(--inp)">In-person ${m.in_person}</span><span style="--c:var(--vid)">Video ${m.video}</span><span style="--c:var(--aud)">Audio-only ${m.audio}</span>${s.cancelled ? `<span class="muted">${s.cancelled} cancelled earlier</span>` : ""}</div>
    </div>
    <div class="callout">Expect about <b>${num(s.expected_no_shows, 1)} no-shows</b> today. Suggested: ${[
      counts.double_book && `<b>${counts.double_book}</b> double-book${counts.double_book > 1 ? "s" : ""}`,
      (counts.offer_video || 0) + (counts.reminder_call || 0) && `<b>${(counts.offer_video || 0) + (counts.reminder_call || 0)}</b> calls`,
      counts.text_reminder && `<b>${counts.text_reminder}</b> texts`,
    ].filter(Boolean).join(", ") || "no outreach"}.</div>
    <div class="card">
      <h3>Appointments by no-show risk</h3>
      <div class="seg" role="group" aria-label="Filter appointments">
        <button data-filter="action" aria-pressed="${state.filter === "action"}">To act on ${nAct}</button>
        <button data-filter="high" aria-pressed="${state.filter === "high"}">High ${s.tiers.high}</button>
        <button data-filter="all" aria-pressed="${state.filter === "all"}">All ${appts.length}</button>
      </div>
      <label class="toggle"><span>Show what actually happened <span class="muted small">(demo check)</span></span><input type="checkbox" class="switch" id="reveal" ${state.reveal ? "checked" : ""}></label>
      ${state.reveal ? `<p class="small muted" style="margin:0 0 6px">${caught.length} no-shows today; ${caughtFlag} of them were flagged high or medium.</p>` : ""}
      ${shown.length ? `<ul class="appts">${shown.map((a) => apptRow(a, appts.indexOf(a))).join("")}</ul>` : `<p class="empty">Nothing in this filter.</p>`}
      ${list.length > LIMIT ? `<button class="more" id="more">${state.showAll ? "Show fewer" : `Show all ${list.length}`}</button>` : ""}
    </div>
    <div class="card">
      <h3>Open slots to fill · ${s.open}</h3>
      ${day.open_slots.length ? `<ul class="slots">${day.open_slots.map((g) => `<li>
          <div class="row"><b class="small">${esc(g.provider)}</b><span class="small muted">${g.half}</span></div>
          <div class="times">${g.times.map((t) => `<span>${t}</span>`).join("")}</div>
          <div class="small muted">${esc(g.tip)}</div></li>`).join("")}</ul>` : `<p class="empty">Fully booked today.</p>`}
    </div>`;
}

/* ---------------- Yesterday ---------------- */
function fmtKpi(k, v) {
  const f = state.meta.targets[k].fmt;
  return f === "pct" ? pct(v) : f === "days" ? `${num(v, 1)} d` : num(v, 0);
}
function kpiCard(k, x, wide) {
  const t = state.meta.targets[k];
  const up = t.dir === "up";
  const meets = x.value == null || x.target == null ? null : up ? x.value >= x.target : x.value <= x.target;
  const delta = x.value == null || x.avg4w == null ? null : x.value - x.avg4w;
  const better = delta == null ? null : up ? delta > 0 : delta < 0;
  const tiny = delta == null || Math.abs(delta) < (t.fmt === "pct" ? 0.002 : t.fmt === "days" ? 0.05 : 0.5);
  const dTxt = delta == null ? "–" : t.fmt === "pct" ? `${(Math.abs(delta) * 100).toFixed(1)} pts` : t.fmt === "days" ? `${Math.abs(delta).toFixed(1)} d` : Math.abs(delta).toFixed(0);
  return `<div class="kpi ${wide ? "wide" : ""}" style="--status:var(${meets == null ? "--line" : meets ? "--good" : "--bad"})" data-kpi="${k}">
    <div class="k-label">${esc(t.label)}</div>
    <div class="k-val">${fmtKpi(k, x.value)}</div>
    <div class="k-row"><span class="muted">Target ${up ? "≥" : "≤"} ${fmtKpi(k, x.target)}</span>
      <span class="pill ${meets == null ? "flat" : meets ? "good" : "bad"}">${meets == null ? "n/a" : meets ? "✓ Met" : "✕ Missed"}</span></div>
    <div class="k-row" style="margin-top:6px"><span class="muted">4-wk avg ${fmtKpi(k, x.avg4w)}</span>
      <span class="pill ${tiny ? "flat" : better ? "good" : "bad"}" aria-label="${delta == null ? "" : delta > 0 ? "up" : "down"} ${dTxt} vs 4-week average">${tiny ? "→ flat" : `${delta > 0 ? "▲" : "▼"} ${dTxt}`}</span></div>
  </div>`;
}
async function renderYesterday() {
  const data = await clinicData(state.clinic);
  const el = $("#screen-yesterday");
  const day = data.days[state.date];
  if (!day) { el.innerHTML = `<h2>Yesterday</h2><p class="empty">No data for this date.</p>`; return; }
  const y = day.yesterday;
  const keys = Object.keys(state.meta.targets);
  const missed = keys.filter((k) => { const x = y.kpis[k], up = state.meta.targets[k].dir === "up"; return x.value != null && x.target != null && (up ? x.value < x.target : x.value > x.target); });
  el.innerHTML = `
    <h2>Yesterday · ${fmtDay(y.date)}</h2>
    <p class="lede">Last working day before ${fmtDay(state.date, { month: "short", day: "numeric" })}, against target and the prior 4-week (20 working day) average.</p>
    <div class="callout">${missed.length ? `<b>${missed.length} of ${keys.length}</b> KPIs missed target: ${missed.map((k) => state.meta.targets[k].label.toLowerCase()).join(", ")}.` : `<b>All ${keys.length} KPIs</b> met target. Nice work.`}</div>
    <div class="kpis">
      ${keys.map((k, i) => kpiCard(k, y.kpis[k], i === 0)).join("")}
    </div>
    <p class="small muted" style="margin-top:12px">Completed-visit target = 78% of yesterday's ${y.template_slots} template slots. Days to next available = average booking lead time of routine in-person visits booked that day. Definitions live in <code>sql/kpi_daily.sql</code>.</p>`;
}

/* ---------------- Trends (vanilla SVG) ---------------- */
const W = 340, H = 150, PAD = { l: 34, r: 8, t: 10, b: 22 };
function scale(vals, target, zero) {
  const all = vals.flat().filter((v) => v != null).concat(target != null ? [target] : []);
  let lo = zero ? 0 : Math.min(...all), hi = Math.max(...all);
  if (hi === lo) hi = lo + 1;
  const pad = (hi - lo) * 0.12; hi += pad; if (!zero) lo = Math.max(0, lo - pad);
  return { lo, hi, y: (v) => PAD.t + (H - PAD.t - PAD.b) * (1 - (v - lo) / (hi - lo)) };
}
function axes(sc, labels, fmt, x) {
  const ticks = [sc.lo, (sc.lo + sc.hi) / 2, sc.hi];
  let g = ticks.map((t) => `<line class="grid" x1="${PAD.l}" x2="${W - PAD.r}" y1="${sc.y(t)}" y2="${sc.y(t)}"/><text x="${PAD.l - 4}" y="${sc.y(t) + 3}" text-anchor="end">${fmt(t)}</text>`).join("");
  labels.forEach((l, i) => { if (i % 3 === 0 || i === labels.length - 1) g += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${fmtWeek(l)}</text>`; });
  return g;
}
function lineChart(id, labels, series, { fmt, target, zero = false }) {
  const sc = scale(series.map((s) => s.values), target, zero);
  const x = (i) => PAD.l + ((W - PAD.l - PAD.r) * i) / Math.max(labels.length - 1, 1);
  let g = axes(sc, labels, fmt, x);
  if (target != null) g += `<line class="target" x1="${PAD.l}" x2="${W - PAD.r}" y1="${sc.y(target)}" y2="${sc.y(target)}"/><text x="${W - PAD.r}" y="${sc.y(target) - 4}" text-anchor="end">target ${fmt(target)}</text>`;
  for (const s of series) {
    const pts = s.values.map((v, i) => (v == null ? null : `${x(i).toFixed(1)},${sc.y(v).toFixed(1)}`)).filter(Boolean);
    g += `<polyline class="line" stroke="${s.color}" points="${pts.join(" ")}"/>`;
    const li = s.values.length - 1;
    if (s.values[li] != null) g += `<circle cx="${x(li)}" cy="${sc.y(s.values[li])}" r="3.5" fill="${s.color}"/>`;
  }
  g += `<line class="hover-line" x1="0" x2="0" y1="${PAD.t}" y2="${H - PAD.b}" visibility="hidden"/>`;
  return `<svg class="chart" id="${id}" viewBox="0 0 ${W} ${H}" role="img">${g}</svg>`;
}
function barChart(id, labels, stacks) {
  const totals = labels.map((_, i) => stacks.reduce((t, s) => t + (s.values[i] || 0), 0));
  const sc = scale([totals], null, true);
  const step = (W - PAD.l - PAD.r) / labels.length, bw = step * 0.66;
  const x = (i) => PAD.l + step * i + step / 2;
  let g = axes(sc, labels, (v) => Math.round(v), x);
  labels.forEach((_, i) => {
    let acc = 0;
    for (const s of stacks) {
      const v = s.values[i] || 0;
      const y1 = sc.y(acc + v), y0 = sc.y(acc);
      g += `<rect x="${x(i) - bw / 2}" y="${y1}" width="${bw}" height="${Math.max(0, y0 - y1)}" fill="${s.color}" rx="1.5"/>`;
      acc += v;
    }
  });
  g += `<line class="hover-line" x1="0" x2="0" y1="${PAD.t}" y2="${H - PAD.b}" visibility="hidden"/>`;
  return `<svg class="chart" id="${id}" viewBox="0 0 ${W} ${H}" role="img">${g}</svg>`;
}
function chartCard(id, title, nowTxt, svg, legend, tipFn) {
  chartCard.tips[id] = tipFn;
  return `<div class="card"><div class="chart-head"><h3>${title}</h3><span class="now">${nowTxt}</span></div>${svg}
    ${legend ? `<div class="legend" style="margin-top:4px">${legend}</div>` : ""}<div class="chart-tip" id="${id}-tip">Tap the chart for weekly values</div></div>`;
}
chartCard.tips = {};
function bindChartTips(n) {
  document.querySelectorAll(".chart").forEach((svg) => {
    const handler = (ev) => {
      const r = svg.getBoundingClientRect();
      const fx = ((ev.clientX - r.left) / r.width) * W;
      const i = Math.max(0, Math.min(n - 1, Math.round(((fx - PAD.l) / (W - PAD.l - PAD.r)) * (n - 1))));
      const isBar = svg.querySelector("rect");
      const xi = isBar ? PAD.l + ((W - PAD.l - PAD.r) / n) * (i + 0.5) : PAD.l + ((W - PAD.l - PAD.r) * i) / Math.max(n - 1, 1);
      const hl = svg.querySelector(".hover-line");
      hl.setAttribute("x1", xi); hl.setAttribute("x2", xi); hl.setAttribute("visibility", "visible");
      $(`#${svg.id}-tip`).innerHTML = chartCard.tips[svg.id](i);
    };
    svg.addEventListener("pointerdown", handler);
    svg.addEventListener("pointermove", (ev) => { if (ev.pointerType === "mouse" || ev.buttons) handler(ev); });
  });
}
async function renderTrends() {
  const data = await clinicData(state.clinic);
  const el = $("#screen-trends");
  const w = data.weekly, ws = weekStart(state.date);
  const idx = w.week_start.map((d, i) => [d, i]).filter(([d]) => d < ws).slice(-12).map(([, i]) => i);
  const pick = (col) => idx.map((i) => w[col][i]);
  const labels = pick("week_start"), n = labels.length;
  const last = (arr) => arr[arr.length - 1];
  const T = state.meta.targets;
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const C = { inp: css("--inp"), vid: css("--vid"), aud: css("--aud"), brand: css("--brand"), hi: css("--hi") };
  const wk = (i) => `Week of ${fmtWeek(labels[i])}`;
  const inP = pick("completed_in_person"), vid = pick("completed_video_only"), aud = pick("completed_audio_delivered"), comp = pick("completed");
  const nsI = pick("no_show_rate_in_person"), nsV = pick("no_show_rate_virtual"), ns = pick("no_show_rate");
  const util = pick("provider_utilization"), dna = pick("days_to_next_avail"), vs = pick("virtual_share"), fb = pick("video_fallback_rate");
  const p0 = (v) => `${Math.round(v * 100)}%`;
  el.innerHTML = `
    <h2>Trends · last ${n} weeks</h2>
    <p class="lede">${esc(clinicMeta(state.clinic).short_name)}, full weeks before ${fmtDay(state.date, { month: "short", day: "numeric" })}. Holiday weeks dip.</p>
    ${chartCard("c-visits", "Completed visits", num(last(comp)), barChart("c-visits", labels, [{ values: inP, color: C.inp }, { values: vid, color: C.vid }, { values: aud, color: C.aud }]),
      `<span style="--c:${C.inp}">In-person</span><span style="--c:${C.vid}">Video</span><span style="--c:${C.aud}">Audio-only (incl. fallbacks)</span>`,
      (i) => `${wk(i)}: <b>${comp[i]}</b> visits (${inP[i]} in-person, ${vid[i]} video, ${aud[i]} audio)`)}
    ${chartCard("c-ns", "No-show rate", pct(last(ns)), lineChart("c-ns", labels, [{ values: nsI, color: C.hi }, { values: nsV, color: C.vid }], { fmt: p0, target: T.no_show_rate.target, zero: true }),
      `<span style="--c:${C.hi}">In-person</span><span style="--c:${C.vid}">Virtual</span>`,
      (i) => `${wk(i)}: <b>${pct(ns[i])}</b> overall · in-person ${pct(nsI[i])} · virtual ${pct(nsV[i])}`)}
    ${chartCard("c-util", "Provider utilization", pct(last(util)), lineChart("c-util", labels, [{ values: util, color: C.brand }], { fmt: p0, target: T.provider_utilization.target }), "",
      (i) => `${wk(i)}: <b>${pct(util[i])}</b> of template slots completed`)}
    ${chartCard("c-dna", "Days to next available", `${num(last(dna), 1)} d`, lineChart("c-dna", labels, [{ values: dna, color: C.aud }], { fmt: (v) => v.toFixed(0), target: T.days_to_next_avail.target, zero: true }), "",
      (i) => `${wk(i)}: <b>${num(dna[i], 1)} days</b> average lead for routine in-person bookings`)}
    ${chartCard("c-vs", "Virtual share of visits", pct(last(vs)), lineChart("c-vs", labels, [{ values: vs, color: C.vid }], { fmt: p0, zero: true }), "",
      (i) => `${wk(i)}: <b>${pct(vs[i])}</b> of completed visits were video or audio-only`)}
    ${chartCard("c-fb", "Video → audio fallback", pct(last(fb)), lineChart("c-fb", labels, [{ values: fb, color: C.hi }], { fmt: p0, target: T.video_fallback_rate.target, zero: true }), "",
      (i) => `${wk(i)}: <b>${pct(fb[i])}</b> of video visits dropped to audio`)}`;
  bindChartTips(n);
}

/* ---------------- About ---------------- */
function renderAbout() {
  const m = state.meta.model;
  const tiers = m.tiers_holdout.map((t) => `<tr><td>${t.risk_tier[0].toUpperCase() + t.risk_tier.slice(1)}</td><td>${pct(t.share_of_appointments, 0)}</td><td>${pct(t.observed_no_show_rate)}</td><td>${pct(t.share_of_no_shows, 0)}</td></tr>`).join("");
  const factors = m.top_factors.map((f) => `<tr><td>${esc(f.label)}</td><td>${f.odds_ratio.toFixed(2)}×</td></tr>`).join("");
  $("#screen-about").innerHTML = `<div class="about">
    <h2>About this app</h2>
    <p class="lede">A portfolio project by <b>Chensheng Wen</b> (healthcare data / BI analyst).</p>
    <div class="card"><h3>Business question</h3>
      <p>At the 8am huddle, a primary care clinic manager has a few minutes to decide <b>who to call, which slots to double-book, and which open slots to fill</b>, and to see whether yesterday hit target. Can one phone screen answer that for a hybrid clinic that runs in-person, video and audio-only visits?</p></div>
    <div class="card"><h3>How to use it</h3><ol>
      <li><b>Today</b>: appointments ranked by predicted no-show risk, each with a suggested action. Tap a row to see why.</li>
      <li><b>Yesterday</b>: five KPIs against target and the 4-week average.</li>
      <li><b>Trends</b>: 12 weeks of the same KPIs. Tap a chart for weekly values.</li>
      <li>Switch clinics with the chips or by swiping left and right. Use the <b>demo date</b> to replay any working day from ${fmtDay(state.meta.demo_dates[0], { month: "short", day: "numeric", year: "numeric" })} to ${fmtDay(state.meta.data_end, { month: "short", day: "numeric", year: "numeric" })}.</li></ol></div>
    <div class="card"><h3>Data note</h3>
      <p><b>All data is synthetic.</b> A seeded Python generator creates six fictional clinics, 18 providers, 15,000 patients and about 102,000 appointments (Jan 2024 to Dec 2025). Patients have only an ID, age band, payer and rural/urban flag, so there are no names, birth dates or contact details. Clinics and visit types match the companion <a href="${state.meta.companion_url}">Hybrid Clinic KPI Dashboard</a>.</p></div>
    <div class="card"><h3>Methods</h3><ol>
      <li>Python generator, then a SQLite database with KPI views and window-function features in SQL.</li>
      <li>Logistic regression (scikit-learn) on features known before the visit: lead time, prior no-shows, prior visits, modality, age band, payer, visit type, rurality and clinic.</li>
      <li>Time-based split: trained on Apr 2024 to Jun 2025, scored and evaluated on ${fmtDay(m.holdout_period[0], { month: "short", year: "numeric" })} to ${fmtDay(m.holdout_period[1], { month: "short", year: "numeric" })}. Every demo date is in the holdout.</li>
      <li>Rule-based actions: high risk means a call (offer video if eligible), medium means a text, and a provider half-day with ≥ 1.5 expected no-shows gets one double-book.</li>
      <li>Exported as compact JSON and served as a static, offline-capable web app.</li></ol></div>
    <div class="card"><h3>Model results (holdout)</h3>
      <p>AUC <b>${m.auc_holdout.toFixed(3)}</b> (lead time alone ${m.auc_lead_time_only.toFixed(3)}). Brier ${m.brier_holdout.toFixed(4)} vs ${m.brier_baseline_holdout.toFixed(4)} for predicting the average. Mean predicted ${pct(m.mean_predicted_holdout)} vs observed ${pct(m.base_rate_holdout)}. High-risk patients no-show <b>${m.high_tier_lift}×</b> the average.</p>
      <table><thead><tr><th>Tier</th><th>Share</th><th>No-show</th><th>Of all no-shows</th></tr></thead><tbody>${tiers}</tbody></table>
      <h3 style="margin-top:14px">Biggest drivers (odds ratios)</h3>
      <table><tbody>${factors}</tbody></table>
      <p class="small muted">Payer and age raise scores, so actions add support such as reminders, rides and video options. They never remove access.</p></div>
    <div class="card"><h3>Links</h3><div class="links">
      <a class="link-btn" href="${state.meta.repo_url}">Code on GitHub <span>↗</span></a>
      <a class="link-btn alt" href="${state.meta.companion_url}">Companion KPI dashboard <span>↗</span></a></div></div>
    <div class="card"><h3>Install on your phone</h3>
      <div class="qr"><img src="qr.png" alt="QR code for the live app" width="96" height="96"><p class="small">On iPhone, open in Safari and tap <b>Share → Add to Home Screen</b>. On Android Chrome, tap <b>⋮ → Install app</b>. It works offline after the first visit.</p></div></div>
  </div>`;
}

/* ---------------- routing ---------------- */
async function render(anim) {
  renderChrome();
  writeURL();
  const el = $(`#screen-${state.tab}`);
  if (anim) { el.classList.remove("slide-l", "slide-r"); void el.offsetWidth; el.classList.add(anim); }
  try {
    if (state.tab === "today") await renderToday();
    else if (state.tab === "yesterday") await renderYesterday();
    else if (state.tab === "trends") await renderTrends();
    else renderAbout();
  } catch (err) {
    console.error(err);
    el.innerHTML = `<p class="empty">Could not load data. ${esc(err.message)}</p>`;
  }
}
function shiftClinic(step) {
  const ids = state.meta.clinics.map((c) => c.clinic_id);
  const i = (ids.indexOf(state.clinic) + step + ids.length) % ids.length;
  state.clinic = ids[i]; state.showAll = false;
  render(step > 0 ? "slide-l" : "slide-r");
  toast(clinicMeta(state.clinic).clinic_name);
}
function setDate(d) {
  const dates = state.meta.demo_dates;
  if (!dates.includes(d)) {
    const prior = dates.filter((x) => x <= d);
    const snapped = prior.length ? prior[prior.length - 1] : dates[0];
    toast(`No clinic that day · showing ${fmtDay(snapped)}`);
    d = snapped;
  }
  state.date = d; state.showAll = false;
  render();
}
function bind() {
  $("#clinicChips").addEventListener("click", (e) => {
    const b = e.target.closest(".chip"); if (!b || b.dataset.clinic === state.clinic) return;
    const ids = state.meta.clinics.map((c) => c.clinic_id);
    const dir = ids.indexOf(b.dataset.clinic) > ids.indexOf(state.clinic) ? "slide-l" : "slide-r";
    state.clinic = b.dataset.clinic; state.showAll = false; render(dir);
  });
  document.querySelector(".tabbar").addEventListener("click", (e) => {
    const b = e.target.closest(".tab"); if (!b) return;
    state.tab = b.dataset.tab; render(); window.scrollTo({ top: 0 });
  });
  const dates = () => state.meta.demo_dates;
  $("#prevDay").addEventListener("click", () => { const i = dates().indexOf(state.date); if (i > 0) setDate(dates()[i - 1]); });
  $("#nextDay").addEventListener("click", () => { const i = dates().indexOf(state.date); if (i < dates().length - 1) setDate(dates()[i + 1]); });
  $("#demoDate").addEventListener("change", (e) => e.target.value && setDate(e.target.value));
  const main = $("#main");
  main.addEventListener("click", (e) => {
    const f = e.target.closest("[data-filter]");
    if (f) { state.filter = f.dataset.filter; state.showAll = false; renderToday(); return; }
    if (e.target.closest("#more")) { state.showAll = !state.showAll; renderToday(); return; }
    const row = e.target.closest(".appt > button");
    if (row) { const li = row.parentElement; li.classList.toggle("open"); row.setAttribute("aria-expanded", li.classList.contains("open")); }
  });
  main.addEventListener("change", (e) => { if (e.target.id === "reveal") { state.reveal = e.target.checked; renderToday(); } });
  let sx = null, sy = 0, st = 0;
  main.addEventListener("touchstart", (e) => { const t = e.touches[0]; sx = t.clientX; sy = t.clientY; st = Date.now(); }, { passive: true });
  main.addEventListener("touchend", (e) => {
    if (sx == null) return;
    const t = e.changedTouches[0], dx = t.clientX - sx, dy = t.clientY - sy;
    sx = null;
    if (Math.abs(dx) > 70 && Math.abs(dy) < 45 && Date.now() - st < 600 && !e.target.closest(".chart")) shiftClinic(dx < 0 ? 1 : -1);
  }, { passive: true });
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT") return;
    if (e.key === "ArrowRight") shiftClinic(1);
    if (e.key === "ArrowLeft") shiftClinic(-1);
  });
  window.addEventListener("hashchange", () => { const t = location.hash.slice(1); if (TABS.includes(t) && t !== state.tab) { state.tab = t; render(); } });
}

async function init() {
  state.meta = await getJSON("data/meta.json");
  const input = $("#demoDate");
  input.min = state.meta.demo_dates[0]; input.max = state.meta.demo_dates[state.meta.demo_dates.length - 1];
  readURL();
  bind();
  await render();
  document.documentElement.dataset.ready = "1";
  state.meta.clinics.forEach((c) => clinicData(c.clinic_id)); // warm the cache so swipes are instant
}

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("./sw.js", { scope: "./" }).catch((e) => console.warn("SW", e)));
}
init().catch((err) => { console.error(err); $("#screen-today").innerHTML = `<p class="empty">Could not start: ${esc(err.message)}</p>`; });
