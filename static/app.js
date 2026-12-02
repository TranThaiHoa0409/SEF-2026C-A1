// BizBoard prototype: một trang, ba vai trò (Business User, User Administrator, Data Manager).
const $ = (id) => document.getElementById(id);
const PERIOD_LABELS = { today: "Today", last_7_days: "Last 7 days", last_30_days: "Last 30 days", this_month: "This month", custom: "Custom range" };
const KPI_UNITS = {
  "Total Sales": "count", "Average Order Value": "money", "Total Revenue": "money", "Revenue Growth": "percent",
  "New Customers": "count", "Customer Retention Rate": "percent", "Active Users": "count", "Conversion Rate": "percent",
};
const KPI_LIST = Object.keys(KPI_UNITS);
const NAV = {
  "Business User": [["dashboard", "Dashboard"], ["analytics", "Analytics"], ["reports", "Reports"], ["snapshots", "Snapshots"],
    ["alerts", "Alerts"], ["mygroups", "My groups"], ["notifications", "Notifications"], ["profile", "Profile"]],
  "User Administrator": [["groups", "Groups"], ["accounts", "Accounts"], ["memberlog", "Membership log"], ["notifications", "Notifications"]],
  "Data Manager": [["upload", "Upload"], ["history", "Upload history"], ["actionlog", "Action log"], ["notifications", "Notifications"]],
};
const HOME = { "Business User": "dashboard", "User Administrator": "groups", "Data Manager": "upload" };
let me = null;
let charts = [];

// ------------------------------------------------------------------ tiện ích

async function api(path, options = {}) {
  if (options.json !== undefined) {
    options = { ...options, headers: { "Content-Type": "application/json" }, body: JSON.stringify(options.json) };
  }
  let res;
  try { res = await fetch(path, options); }
  catch { const e = new Error("The server could not be reached. Check your connection and try again."); e.status = 0; throw e; }
  const body = await res.json().catch(() => ({}));
  if (res.status === 401 && !path.startsWith("/api/auth/login")) { me = null; renderSignin(body.detail); const e = new Error(body.detail || "Please sign in."); e.status = 401; throw e; }
  if (!res.ok) { const e = new Error(body.detail || res.statusText); e.status = res.status; e.body = body; throw e; }
  return body;
}

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === false || v === null || v === undefined) continue;
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return n;
}
const empty = (t) => el("li", {}, el("span", { class: "muted" }, t));

function fmt(value, unit) {
  if (value === null || value === undefined) return "N/A";
  if (unit === "money") return "$" + value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (unit === "percent") return (value * 100).toFixed(1) + "%";
  return value.toLocaleString("en-US");
}
function fmtKpi(v, unit, name) { const t = fmt(v, unit); return name === "Revenue Growth" && v > 0 ? "+" + t : t; }
function fmtDate(iso) { const d = new Date(iso + "T00:00:00"); return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); }
function addDays(iso, n) { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
function kb(n) { return n < 1024 ? `${n} bytes` : `${(n / 1024).toFixed(1)} KB`; }

function toast(text) {
  const t = $("toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.hidden = true), 3500);
}

function show(view, navKey) {
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== "view-" + view));
  $("nav").hidden = view === "signin";
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.key === (navKey || view)));
}

function showError(e) {
  if (e.status === 401) return;
  if (e.status === 403 || e.status === 404) { $("error-text").textContent = e.message; show("error"); }
  else toast(e.message);
}

function confirmBox(title, text, okLabel = "Confirm") {
  return new Promise((resolve) => {
    $("confirm-title").textContent = title; $("confirm-text").textContent = text; $("confirm-ok").textContent = okLabel;
    $("confirm-ok").onclick = () => { $("confirm").close(); resolve(true); };
    $("confirm-cancel").onclick = () => { $("confirm").close(); resolve(false); };
    $("confirm").oncancel = () => resolve(false);
    $("confirm").showModal();
  });
}

// ------------------------------------------------------------------ đăng nhập

async function renderSignin(message) {
  me = null;
  $("who").replaceChildren();
  $("nav").replaceChildren();
  $("signin-error").textContent = message && message !== "Please sign in." ? message : "";
  const accounts = await fetch("/api/auth/sample-accounts").then((r) => r.json()).catch(() => []);
  $("accounts").replaceChildren(...accounts.map((a) => el("button", {
    type: "button", class: "secondary",
    onclick: async () => {
      try { await api("/api/auth/sample-login", { method: "POST", json: { user_id: a.id } }); await afterLogin(); }
      catch (e) { $("signin-error").textContent = e.message; }
    },
  }, `${a.name} · ${a.system_role}` + (a.status === "Active" ? "" : " (deactivated)"))));
  show("signin");
}

$("signin-form").onsubmit = async (e) => {
  e.preventDefault();
  $("signin-error").textContent = "";
  try {
    await api("/api/auth/login", { method: "POST", json: { email: $("signin-email").value, password: $("signin-password").value } });
    $("signin-password").value = "";
    await afterLogin();
  } catch (err) { $("signin-error").textContent = err.message; }
};

async function afterLogin() { await loadMe(); location.hash = "#/" + HOME[me.system_role]; route(); }

async function loadMe() {
  me = await api("/api/auth/me");
  $("nav").replaceChildren(...NAV[me.system_role].map(([key, label]) => el("a", { href: `#/${key}`, "data-key": key }, label,
    key === "notifications" ? el("span", { class: "count", id: "unread", hidden: true }) : null)),
    el("a", { href: "#/demo", "data-key": "demo", class: "demo-link" }, "Demo tools"));
  $("who").replaceChildren(el("span", { class: "muted" }, `${me.name} · ${me.system_role}`), el("button", {
    class: "secondary",
    onclick: async () => { await api("/api/auth/logout", { method: "POST" }); location.hash = ""; renderSignin(); },
  }, "Sign out"));
}

// ------------------------------------------------------------------ widget

function renderWidget(w) {
  const card = el("div", { class: `card ${w.type} ${w.status}`, "data-id": w.id }, el("div", { class: "name" }, w.name));
  if (w.status !== "ok") {
    card.append(el("div", { class: "nodata" }, w.message));
  } else if (w.type === "summary") {
    card.append(el("div", { class: "value" }, fmtKpi(w.value, w.unit, w.kpi)));
    if (w.details && w.details.compare_start) {
      card.append(el("div", { class: "sub" }, `Compared with ${fmtDate(w.details.compare_start)} to ${fmtDate(w.details.compare_end)}`));
    }
  } else {
    const canvas = el("canvas", { "aria-label": `${w.kpi} chart`, role: "img" });
    card.append(canvas);
    charts.push(lineChart(canvas, w.points, w.unit, false));
  }
  return card;
}

function lineChart(canvas, points, unit, clickable, onPoint) {
  return new Chart(canvas, {
    type: "line",
    data: { labels: points.map((p) => p.label),
      datasets: [{ data: points.map((p) => p.value), borderColor: "#1f6f4a", backgroundColor: "#1f6f4a", tension: 0,
        pointRadius: clickable ? 4 : (points.length > 24 ? 0 : 3), pointHoverRadius: 7, pointHitRadius: 14, spanGaps: false }] },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "nearest", intersect: false },
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => fmt(c.parsed.y, unit) } } },
      scales: { y: { beginAtZero: unit !== "percent", ticks: { callback: (v) => (unit === "money" ? "$" + v.toLocaleString("en-US") : fmt(v, unit)) } },
                x: { ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 7 } } },
      onClick: clickable ? (evt, items) => { if (items.length) onPoint(points[items[0].index]); } : undefined,
    },
  });
}

