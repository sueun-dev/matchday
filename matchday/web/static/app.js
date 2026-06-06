// MatchDay mission-control - vanilla ES module, no build step, no emojis.
const $ = (s) => document.querySelector(s);
const api = async (path, body) => {
  const opt = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {};
  const r = await fetch(path, opt);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || "request failed");
  return j;
};

// ---- inline SVG icon set (no emoji) ----
const S = (p, o = {}) =>
  `<svg viewBox="0 0 24 24" ${o.w ? `width="${o.w}" height="${o.w}"` : ""} fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${p}</svg>`;
const ICON = {
  travel: `<path d="M17.8 19.2 16 11l5-5a2 2 0 0 0-3-3l-5 5-8.2-1.8a1 1 0 0 0-.9 1.7l5.4 3.3-2 2H4l-1 1 3 1 1 3 1-1v-2.5l2-2 3.3 5.4a1 1 0 0 0 1.7-.9Z"/>`,
  stay: `<path d="M3 18v-6h18v6M3 12V7m18 5V9a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v3"/>`,
  match: `<circle cx="12" cy="12" r="9"/><path d="m12 7.5 2.6 1.9-1 3.1h-3.2l-1-3.1z"/>`,
  clock: `<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>`,
  warn: `<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4"/><path d="M12 17h.01"/>`,
  check: `<path d="M5 12.5 10 17l9-10"/>`,
  drop: `<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>`,
  err: `<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/>`,
  swap: `<path d="M21 12a9 9 0 1 1-3-6.7M21 4v5h-5"/>`,
};

const TOAST_ICON = { good: ICON.check, warn: ICON.warn, err: ICON.err };
const state = { fans: [], fan: "fan-sam", plan: null, pending: false };
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
const money = (n) => "$" + Number(n || 0).toLocaleString();

function toast(msg, kind = "") {
  const t = $("#toast");
  const ic = TOAST_ICON[kind] ? S(TOAST_ICON[kind], { w: 16 }) : "";
  t.innerHTML = ic + `<span>${esc(msg)}</span>`;
  t.className = "toast show " + kind;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.className = "toast"), 3400);
}

// ---------- init ----------
async function init() {
  try {
    const h = await api("/api/health");
    const m = $("#mode");
    m.textContent = h.mode === "live" ? "LIVE · GEMINI" : "OFFLINE DEMO";
    m.className = "badge " + (h.mode === "live" ? "live" : "offline");
    $("#dataset").textContent = `${h.dataset.matches} matches · ${h.dataset.cities} cities`;
    state.fans = await api("/api/fans");
    const sel = $("#fan-select");
    sel.innerHTML = state.fans.map((f) => `<option value="${f.id}">${esc(f.name)}</option>`).join("");
    sel.onchange = () => { state.fan = sel.value; state.plan = null; state.pending = false; renderProfile(); clearPlan(); };
    renderProfile();
  } catch (e) { toast("Backend not reachable: " + e.message, "err"); }
  wire();
}

const fan = () => state.fans.find((f) => f.id === state.fan);

function renderProfile() {
  const f = fan(); if (!f) return;
  $("#fan-profile").innerHTML = `
    <div class="kv"><b>Follows</b><div class="teams">${f.follows.map((t) => `<span class="team-chip">${esc(t)}</span>`).join("")}</div></div>
    <div class="kv"><b>Home</b>${esc(f.home_city)}</div>
    <div class="kv"><b>Budget</b>${money(f.budget_usd)}</div>
    <div class="kv"><b>Window</b>${f.window_start} to ${f.window_end}</div>
    <div class="kv"><b>Prefers</b>${esc(f.lodging_pref)}${f.prefer_low_co2 ? " · low-CO2" : ""}</div>`;
}