function clearCharts() { charts.forEach((c) => c.destroy()); charts = []; }

// ------------------------------------------------------------------ dashboard

let sortable = null;
let dashPeriod = null;

async function renderDashboard() {
  show("dashboard");
  $("dash-error").textContent = "";
  const d = await api("/api/dashboard");
  dashPeriod = d.period;
  $("period-select").value = d.period.key;
  $("period-title").textContent = `${d.period.label}: ${d.period.dates_text} ${d.period.end.slice(0, 4)}`;
  $("refresh").textContent = d.last_refresh ? `Data refreshed ${d.last_refresh.refreshed_at}` : "";
  clearCharts();
  $("widgets").replaceChildren(...d.widgets.map((w) => renderWidget(w)));
  if (sortable) sortable.destroy();
  sortable = Sortable.create($("widgets"), {
    animation: 150, delay: 300, delayOnTouchOnly: true,   // điện thoại: nhấn giữ rồi kéo
    onEnd: async (ev) => {
      if (ev.oldIndex === ev.newIndex) return;   // thả lại chỗ cũ: không lưu gì
      const ids = [...$("widgets").children].map((c) => c.dataset.id);
      try { await api("/api/dashboard/layout", { method: "PUT", json: { widget_ids: ids } }); toast("Layout saved"); }
      catch (e) { $("dash-error").textContent = e.message; renderDashboard().catch(showError); }
    },
  });
}

async function savePeriod(body) {
  try {
    await api("/api/dashboard/period", { method: "PUT", json: body });
    await renderDashboard();
    return true;
  } catch (e) {
    $("period-select").value = dashPeriod.key;   // giữ kỳ cũ
    if (e.status === 400) throw e;
    $("dash-error").textContent = e.message;
    return false;
  }
}

$("period-select").onchange = async () => {
  const key = $("period-select").value;
  if (key === "custom") {
    $("custom-start").value = dashPeriod.key === "custom" ? dashPeriod.start : "";
    $("custom-end").value = dashPeriod.key === "custom" ? dashPeriod.end : "";
    $("custom-error").textContent = "";
    $("period-select").value = dashPeriod.key;
    $("custom-range").showModal();
    return;
  }
  await savePeriod({ period_key: key }).catch(showError);
};
$("custom-cancel").onclick = () => $("custom-range").close();   // đóng: giữ kỳ cũ
$("custom-form").onsubmit = async (e) => {
  e.preventDefault();
  const start = $("custom-start").value, end = $("custom-end").value;
  const today = new Date().toISOString().slice(0, 10);
  if (end < start) { $("custom-error").textContent = "The end date is before the start date. Fix the dates."; return; }
  if (end > today || start > today) { $("custom-error").textContent = "A date is in the future. Fix the dates."; return; }
  try { if (await savePeriod({ period_key: "custom", start, end })) $("custom-range").close(); else $("custom-range").close(); }
  catch (err) { $("custom-error").textContent = err.message; }
};

$("capture").onclick = async () => {
  try {
    const s = await api("/api/snapshots", { method: "POST" });
    toast(`Saved "${s.name}" to your snapshots`);
  } catch (e) { $("dash-error").textContent = e.message; }
};

// Danh mục widget: lựa chọn chỉ lưu khi bấm Save.
let catalogue = null;
let selected = new Set();
let resetPending = false;

async function openCatalogue() {
  catalogue = await api("/api/widgets");
  selected = new Set(catalogue.widgets.filter((w) => w.added).map((w) => w.id));
  resetPending = false;
  $("catalogue-search").value = "";
  $("catalogue-error").textContent = "";
  renderCatalogue();
  $("catalogue").showModal();
}

function renderCatalogue() {
  const q = $("catalogue-search").value.trim().toLowerCase();
  const blocks = [];
  for (const g of catalogue.groups) {
    const items = catalogue.widgets.filter((w) => w.group === g && w.name.toLowerCase().includes(q));
    if (!items.length) continue;
    blocks.push(el("h3", {}, g));
    for (const w of items) {
      const input = el("input", { type: "checkbox", value: w.id, checked: selected.has(w.id),
        onchange: (e) => { e.target.checked ? selected.add(w.id) : selected.delete(w.id); resetPending = false; updateSave(); } });
      blocks.push(el("label", { class: "option" }, input, el("span", {}, w.name)));
    }
  }
  if (!blocks.length) blocks.push(el("p", { class: "muted" }, "No widget name matches your search."));
  $("catalogue-list").replaceChildren(...blocks);
  updateSave();
}
function updateSave() {
  $("catalogue-save").disabled = selected.size === 0;
  $("catalogue-error").textContent = selected.size === 0 ? "Tick at least one widget. Your dashboard must keep at least one widget." : "";
}

$("open-catalogue").onclick = () => openCatalogue().catch(showError);
$("catalogue-search").oninput = renderCatalogue;
$("catalogue-cancel").onclick = () => $("catalogue").close();
$("catalogue-default").onclick = () => {     // chỉ đổi ô đánh dấu; lưu khi bấm Save
  selected = new Set(catalogue.defaults); resetPending = true;
  $("catalogue-search").value = ""; renderCatalogue(); toast("Default widgets ticked. Tap Save to keep them.");
};
$("catalogue-form").onsubmit = async (e) => {
  e.preventDefault();
  const ids = resetPending ? catalogue.defaults : catalogue.widgets.map((w) => w.id).filter((id) => selected.has(id));
  try {
    await api("/api/dashboard/selection", { method: "PUT", json: { widget_ids: ids, reset: resetPending } });
    $("catalogue").close(); toast("Widgets saved"); renderDashboard().catch(showError);
  } catch (err) { $("catalogue-error").textContent = err.message; }
};

// ------------------------------------------------------------------ chia sẻ cho nhóm (báo cáo và snapshot)

function renderSharePanel(containerId, kind, item, reload) {
  const base = kind === "report" ? `/api/reports/${item.id}` : `/api/snapshots/${item.id}`;
  const box = el("div", { class: "share-box stack" }, el("h3", {}, "Share with my groups"));
  const viewOnly = kind === "report" ? "Group members can view and download the PDF and write notes. They cannot edit, delete or re-share it."
    : "Group members can only view the snapshot. They cannot edit, delete or re-share it.";
  box.append(el("p", { class: "muted" }, viewOnly));
  if (!item.my_groups.length) {
    box.append(el("p", { class: "notice" }, "Sharing is unavailable because you do not belong to any group."));
  } else {
    const shared = new Set(item.shares.map((s) => s.group_id));
    const free = item.my_groups.filter((g) => !shared.has(g.group_id));
    const checks = free.map((g) => el("label", { class: "option" }, el("input", { type: "checkbox", value: g.group_id }), el("span", {}, g.name)));
    const msg = el("p", { class: "error" });
    if (free.length) {
      box.append(...checks, el("button", { onclick: async () => {
        const ids = checks.map((c) => c.querySelector("input")).filter((i) => i.checked).map((i) => i.value);
        try { await api(`${base}/shares`, { method: "POST", json: { group_ids: ids } }); toast("Shared"); reload(); }
        catch (e) { msg.textContent = e.message; }
      } }, "Share"), msg);
    }
    box.append(el("ul", { class: "list" }, ...(item.shares.length ? item.shares.map((s) => el("li", {},
      el("div", { class: "body" }, el("strong", {}, s.group_name), el("span", { class: "muted" }, `Shared ${s.created_at}`)),
      el("button", { class: "danger", onclick: async () => {
        if (!(await confirmBox("Stop sharing?", `Members of ${s.group_name} will lose access right away.`, "Stop sharing"))) return;
        await api(`${base}/shares/${s.group_id}`, { method: "DELETE" }); toast("Sharing stopped"); reload();
      } }, "Stop sharing"))) : [empty("Not shared with any group.")])));
  }
  $(containerId).replaceChildren(box);
}