// ---------- actions ----------
function wire() {
  $("#btn-plan").onclick = () => act("/api/plan", (p) => { state.pending = false; render(p, "Plan ready - review and approve."); });
  $("#btn-approve").onclick = () => act("/api/approve", (p) => render(p, `Booked ${p.confirmation.reservations} reservations · ${money(p.confirmation.total_usd)}`, "good"));
  $("#btn-replan").onclick = () => act("/api/replan", (p) => { state.pending = false; render(p, "Re-planned around the disruption.", "warn"); });
  $("#btn-reset").onclick = async () => {
    await api("/api/reset", { fan_id: state.fan });
    state.plan = null; state.pending = false; clearPlan(); toast("World reset.");
  };

  const menu = $("#disrupt-menu");
  $("#btn-disrupt").onclick = (e) => { e.stopPropagation(); menu.classList.toggle("hidden"); };
  menu.querySelectorAll("button").forEach((b) => (b.onclick = async () => {
    menu.classList.add("hidden");
    try {
      const dis = await api("/api/disrupt", { fan_id: state.fan, kind: b.dataset.kind });
      if (!dis.applied) return toast(dis.detail, "warn");
      state.pending = true;
      toast(dis.detail, "warn");
      setButtons();
    } catch (e) { toast(e.message, "err"); }
  }));
  document.addEventListener("click", () => menu.classList.add("hidden"));
}

async function act(path, done, kind) {
  try { done(await api(path, { fan_id: state.fan }), kind); }
  catch (e) { toast(e.message, "err"); }
}

// ---------- render ----------
function clearPlan() {
  $("#itinerary").innerHTML = `<div class="empty">Pick a fan and hit <b>Plan my World Cup</b>.</div>`;
  $("#totals").classList.add("hidden");
  $("#steps").innerHTML = `<li class="muted">The agent's plan and explain trace appears here, step by step.</li>`;
  $("#trace").innerHTML = `<div class="muted">Every database query the agent issues shows up here.</div>`;
  setStatus("no plan yet", "");
  $("#diff-banner").classList.add("hidden");
  setButtons();
}

function setStatus(text, cls) {
  const el = $("#plan-status");
  el.textContent = text;
  el.className = "status-chip " + (cls || "");
}

function render(plan, msg, kind) {
  state.plan = plan;
  if (msg) toast(msg, kind || "");
  renderItinerary(plan);
  renderTotals(plan);
  renderSteps(plan);
  renderTrace(plan);
  renderDiff(plan);
  const label = { proposed: "proposed", revised: "revised - re-approve", booked: "booked" }[plan.status] || plan.status;
  setStatus(label, plan.status);
  setButtons();
}

function changedKeys(plan) {
  const set = new Set();
  (plan.diff || []).forEach((c) => {
    if (c.type === "stay") set.add("stay:" + c.city);
    if (c.type === "travel") set.add("travel:" + c.leg);
  });
  return set;
}

function renderItinerary(plan) {
  const ch = changedKeys(plan);
  const html = plan.segments.map((s) => {
    const node = `<div class="rail"><div class="node">${S(ICON[s.type] || "")}</div><div class="line"></div></div>`;
    let body = "", changed = false;
    if (s.type === "match") {
      const foc = s.focus ? `<span class="focus-tag">${esc(s.focus)}</span>` : "";
      body = `<div class="t1"><b>${esc(s.home)}</b> <span class="vs">v</span> <b>${esc(s.away)}</b>${foc}<span class="price">${money(s.ticket_price)}</span></div>
              <div class="t2">${s.date} · ${s.time} ${s.tz} · ${esc(s.venue)}, ${esc(s.city)} · ${esc(String(s.stage).replace(/_/g, " "))}</div>`;
    } else if (s.type === "travel") {
      changed = ch.has("travel:" + s.from + " -> " + s.to);
      body = `<div class="t1">${esc(s.from)} <span class="vs" style="color:var(--blue)">to</span> ${esc(s.to)}${s.return_home ? " (home)" : ""}<span class="price">${money(s.price)}</span></div>
              <div class="t2">${esc(s.mode)} · ${s.duration_min} min${s.co2_kg ? " · " + s.co2_kg + " kg CO2" : ""}</div>`;
    } else {
      changed = ch.has("stay:" + s.city);
      body = s.home
        ? `<div class="t1">${esc(s.city)} - home</div><div class="t2">no lodging needed</div>`
        : `<div class="t1">${esc(s.name)}<span class="price">${money(s.total)}</span></div>
           <div class="t2">${esc(s.city)} · ${s.nights} night${s.nights > 1 ? "s" : ""} · ${money(s.price_per_night)}/night</div>`;
    }
    return `<div class="seg ${s.type}${changed ? " changed" : ""}">${node}<div class="body">${body}</div></div>`;
  }).join("");
  $("#itinerary").innerHTML = html || `<div class="empty">No matches for this fan in the window.</div>`;
}