// ------------------------------------------------------------------ snapshot

async function renderSnapshots() {
  show("snapshots");
  const d = await api("/api/snapshots");
  $("snap-mine").replaceChildren(...(d.mine.length ? d.mine.map((s) => el("li", {},
    el("a", { href: `#/snapshot/${s.id}` }, el("strong", {}, s.name),
      el("span", { class: "muted" }, `${s.period.label}: ${s.period.dates_text}` + (s.shared_with.length ? ` · shared with ${s.shared_with.join(", ")}` : ""))),
    el("button", { class: "danger", onclick: async () => {
      if (!(await confirmBox("Delete snapshot?", `Delete "${s.name}"? Everyone it was shared with loses access.`, "Delete"))) return;
      await api(`/api/snapshots/${s.id}`, { method: "DELETE" }); toast("Snapshot deleted"); renderSnapshots();
    } }, "Delete")))
    : [empty("No snapshots yet. Use Capture dashboard on the dashboard.")]));
  $("snap-shared").replaceChildren(...(d.shared_with_me.length ? d.shared_with_me.map((s) => el("li", {},
    el("a", { href: `#/snapshot/${s.id}` }, el("strong", {}, s.name),
      el("span", { class: "muted" }, `${s.period.label}: ${s.period.dates_text} · from ${s.owner_name} · view only`))))
    : [empty("Nothing has been shared with you.")]));
}

function snapshotBody(s, widgetsId) {
  clearCharts();
  $(widgetsId).replaceChildren(...s.data.widgets.map((w) => renderWidget(w)));
}

async function renderSnapshot(id) {
  const s = await api(`/api/snapshots/${id}`);
  show("snapshot", "snapshots");
  $("snap-name").textContent = s.name;
  $("snap-meta").textContent = `${s.data.period.label}: ${s.data.period.dates_text} · captured ${s.captured_at}`
    + (s.is_owner ? "" : ` · shared by ${s.owner_name} · view only`);
  snapshotBody(s, "snap-widgets");
  if (s.is_owner) renderSharePanel("snap-share", "snapshot", s, () => renderSnapshot(id).catch(showError));
  else $("snap-share").replaceChildren();
}

// ------------------------------------------------------------------ analytics

const an = { tab: "trend", kpi: "Total Revenue", period: "last_7_days", filter: null, categories: null, chart: null, points: null };

function filterParam() { return an.filter ? `&filter=${encodeURIComponent(an.filter.column + ":" + an.filter.value)}` : ""; }
function filterText() { return an.filter ? an.filter.label : "None"; }

async function renderAnalytics() {
  show("analytics");
  if (!$("an-kpi").options.length) {
    $("an-kpi").append(...KPI_LIST.map((k) => el("option", { value: k }, k)));
    const today = new Date().toISOString().slice(0, 10);
    $("cmp-a").value = addDays(today, -14); $("cmp-b").value = addDays(today, -7);
  }
  $("an-kpi").value = an.kpi;
  if (!an.categories) {
    an.categories = (await api("/api/analytics/filters")).categories;
    $("filter-column").replaceChildren(el("option", { value: "" }, "No filter"),
      ...an.categories.map((c) => el("option", { value: c.column }, c.label)));
    $("filter-none").hidden = an.categories.length > 0;
  }
  setTab(an.tab);
}

function setTab(tab) {
  an.tab = tab;
  $("tab-trend").setAttribute("aria-pressed", String(tab === "trend"));
  $("tab-compare").setAttribute("aria-pressed", String(tab === "compare"));
  $("panel-trend").hidden = tab !== "trend";
  $("panel-compare").hidden = tab !== "compare";
  renderFilterChip();
  reloadAnalytics();
}
function reloadAnalytics() { if (an.tab === "trend") loadTrend(); else { updateCompareEnds(); if (an.compared) runCompare(); } }
$("tab-trend").onclick = () => setTab("trend");
$("tab-compare").onclick = () => setTab("compare");
$("an-kpi").onchange = () => { an.kpi = $("an-kpi").value; reloadAnalytics(); };

$("filter-column").onchange = () => {
  const cat = an.categories.find((c) => c.column === $("filter-column").value);
  $("filter-value-wrap").hidden = !cat;
  if (!cat) { setFilter(null); return; }
  $("filter-value").replaceChildren(el("option", { value: "" }, "Choose a value"), ...cat.values.map((v) => el("option", { value: v }, v)));
};
$("filter-value").onchange = () => {
  const cat = an.categories.find((c) => c.column === $("filter-column").value);
  const v = $("filter-value").value;
  if (cat && v) setFilter({ column: cat.column, value: v, label: `${cat.label}: ${v}` });
};
function setFilter(f) {
  an.filter = f;
  if (!f) { $("filter-column").value = ""; $("filter-value-wrap").hidden = true; }
  renderFilterChip();
  reloadAnalytics();
}
function renderFilterChip() {
  $("filter-chip").hidden = !an.filter;
  $("filter-chip-text").textContent = an.filter ? `Filter: ${an.filter.label}` : "";
}
$("filter-clear").onclick = () => setFilter(null);

// Trend
function trendState(kind, text) {
  const on = kind !== null;
  $("trend-state").hidden = !on;
  $("trend-chart-box").hidden = on;
  $("trend-hint").hidden = on;
  if (!on) return;
  $("trend-state").className = kind === "error" ? "nodata-box error-box" : "nodata-box";
  $("trend-state-text").textContent = text;
  $("trend-change").hidden = kind !== "nodata";
  $("trend-clear").hidden = !(kind !== "error" && an.filter);
  $("trend-retry").hidden = kind !== "error";
}

async function loadTrend() {
  $("trend-periods").replaceChildren(...Object.entries({ ...PERIOD_LABELS, custom: undefined, last_3_months: "Last 3 months" })
    .filter(([, l]) => l).map(([k, l]) => el("button", {
      "aria-pressed": String(k === an.period), onclick: () => { an.period = k; loadTrend(); } }, l)));
  let t;
  try {
    t = await api(`/api/analytics/trend?kpi=${encodeURIComponent(an.kpi)}&period=${an.period}${filterParam()}`);
  } catch (e) {
    if (e.status === 401) return;
    $("trend-title").textContent = `${an.kpi} · ${PERIOD_LABELS[an.period] || "Last 3 months"}`;
    $("trend-sub").textContent = `Filter: ${filterText()}`;
    trendState("error", e.message); return;
  }
  const byWhat = { hour: "by hour", day: "by day", week: "by week" }[t.granularity];
  $("trend-title").textContent = `${t.name} · ${t.period.label}: ${t.period.dates_text} ${t.period.end.slice(0, 4)}`;
  $("trend-sub").textContent = `Shown ${byWhat} · Filter: ${filterText()}` + (t.status === "ok" ? ` · Whole period: ${fmtKpi(t.total, t.unit, t.name)}` : "");
  if (t.status !== "ok") { trendState(t.status === "no_data" ? "nodata" : "na", t.message); return; }
  trendState(null);
  if (an.chart) an.chart.destroy();
  an.points = t.points;
  an.chart = lineChart($("trend-chart"), t.points, t.unit, true, (p) => { location.hash = "#/drill"; openDrill(p); });
}
$("trend-change").onclick = () => $("trend-periods").querySelector("button").focus();
$("trend-clear").onclick = () => setFilter(null);
$("trend-retry").onclick = () => loadTrend();

// Drill-down: màn riêng; Back trả về đúng biểu đồ, kỳ và bộ lọc (giữ trong biến an).
let drillPoint = null;
const RECORD_VIEWS = {
  orders: (r) => [r.order_id, r.status, `${r.order_datetime} · ${r.product_name} × ${r.quantity}`,
    `${r.region}, ${r.city} · ${r.sales_channel} · ${r.payment_method} · file ${r.source_file}`, fmt(r.order_value, "money"), r.status !== "completed"],
  customers: (r) => [r.customer_id, r.segment, `${r.full_name} · signed up ${r.signup_date}`,
    `${r.region}, ${r.city} · ${r.acquisition_source} · file ${r.source_file}`, "", false],
  app_sessions: (r) => [r.session_id, r.converted ? "converted" : "no purchase", `${r.session_datetime} · ${r.platform}`,
    `Customer ${r.user_id} · ${r.pages_viewed} pages · ${Math.round(r.duration_seconds / 60)} min · file ${r.source_file}`, "", false],
};

async function openDrill(point) {
  drillPoint = point;
  show("drill", "analytics");
  $("drill-title").textContent = `${an.kpi} · ${point.label}`;
  $("drill-meta").textContent = `Interval: ${point.start.slice(0, 16)} to ${point.end.slice(0, 16)} · Filter: ${filterText()}`;
  $("drill-summary").textContent = ""; $("drill-list").replaceChildren();
  let d;
  try {
    d = await api(`/api/analytics/drilldown?kpi=${encodeURIComponent(an.kpi)}&start=${encodeURIComponent(point.start)}&end=${encodeURIComponent(point.end)}${filterParam()}`);
  } catch (e) {
    if (e.status === 401) return;
    drillState("error", e.message); return;
  }
  if (d.status !== "ok") { drillState("nodata", d.message); return; }
  drillState(null);
  const kind = d.columns.includes("order_id") ? "orders" : d.columns.includes("session_id") ? "app_sessions" : "customers";
  let summary = `${d.rows.length} records · ${d.kpi} for this point: ${fmtKpi(d.value, d.unit, d.kpi)}`;
  if (kind === "orders") summary += ` · ${d.rows.filter((r) => r.status === "completed").length} completed; cancelled and refunded orders are listed but not counted`;
  $("drill-summary").textContent = summary;
  $("drill-list").replaceChildren(...d.rows.map((r) => {
    const [id, tag, line1, line2, amount, excluded] = RECORD_VIEWS[kind](r);
    return el("div", { class: "record" + (excluded ? " excluded" : "") },
      el("div", { class: "top" }, el("span", {}, id, " ", el("span", { class: "badge" }, tag)), el("span", {}, amount)),
      el("div", {}, line1), el("div", { class: "muted" }, line2));
  }));
}
function drillState(kind, text) {
  $("drill-state").hidden = kind === null;
  if (kind === null) return;
  $("drill-state").className = kind === "error" ? "nodata-box error-box" : "nodata-box";
  $("drill-state-text").textContent = text;
  $("drill-retry").hidden = kind !== "error";
}
function backToChart() { location.hash = "#/analytics"; }
$("drill-back").onclick = backToChart;
$("drill-back2").onclick = backToChart;
$("drill-retry").onclick = () => openDrill(drillPoint);

// Compare
function updateCompareEnds() {
  const len = Number($("cmp-length").value);
  for (const k of ["a", "b"]) {
    const v = $(`cmp-${k}`).value;
    $(`cmp-${k}-end`).textContent = v ? `Period ${k.toUpperCase()}: ${fmtDate(v)} to ${fmtDate(addDays(v, len - 1))} (${len} days)` : "";
  }
}
["cmp-length", "cmp-a", "cmp-b"].forEach((id) => ($(id).oninput = updateCompareEnds));
$("compare-form").onsubmit = (e) => { e.preventDefault(); an.compared = true; runCompare(); };
$("cmp-change").onclick = () => $("cmp-a").focus();
$("cmp-clear").onclick = () => setFilter(null);
$("cmp-retry").onclick = () => runCompare();

function cmpState(kind, text) {
  $("cmp-state").hidden = kind === null;
  if (kind === null) return;
  $("cmp-state").className = kind === "error" ? "nodata-box error-box" : "nodata-box";
  $("cmp-state-text").textContent = text;
  $("cmp-change").hidden = kind === "error";
  $("cmp-clear").hidden = !(kind !== "error" && an.filter);
  $("cmp-retry").hidden = kind !== "error";
}

async function runCompare() {
  $("cmp-error").textContent = "";
  let r;
  try {
    r = await api(`/api/analytics/compare?kpi=${encodeURIComponent(an.kpi)}&length=${$("cmp-length").value}&a_start=${$("cmp-a").value}&b_start=${$("cmp-b").value}${filterParam()}`);
  } catch (e) {
    if (e.status === 401) return;
    $("cmp-result").replaceChildren();
    if (e.status === 400) { cmpState(null); $("cmp-error").textContent = e.message; } else cmpState("error", e.message);
    return;
  }
  cmpState(r.status === "ok" ? null : r.status === "not_applicable" ? "na" : "nodata", r.message);
  if (r.status === "not_applicable") { $("cmp-result").replaceChildren(); return; }
  const col = (label, p) => el("div", { class: "cmp-col" + (p.value === null ? " missing" : "") },
    el("div", { class: "label" }, label), el("div", { class: "dates" }, `${fmtDate(p.start)} to ${fmtDate(p.end)}`),
    el("div", { class: "num" }, fmtKpi(p.value, r.unit, r.kpi)));
  let diffText = "Difference: N/A · Percentage: N/A";
  if (r.difference !== null) {
    const sign = r.difference > 0 ? "+" : r.difference < 0 ? "−" : "";
    const abs = r.unit === "percent" ? `${(Math.abs(r.difference) * 100).toFixed(1)} pts` : fmt(Math.abs(r.difference), r.unit);
    const pct = r.percent === null ? "N/A (Period A is zero)" : `${r.percent > 0 ? "+" : r.percent < 0 ? "−" : ""}${Math.abs(r.percent * 100).toFixed(1)}%`;
    diffText = `Difference (B − A): ${sign}${abs} · Percentage vs Period A: ${pct}`;
  }
  $("cmp-result").replaceChildren(el("div", { class: "card" },
    el("div", { class: "name" }, `${r.kpi} · Filter: ${filterText()}`),
    el("div", { class: "cmp-row" }, col("Period A", r.a), col("Period B", r.b)),
    el("div", { class: "cmp-diff " + (r.difference > 0 ? "up" : r.difference < 0 ? "down" : "") }, diffText)));
}