function renderTotals(plan) {
  const t = plan.totals, el = $("#totals");
  const pct = Math.min(100, Math.round((t.grand_total / t.budget) * 100));
  let extra = "";
  (plan.warnings || []).forEach((w) => (extra += `<div class="warnline">${S(ICON.warn)}<span>${esc(w)}</span></div>`));
  (plan.dropped || []).forEach((d) => (extra += `<div class="dropline">${S(ICON.drop)}<span>skipped ${esc(d.home)} v ${esc(d.away)} (${d.date}) - ${esc(d.reason)}</span></div>`));
  if (plan.status === "booked" && plan.confirmation)
    extra += `<div class="confirm">${S(ICON.check)}<span>Approved and booked - ${plan.confirmation.reservations} reservations, ${money(plan.confirmation.total_usd)}.</span></div>`;
  el.innerHTML = `
    <div class="totline"><span>Tickets</span><span>${money(t.tickets)}</span></div>
    <div class="totline"><span>Transit</span><span>${money(t.transit)}</span></div>
    <div class="totline"><span>Lodging</span><span>${money(t.lodging)}</span></div>
    <div class="totline grand"><span>Total</span><span>${money(t.grand_total)}</span></div>
    <div class="gauge ${t.within_budget ? "" : "over"}"><div class="fill" style="width:${pct}%"></div></div>
    <div class="gauge-cap"><span>${pct}% of ${money(t.budget)}</span><span>${t.within_budget ? money(t.headroom) + " headroom" : "over budget"}</span></div>
    ${extra}`;
  el.classList.remove("hidden");
}

function renderSteps(plan) {
  $("#steps").innerHTML = (plan.steps || []).map((s) => {
    const ref = s.tools && s.tools.length ? `<span class="ref">[mcp ${s.tools.join(",")}]</span>` : "";
    return `<li><span class="pill ${s.phase}">${esc(s.phase)}</span><span class="step-note">${esc(s.note)} ${ref}</span></li>`;
  }).join("") || `<li class="muted">no steps</li>`;
}

function renderTrace(plan) {
  $("#trace").innerHTML = (plan.tool_trace || []).map((t) => {
    const cls = t.tool.replace(/-/g, "");
    return `<div class="trow"><span class="seq">${t.seq}</span>
      <span class="tool ${cls}">${esc(t.tool)}</span>
      <span class="coll">${esc(t.collection)}</span>
      <span class="cnt">${t.result_count} rows · ${t.ms}ms</span></div>`;
  }).join("") || `<div class="muted">no calls</div>`;
}

function renderDiff(plan) {
  const b = $("#diff-banner");
  if (plan.status !== "revised" || !(plan.diff || []).length) { b.classList.add("hidden"); return; }
  const delta = (n) => `<span class="delta ${n >= 0 ? "up" : "down"}">${n >= 0 ? "+" : "-"}${money(Math.abs(n))}</span>`;
  const rows = plan.diff.map((c) => {
    if (c.type === "stay") return `<div class="d">${S(ICON.stay, { w: 14 })} ${esc(c.city)}: ${esc(c.from)} <span class="arrow">to</span> ${esc(c.to)} (${delta(c.delta_usd)})</div>`;
    if (c.type === "travel") return `<div class="d">${S(ICON.travel, { w: 14 })} ${esc(c.leg)}: ${esc(c.from)} <span class="arrow">to</span> ${esc(c.to)} (${delta(c.delta_usd)})</div>`;
    if (c.type === "total") return `<div class="d">Total: ${money(c.from)} <span class="arrow">to</span> ${money(c.to)} (${delta(c.delta_usd)})</div>`;
    return "";
  }).join("");
  b.innerHTML = `<h3>${S(ICON.swap)} Re-planned - ${esc((plan.disruption || {}).detail || "the world changed")}</h3>${rows}
    <div class="d dim">Proposed, not booked. Approve again to confirm.</div>`;
  b.classList.remove("hidden");
}

function setButtons() {
  const p = state.plan, has = !!p;
  const booked = has && p.status === "booked";
  $("#btn-approve").disabled = !has || booked;
  $("#btn-disrupt").disabled = !has;
  $("#btn-replan").disabled = !state.pending;
}

init();