// ------------------------------------------------------------------ báo cáo

function reportBody(partial) {
  return { kpis: [...$("report-kpis").querySelectorAll("input:checked")].map((i) => i.value), period_key: $("report-period").value,
    start: $("report-start").value || null, end: $("report-end").value || null, confirm_partial: partial };
}
$("report-period").onchange = () => { $("report-custom").hidden = $("report-period").value !== "custom"; };

async function renderReports() {
  show("reports");
  if (!$("report-kpis").children.length) {
    $("report-kpis").replaceChildren(...KPI_LIST.map((k) => el("label", { class: "option" },
      el("input", { type: "checkbox", value: k }), el("span", {}, k))));
  }
  const d = await api("/api/reports");
  const item = (r, mine) => el("li", {}, el("a", { href: `#/report/${r.id}` }, el("strong", {}, r.name),
    el("span", { class: "muted" }, `${r.period_label}: ${r.dates_text} · generated ${r.generated_at}`
      + (mine ? (r.shared_with.length ? ` · shared with ${r.shared_with.join(", ")}` : "") : ` · from ${r.owner_name} · view only`))));
  $("reports-mine").replaceChildren(...(d.mine.length ? d.mine.map((r) => item(r, true)) : [empty("No reports yet.")]));
  $("reports-shared").replaceChildren(...(d.shared_with_me.length ? d.shared_with_me.map((r) => item(r, false)) : [empty("Nothing has been shared with you.")]));
  const list = await api("/api/schedules");
  $("schedules").replaceChildren(...(list.length ? list.map((s) => el("li", {},
    el("div", { class: "body" }, el("strong", {}, `${s.frequency_label}: ${s.kpis.join(", ")}`),
      el("span", { class: "muted" }, `${s.period_label} · next run ${s.next_run}` + (s.last_result ? ` · last run: ${s.last_result}` : ""))),
    el("button", { class: "danger", onclick: async () => {
      if (!(await confirmBox("Cancel schedule?", "Future runs stop. Reports already created stay in your list.", "Cancel schedule"))) return;
      await api(`/api/schedules/${s.id}`, { method: "DELETE" }); toast("Schedule cancelled"); renderReports();
    } }, "Cancel schedule"))) : [empty("No scheduled reports.")]));
}

async function submitReport(partial = false) {
  $("report-error").textContent = ""; $("report-success").hidden = true;
  try {
    const r = await api("/api/reports", { method: "POST", json: reportBody(partial) });
    $("report-success").replaceChildren(`Report "${r.name}" created and saved to My reports. `,
      el("a", { href: `/api/reports/${r.id}/pdf`, target: "_blank" }, "Download PDF"), " · ", el("a", { href: `#/report/${r.id}` }, "Open"));
    $("report-success").hidden = false;
    renderReports().catch(showError);
  } catch (e) {
    if (e.status === 409) {
      $("confirm-partial-text").textContent = `${e.message} Generate the report without them, or cancel?`;
      $("confirm-partial-list").replaceChildren(...e.body.missing.map((m) => el("li", {}, m)));
      $("confirm-partial").showModal();
      return;
    }
    $("report-error").textContent = e.message;
  }
}
$("report-form").onsubmit = (e) => { e.preventDefault(); submitReport(false); };
$("confirm-partial-ok").onclick = () => { $("confirm-partial").close(); submitReport(true); };
$("confirm-partial-cancel").onclick = () => $("confirm-partial").close();   // không tạo gì
$("schedule-btn").onclick = async () => {
  $("report-error").textContent = ""; $("report-success").hidden = true;
  const b = reportBody(false);
  try {
    const s = await api("/api/schedules", { method: "POST", json: { kpis: b.kpis, period_key: b.period_key, frequency: $("schedule-frequency").value } });
    $("report-success").textContent = `${s.frequency_label} schedule saved. First run: ${s.next_run}. You will get an in-app notification and an email each time.`;
    $("report-success").hidden = false;
    renderReports().catch(showError);
  } catch (e) { $("report-error").textContent = e.message; }
};

async function renderReport(id) {
  const r = await api(`/api/reports/${id}`);
  show("report", "reports");
  $("rep-name").textContent = r.name;
  $("rep-meta").textContent = `${r.period.label}: ${r.period.dates_text} · generated ${r.generated_at}` + (r.is_owner ? "" : ` · shared by ${r.owner_name} · view only`);
  $("rep-download").href = `/api/reports/${id}/pdf`;
  $("rep-pdf").src = `/api/reports/${id}/pdf#view=FitH`;
  $("rep-delete").hidden = !r.is_owner;
  $("rep-delete").onclick = async () => {
    if (!(await confirmBox("Delete report?", `Delete "${r.name}"? Everyone it was shared with loses access.`, "Delete"))) return;
    await api(`/api/reports/${id}`, { method: "DELETE" }); location.hash = "#/reports";
  };
  if (r.is_owner) renderSharePanel("rep-share", "report", r, () => renderReport(id).catch(showError));
  else $("rep-share").replaceChildren();
  await renderNotes(id);
}

// Ghi chú
$("note-body").oninput = () => {
  const n = $("note-body").value.trim().length;
  $("note-count").textContent = `${n.toLocaleString("en-US")} / 1,000`;
  $("note-count").className = n > 1000 ? "error" : "muted";
};
async function renderNotes(reportId) {
  const d = await api(`/api/reports/${reportId}/notes`);
  $("note-error").textContent = "";
  $("rep-notes").replaceChildren(...(d.items.length ? d.items.map((n) => el("li", {},
    el("div", { class: "body" }, el("strong", {}, n.author_name), el("span", { class: "note-text" }, n.body),
      el("span", { class: "muted" }, n.updated_at ? `${n.created_at} · (edited) ${n.updated_at}` : n.created_at)),
    el("div", { class: "actions" },
      n.can_edit ? el("button", { class: "secondary", onclick: (ev) => editNote(reportId, n, ev.target.closest("li")) }, "Edit") : null,
      n.can_delete ? el("button", { class: "danger", onclick: async () => {
        if (!(await confirmBox("Delete note?", "This note will be removed for everyone.", "Delete"))) return;
        await api(`/api/reports/${reportId}/notes/${n.id}`, { method: "DELETE" }); renderNotes(reportId);
      } }, "Delete") : null)))
    : [empty("No notes yet.")]));
  $("note-form").hidden = !d.can_write;
  $("note-form").onsubmit = async (e) => {
    e.preventDefault();
    $("note-error").textContent = "";
    try {
      await api(`/api/reports/${reportId}/notes`, { method: "POST", json: { body: $("note-body").value } });
      $("note-body").value = ""; $("note-body").oninput(); renderNotes(reportId);
    } catch (err) { $("note-error").textContent = err.message; }   // giữ bản nháp
  };
}
function editNote(reportId, n, li) {
  const area = el("textarea", { rows: 3 }); area.value = n.body;
  const err = el("p", { class: "error" });
  const form = el("div", { class: "body" }, area, err, el("div", { class: "toolbar" },
    el("button", { onclick: async () => {
      try { await api(`/api/reports/${reportId}/notes/${n.id}`, { method: "PUT", json: { body: area.value } }); renderNotes(reportId); }
      catch (e) { err.textContent = e.message; }
    } }, "Save"), el("button", { class: "secondary", onclick: () => renderNotes(reportId) }, "Cancel")));
  li.replaceChildren(form);
  area.focus();
}

// ------------------------------------------------------------------ cảnh báo, thông báo, hồ sơ

function ruleThresholdHint() {
  const unit = KPI_UNITS[$("rule-kpi").value];
  $("rule-threshold-label").textContent = unit === "percent" ? "Number (%)" : unit === "money" ? "Number ($)" : "Number";
}

async function renderAlerts() {
  show("alerts");
  if (!$("rule-kpi").options.length) {
    $("rule-kpi").append(...KPI_LIST.map((k) => el("option", { value: k }, k)));
    $("rule-kpi").onchange = ruleThresholdHint; ruleThresholdHint();
  }
  const rules = await api("/api/alert-rules");
  $("rules").replaceChildren(...(rules.length ? rules.map((r) => el("li", {},
    el("div", { class: "body" }, el("strong", {}, r.text),
      el("span", { class: "muted" }, `${r.id} · ${r.is_triggered ? "currently across the threshold (no repeat alerts until it is back)" : "watching"}`)),
    el("button", { class: "danger", onclick: async () => {
      if (!(await confirmBox("Delete rule?", `Delete "${r.text}"? Alerts already created stay in your notifications.`, "Delete"))) return;
      await api(`/api/alert-rules/${r.id}`, { method: "DELETE" }); toast("Rule deleted"); renderAlerts();
    } }, "Delete"))) : [empty("No rules yet.")]));
}
$("rule-form").onsubmit = async (e) => {
  e.preventDefault();
  $("rule-error").textContent = "";
  const kpi = $("rule-kpi").value;
  const raw = $("rule-threshold").value.trim();
  const n = Number(raw);
  // Ô % nhập 20 nghĩa là 20%, lưu 0.2. Ô trống hoặc không phải số gửi nguyên để server báo lỗi.
  const threshold = raw === "" || Number.isNaN(n) ? raw : KPI_UNITS[kpi] === "percent" ? n / 100 : n;
  try {
    await api("/api/alert-rules", { method: "POST", json: { kpi, condition: $("rule-condition").value, threshold } });
    toast("Rule saved"); $("rule-threshold").value = ""; renderAlerts();
  } catch (err) { $("rule-error").textContent = err.message; }
};

async function renderNotifications() {
  show("notifications");
  const d = await api("/api/notifications");
  updateUnread(d.unread);
  $("notifications").replaceChildren(...(d.items.length ? d.items.map((n) => el("li", { class: (n.is_read ? "" : "unread ") + n.kind },
    el("div", { class: "body" }, el("strong", {}, n.title), el("span", {}, n.body),
      el("span", { class: "muted" }, n.created_at + (n.email_status ? ` · email: ${n.email_status}` : "")),
      n.link && me.system_role === "Business User" ? el("a", { href: n.link }, "Open") : null),
    n.is_read ? null : el("button", { class: "secondary", onclick: async () => {
      await api(`/api/notifications/${n.id}/read`, { method: "POST" }); renderNotifications();
    } }, "Mark as read")))
    : [empty("No notifications.")]));
}
function updateUnread(n) { const u = $("unread"); if (u) { u.hidden = !n; u.textContent = n; } }
async function refreshUnread() { try { updateUnread((await api("/api/notifications")).unread); } catch { /* đã xử lý */ } }

async function renderProfile() {
  show("profile");
  $("profile-who").textContent = `${me.name} · ${me.email} · ${me.system_role}`;
  const s = await api("/api/notification-settings");
  $("set-alert").checked = s.email_alerts;
}
$("set-alert").onchange = async () => {
  await api("/api/notification-settings", { method: "PUT", json: { email_alerts: $("set-alert").checked } });
  toast($("set-alert").checked ? "Alert emails turned on" : "Alert emails turned off. In-app alerts still appear.");
};

async function renderMyGroups() {
  show("mygroups");
  const list = await api("/api/my-groups");
  $("mygroups").replaceChildren(...(list.length ? list.map((g) => el("div", { class: "stack group-card" },
    el("h3", {}, g.name), el("p", { class: "muted" }, `${g.members.length} members`),
    el("ul", { class: "list" }, ...g.members.map((m) => el("li", {}, el("div", { class: "body" }, el("span", {}, m.name + (m.user_id === me.id ? " (you)" : "")),
      el("span", { class: "muted" }, m.email)))))))
    : [el("p", { class: "notice" }, "You are not in any group yet, so sharing is unavailable. Ask the User Administrator to add you.")]));
}

// ------------------------------------------------------------------ User Administrator

async function renderGroups() {
  show("groups");
  const list = await api("/api/groups");
  $("groups-list").replaceChildren(...(list.length ? list.map((g) => el("li", {},
    el("a", { href: `#/group/${g.group_id}` }, el("strong", {}, g.name),
      el("span", { class: "muted" }, `${g.members.length} members` + (g.members.length ? ` · ${g.members.map((m) => m.name).join(", ")}` : "")))))
    : [empty("No groups exist yet.")]));
}
$("group-form").onsubmit = async (e) => {
  e.preventDefault();
  $("group-error").textContent = "";
  try {
    const g = await api("/api/groups", { method: "POST", json: { name: $("group-name").value } });
    $("group-name").value = ""; toast(`Group "${g.name}" created`); renderGroups();
  } catch (err) { $("group-error").textContent = err.message; }
};

async function renderGroup(id) {
  const g = await api(`/api/groups/${id}`);
  show("group", "groups");
  $("grp-error").textContent = "";
  $("grp-name").textContent = g.name;
  $("grp-rename").value = g.name;
  const fail = (e) => { $("grp-error").textContent = e.message; };
  $("grp-members").replaceChildren(...(g.members.length ? g.members.map((m) => el("li", {},
    el("div", { class: "body" }, el("span", {}, m.name), el("span", { class: "muted" }, m.email + (m.status === "Active" ? "" : " · deactivated"))),
    el("button", { class: "danger", onclick: async () => {
      if (!(await confirmBox("Remove member?", `Remove ${m.name} from ${g.name}? They lose access to everything shared with this group right away.`, "Remove"))) return;
      try { await api(`/api/groups/${id}/members/${m.user_id}`, { method: "DELETE" }); toast(`${m.name} removed`); renderGroup(id); } catch (e) { fail(e); }
    } }, "Remove"))) : [empty("No members yet.")]));
  $("grp-search").value = ""; $("grp-results").replaceChildren();
  $("grp-search").oninput = async () => {
    const q = $("grp-search").value.trim();
    if (!q) { $("grp-results").replaceChildren(); return; }
    const users = await api(`/api/groups/${id}/candidates?q=${encodeURIComponent(q)}`);
    $("grp-results").replaceChildren(...(users.length ? users.map((u) => el("li", {},
      el("div", { class: "body" }, el("span", {}, u.name), el("span", { class: "muted" }, u.email + (u.in_group ? " · already a member" : ""))),
      el("button", { disabled: u.in_group, onclick: async () => {
        try { await api(`/api/groups/${id}/members`, { method: "POST", json: { user_id: u.id } }); toast(`${u.name} added`); renderGroup(id); }
        catch (e) { fail(e); }
      } }, "Add"))) : [empty("No matching active users found.")]));
  };
  $("grp-rename-btn").onclick = async () => {
    try { await api(`/api/groups/${id}`, { method: "PUT", json: { name: $("grp-rename").value } }); toast("Name saved"); renderGroup(id); } catch (e) { fail(e); }
  };
  $("grp-delete").onclick = async () => {
    if (!(await confirmBox("Delete group?", `Delete "${g.name}"? Its memberships and shares are removed. Reports and snapshots stay with their creators.`, "Delete group"))) return;
    try { await api(`/api/groups/${id}`, { method: "DELETE" }); toast("Group deleted"); location.hash = "#/groups"; } catch (e) { fail(e); }
  };
}

async function renderAccounts() {
  show("accounts");
  $("acc-error").textContent = "";
  const users = await api("/api/accounts");
  $("accounts-list").replaceChildren(...users.map((u) => el("li", {},
    el("div", { class: "body" }, el("span", {}, u.name, el("span", { class: "role" }, u.system_role)),
      el("span", { class: "muted" }, `${u.email} · ${u.status}`)),
    el("button", { class: "danger", disabled: u.status !== "Active" || u.id === me.id, onclick: async () => {
      if (!(await confirmBox("Deactivate user?", `Deactivate ${u.name}? Their sessions end now, they cannot sign in, and their reports and snapshots stop being shared.`, "Deactivate User"))) return;
      try { await api(`/api/accounts/${u.id}/deactivate`, { method: "POST" }); toast(`${u.name} deactivated`); renderAccounts(); }
      catch (e) { $("acc-error").textContent = e.message; }
    } }, "Deactivate User"))));
}

async function renderMemberLog(reloadOptions = true) {
  show("memberlog");
  if (reloadOptions) {
    const [groups, users] = await Promise.all([api("/api/groups"), api("/api/accounts")]);
    const keepG = $("log-group").value, keepU = $("log-user").value;
    $("log-group").replaceChildren(el("option", { value: "" }, "All groups"), ...groups.map((g) => el("option", { value: g.group_id }, g.name)));
    $("log-user").replaceChildren(el("option", { value: "" }, "All users"), ...users.map((u) => el("option", { value: u.id }, u.name)));
    $("log-group").value = keepG; $("log-user").value = keepU;
  }
  $("log-error").textContent = "";
  const p = new URLSearchParams({ group_id: $("log-group").value, user_id: $("log-user").value });
  if ($("log-start").value) p.set("start", $("log-start").value);
  if ($("log-end").value) p.set("end", $("log-end").value);
  let rows;
  try { rows = await api(`/api/membership-log?${p}`); } catch (e) { $("log-error").textContent = e.message; return; }
  $("memberlog").replaceChildren(...(rows.length ? rows.map((r) => el("li", {},
    el("div", { class: "body" }, el("strong", {}, `${r.action_label}: ${r.user_name}` + (r.group_name ? ` · ${r.group_name}` : "")),
      el("span", { class: "muted" }, `${r.created_at} · by ${r.admin_name}`)))) : [empty("No membership activity records found.")]));
}
["log-group", "log-user", "log-start", "log-end"].forEach((id) => ($(id).onchange = () => renderMemberLog(false)));

// ------------------------------------------------------------------ Data Manager

$("upload-form").onsubmit = async (e) => {
  e.preventDefault();
  const box = $("upload-result");
  box.replaceChildren(el("p", { class: "muted" }, "Checking the file…"));
  let f;
  try { f = await api("/api/files", { method: "POST", body: new FormData(e.target) }); }
  catch (err) { box.replaceChildren(el("p", { class: "error" }, err.message)); return; }
  if (f.status === "Rejected") {
    box.replaceChildren(el("div", { class: "stack error-box" }, el("h3", {}, `Rejected: ${f.filename}`),
      el("p", {}, f.error + " No data was added. Choose another file."),
      f.row_errors ? el("ul", { class: "row-errors" }, ...f.row_errors.map((r) => el("li", {}, `Line ${r.line}${r.id ? ` (${r.id})` : ""}: ${r.reasons.join("; ")}`))) : null,
      f.row_errors_total > (f.row_errors || []).length ? el("p", { class: "muted" }, `Showing ${f.row_errors.length} of ${f.row_errors_total} rows with errors.`) : null));
    $("upload-file").value = "";
    return;
  }
  renderPreview(f);
};

function renderPreview(f) {
  const msg = el("p", { class: "error" });
  const close = async () => {
    await api(`/api/files/${f.id}/pending`, { method: "DELETE" }).catch(() => {});
    $("upload-result").replaceChildren(el("p", { class: "muted" }, `Closed without approving. No data from ${f.filename} was added and nothing was recorded.`));
    $("upload-file").value = "";
  };
  $("upload-result").replaceChildren(el("div", { class: "stack" },
    el("h3", {}, `Review: ${f.filename}`),
    el("p", {}, `${f.kind_label} data · ${kb(f.size_bytes)} · ${f.row_count.toLocaleString("en-US")} rows. Check the full contents, then approve.`),
    el("div", { class: "toolbar" },
      el("button", { onclick: async () => {
        try {
          const r = await api(`/api/files/${f.id}/approve`, { method: "POST" });
          $("upload-result").replaceChildren(el("p", { class: "success" }, `Approved: ${r.filename}. Its ${r.row_count} rows now count in dashboards and analytics. Data refreshed at ${r.refreshed_at}.`));
          $("upload-file").value = "";
        } catch (e) { msg.textContent = e.message; }
      } }, "Approve"),
      el("button", { class: "danger", onclick: async () => {
        if (!(await confirmBox("Reject file?", `Reject ${f.filename}? No data is added and it is recorded as Rejected.`, "Reject"))) return;
        await api(`/api/files/${f.id}/reject`, { method: "POST" });
        $("upload-result").replaceChildren(el("p", { class: "muted" }, `Rejected: ${f.filename}. No data was added.`)); $("upload-file").value = "";
      } }, "Reject"),
      el("button", { class: "secondary", onclick: close }, "Close without approving")),
    msg,
    el("div", { class: "preview" }, el("table", {},
      el("thead", {}, el("tr", {}, el("th", {}, "#"), ...f.header.map((h) => el("th", {}, h)))),
      el("tbody", {}, ...f.rows.map((r, i) => el("tr", {}, el("td", {}, String(i + 2)), ...r.map((c) => el("td", {}, c)))))))));
}

const STATUS_CLASS = { Approved: "ok", Rejected: "bad", Removed: "gone" };
async function renderHistory() {
  show("history");
  const q = $("hist-search").value.trim();
  $("hist-clear").hidden = !q;
  const rows = await api(`/api/files?q=${encodeURIComponent(q)}`);
  $("history").replaceChildren(...(rows.length ? rows.map((f) => el("li", {},
    el("div", { class: "body" }, el("strong", {}, f.filename, " ", el("span", { class: `badge status ${STATUS_CLASS[f.status]}` }, f.status)),
      el("span", { class: "muted" }, `Uploaded ${f.uploaded_at} by ${f.uploaded_by_name} · ${f.kind_label} · ${kb(f.size_bytes)}`
        + (f.status !== "Rejected" ? ` · ${f.row_count.toLocaleString("en-US")} rows` : "")
        + (f.status === "Removed" ? ` · removed ${f.removed_at} by ${f.removed_by_name}` : "")),
      f.status === "Rejected" && f.error ? el("span", { class: "muted" }, f.error) : null),
    f.status === "Approved" ? el("button", { class: "danger", onclick: async () => {
      if (!(await confirmBox("Remove file?", `Remove ${f.filename}? Its data stops counting in dashboards and analytics, every user gets an announcement, and reports and snapshots already created do not change.`, "Remove"))) return;
      try { await api(`/api/files/${f.id}/remove`, { method: "POST" }); toast(`${f.filename} removed; all users were told`); renderHistory(); }
      catch (e) { $("hist-error").textContent = e.message; }
    } }, "Remove") : null))
    : [empty(q ? `No file name matches "${q}".` : "The upload history is empty.")]));
}
let histTimer;
$("hist-search").oninput = () => { clearTimeout(histTimer); histTimer = setTimeout(() => renderHistory().catch(showError), 250); };
$("hist-clear").onclick = () => { $("hist-search").value = ""; renderHistory().catch(showError); };

async function renderActionLog() {
  show("actionlog");
  const q = $("alog-search").value.trim();
  $("alog-clear").hidden = !q;
  const rows = await api(`/api/action-log?member=${encodeURIComponent(q)}`);
  const copy = { available: "", deleted_copy: " · deleted by owner, copy kept", copy_removed: " · copy no longer available" };
  $("actionlog").replaceChildren(...(rows.length ? rows.map((r) => el("li", {},
    el("a", { href: `#/logitem/${r.id}` }, el("strong", {}, `${r.member_name} · ${r.action_label}` + (r.scheduled ? " (scheduled)" : "")),
      el("span", { class: "muted" }, `${r.created_at} · ${r.item_name}${copy[r.item_status]}`))))
    : [empty(q ? `No entry matches the member name "${q}".` : "No actions have been recorded.")]));
}
let alogTimer;
$("alog-search").oninput = () => { clearTimeout(alogTimer); alogTimer = setTimeout(() => renderActionLog().catch(showError), 250); };
$("alog-clear").onclick = () => { $("alog-search").value = ""; renderActionLog().catch(showError); };

async function renderLogItem(id) {
  show("logitem", "actionlog");
  $("li-body").replaceChildren(); $("li-copy").hidden = true;
  let d;
  try { d = await api(`/api/action-log/${id}/item`); }
  catch (e) {
    if (e.status === 410) { $("li-name").textContent = "Copy no longer available"; $("li-meta").textContent = ""; $("li-copy").hidden = false; $("li-copy").textContent = e.message; return; }
    throw e;
  }
  const e = d.entry;
  $("li-name").textContent = e.item_name;
  $("li-meta").textContent = `${e.action_label || (e.action === "pdf_export" ? "PDF export" : "Dashboard capture")} by ${e.member_name} · ${e.created_at}`;
  if (e.item_status === "deleted_copy") { $("li-copy").hidden = false; $("li-copy").textContent = `The owner deleted this item. This saved copy is kept until ${e.copy_until}.`; }
  if (d.item_type === "snapshot") {
    const grid = el("div", { class: "grid", id: "li-widgets" });
    $("li-body").replaceChildren(el("p", {}, `${d.item.data.period.label}: ${d.item.data.period.dates_text}`), grid);
    snapshotBody(d.item, "li-widgets");
  } else {
    $("li-body").replaceChildren(el("div", { class: "toolbar" }, el("a", { class: "button", href: `/api/action-log/${id}/pdf`, target: "_blank" }, "Open PDF")),
      el("iframe", { class: "pdf", src: `/api/action-log/${id}/pdf#view=FitH`, title: "PDF report" }));
  }
}

// ------------------------------------------------------------------ công cụ demo

async function renderDemo() {
  show("demo");
  const s = await api("/api/dev/state");
  $("demo-switches").replaceChildren(...Object.entries(s.switches).map(([k, v]) => el("label", { class: "switch" },
    el("input", { type: "checkbox", checked: v.on, onchange: async (e) => {
      await api(`/api/dev/switches/${k}`, { method: "PUT", json: { on: e.target.checked } }); toast(`${v.label}: ${e.target.checked ? "on" : "off"}`);
    } }), v.label)));
  $("demo-mailbox").replaceChildren(...(s.mailbox.length ? s.mailbox.map((x) => el("li", {},
    el("div", { class: "body" }, el("strong", {}, x.subject),
      el("span", { class: "muted" }, `to ${x.to_email} · ${x.status} · attempts ${x.attempt} · queued ${x.queued_at}` + (x.sent_at ? ` · sent ${x.sent_at}` : "")))))
    : [empty("The mailbox is empty.")]));
}
$("demo-refresh").onclick = async () => { const r = await api("/api/dev/refresh", { method: "POST" }); $("demo-result").textContent = `Refreshed at ${r.refreshed_at}; alert rules checked.`; renderDemo(); refreshUnread(); };
$("demo-mail").onclick = async () => { const r = await api("/api/dev/send-mail", { method: "POST" }); $("demo-result").textContent = `${r.processed} email(s) processed.`; renderDemo(); };
$("demo-schedules").onclick = async () => {
  try { const r = await api("/api/dev/run-my-schedules", { method: "POST" }); $("demo-result").textContent = r.runs.length ? `${r.runs.length} scheduled report(s) run. See Notifications and Reports.` : "You have no scheduled reports (Business Users only)."; refreshUnread(); }
  catch (e) { $("demo-result").textContent = e.message; }
};

// ------------------------------------------------------------------ điều hướng

const ROUTES = {
  "Business User": { dashboard: renderDashboard, analytics: renderAnalytics, reports: renderReports, report: renderReport,
    snapshots: renderSnapshots, snapshot: renderSnapshot, alerts: renderAlerts, mygroups: renderMyGroups, profile: renderProfile,
    drill: () => (drillPoint ? openDrill(drillPoint) : renderAnalytics()) },
  "User Administrator": { groups: renderGroups, group: renderGroup, accounts: renderAccounts, memberlog: renderMemberLog },
  "Data Manager": { upload: async () => show("upload"), history: renderHistory, actionlog: renderActionLog, logitem: renderLogItem },
};

async function route() {
  if (!me) { try { await loadMe(); } catch { return; } }
  const [, page, id] = (location.hash || "").split("/");
  const fn = page === "notifications" ? renderNotifications : page === "demo" ? renderDemo : ROUTES[me.system_role][page];
  try {
    refreshUnread();
    if (!page) { location.hash = "#/" + HOME[me.system_role]; return; }
    if (!fn) { $("error-text").textContent = "No access: you do not have permission to view or change this item."; show("error"); return; }
    await fn(id);
  } catch (e) { showError(e); }
}

window.addEventListener("hashchange", route);
route();
