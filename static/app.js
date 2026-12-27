"use strict";
const $ = (selector, root = document) => root.querySelector(selector);
const root = $("#root"), dialog = $("#detail");
const state = { token: null, me: null, options: null, items: [], filters: { q: "", result: "", window: "open", sort: "deadline" } };

const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const store = {
  get() { try { return localStorage.getItem("st_token"); } catch { return null; } },
  set(t) { try { t ? localStorage.setItem("st_token", t) : localStorage.removeItem("st_token"); } catch { /* storage blocked */ } }
};

async function api(path, method = "GET", data) {
  let res;
  try {
    res = await fetch("/api" + path, {
      method,
      headers: { "Content-Type": "application/json", ...(state.token && { Authorization: "Bearer " + state.token }) },
      body: data && JSON.stringify(data)
    });
  } catch { throw new Error("Cannot reach the server. Check that it is running."); }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && state.token) signOut();
    throw Object.assign(new Error(json.error || "Something went wrong"), { fields: json.fields });
  }
  return json;
}

function toast(message) {
  const host = dialog.open ? dialog : document.body;
  host.append($("#toast"));
  $("#toast").innerHTML = `<div>${esc(message)}</div>`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => ($("#toast").innerHTML = ""), 3500);
}

/* ---------- shared pieces ---------- */
const TONE = { Eligible: "ok", "Not Eligible": "bad", "Needs Review": "warn", Expired: "off", "Due today": "bad", Urgent: "bad", Approaching: "warn", Open: "ok", Submitted: "ok", "Ready to Apply": "ok", "Documents Pending": "warn", "Not Started": "off" };
const badge = (text, label = text) => `<span class="badge ${TONE[text] || ""}">${esc(label)}</span>`;
const nice = iso => new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const daysText = n => n < 0 ? `${-n} day${n === -1 ? "" : "s"} ago` : n === 0 ? "today" : `${n} day${n === 1 ? "" : "s"} left`;
const bar = pct => `<div class="bar" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct}%"></i></div>`;
const deadline = (label, d) => `<div class="row small"><span>${label}: <b>${nice(d.date)}</b></span>${badge(d.status, d.days_left < 0 ? "Expired" : daysText(d.days_left))}</div>`;
const sourceBadge = i => i.is_demo ? '<span class="badge off">Demo record</span>' : '<span class="badge">Official scheme</span>';
const safeUrl = url => {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
};

const link = (url, text) => {
  const safe = safeUrl(url);
  return safe
    ? `<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(text)} ↗</a>`
    : esc(text);
};
function provenance(i) {
  if (i.is_demo) return `<div class="why warn"><b>Demo record.</b> Fictional. There is no source to check.</div>`;
  return `<div class="why source"><b>Source check: ${nice(i.last_verified)}</b>
    <p class="small">${link(i.source_url, "Scheme guideline")} · ${link(i.deadline_source_url, "Deadlines on NSP")}
    ${i.extra_sources.map((u, n) => " · " + link(u, "Reference " + (n + 1))).join("")}</p>
    <p class="small">Dates can change. Confirm on the portal before relying on them.</p>
    ${i.verification_notes.length ? `<b>Still to confirm</b><ul class="small">${i.verification_notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}</div>`;
}
const statusLabel = s => s === "Submitted" ? "Submitted (self-reported)" : s;
const empty = (text, link = "") => `<div class="empty">${text} ${link}</div>`;
const demoBanner = `<div class="banner"><b>Mixed data.</b> "Official scheme" records cite government sources. "Demo record" entries are fictional. Confirm rules and dates on the official portal.</div>`;

/* ---------- profile form (register and edit) ---------- */
function profileFields(p = {}) {
  const input = (name, label, attrs = "", cls = "") => `<label class="${cls}">${label}<input name="${name}" value="${esc(p[name])}" ${attrs}><span class="err" data-for="${name}"></span></label>`;
  const select = (name, label, list) => `<label>${label}<select name="${name}" required><option value="">Select…</option>${list.map(o => {
    const [value, text] = Array.isArray(o) ? o : [o, o];
    return `<option value="${esc(value)}" ${String(p[name]) === String(value) ? "selected" : ""}>${esc(text)}</option>`;
  }).join("")}</select><span class="err" data-for="${name}"></span></label>`;
  const o = state.options;
  return input("full_name", "Full name", 'required minlength="2" maxlength="80" autocomplete="name"')
    + input("email", "Email", 'type="email" required autocomplete="email"')
    + input("college", "College name", 'required minlength="2" maxlength="120"', "full")
    + select("course", "Course", o.courses)
    + select("year", "Current academic year", [[1, "1st year"], [2, "2nd year"], [3, "3rd year"], [4, "4th year"], [5, "5th year"]])
    + select("marks_type", "Marks given as", [["percentage", "Percentage"], ["cgpa", "CGPA (out of 10)"]])
    + input("marks", "Marks or CGPA", 'type="number" step="0.01" min="0" max="100" required')
    + input("percentage_equivalent", "Official % equivalent (CGPA only, optional)", 'type="number" step="0.01" min="0" max="100"', "full")
    + input("income", "Annual family income (₹)", 'type="number" step="1" min="0" required')
    + select("category", "Category", o.categories)
    + select("state", "State of domicile", o.states);
}

function formData(form) {
  const data = Object.fromEntries(new FormData(form));
  if (data.percentage_equivalent === "" || data.marks_type === "percentage") data.percentage_equivalent = null;
  return data;
}

function bindForm(form, action) {
  const sync = () => {
    const type = form.elements.marks_type;
    if (!type) return;
    form.elements.marks.max = type.value === "cgpa" ? 10 : 100;
    form.elements.percentage_equivalent.closest("label").hidden = type.value !== "cgpa";
  };
  form.addEventListener("change", sync);
  sync();
  form.addEventListener("submit", async event => {
    event.preventDefault();
    form.querySelectorAll(".err").forEach(e => (e.textContent = ""));
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try { await action(formData(form)); }
    catch (error) {
      for (const [name, message] of Object.entries(error.fields || {})) {
        const slot = form.querySelector(`[data-for="${name}"]`);
        if (slot) slot.textContent = message;
      }
      toast(error.message);
    } finally { button.disabled = false; }
  });
}

/* ---------- auth ---------- */
function authView(mode = "login") {
  const register = mode === "register";
  root.innerHTML = `<div class="auth">
    <section class="pitch"><b>ScholarTrack</b><h1>Know what you can apply for. Be ready before it closes.</h1>
      <p>Smart Scholarship Discovery &amp; Application Readiness Platform</p><p class="small">Team QuadraTech · HLT-WEB-16</p></section>
    <section class="authbox"><h1>${register ? "Create your profile" : "Welcome back"}</h1><br>
      <form class="form">${register ? profileFields() : `<label class="full">Email<input name="email" type="email" required autocomplete="email"></label>`}
        <label class="full">Password${register ? " (at least 8 characters)" : ""}<input name="password" type="password" required ${register ? 'minlength="8" autocomplete="new-password"' : 'autocomplete="current-password"'}><span class="err" data-for="password"></span></label>
        <button type="submit" class="full">${register ? "Create account" : "Sign in"}</button>
      </form>
      <p class="muted" style="margin-top:14px">${register ? "Already registered?" : "New here?"} <a href="#" id="switch">${register ? "Sign in" : "Create an account"}</a></p>
    </section></div>`;
  $("#switch").onclick = e => { e.preventDefault(); authView(register ? "login" : "register"); };
  bindForm($("form", root), async data => {
    const { token } = await api(register ? "/register" : "/login", "POST", data);
    state.token = token; store.set(token);
    location.hash = "#dashboard";
    await start();
  });
}

function signOut() {
  state.token = state.me = null; store.set(null);
  if (dialog.open) dialog.close();
  authView();
}

/* ---------- pages ---------- */
const PAGES = { dashboard: "Dashboard", discover: "Discover", applications: "My Applications", deadlines: "Deadlines", profile: "My Profile" };
const currentPage = () => (PAGES[location.hash.slice(1)] ? location.hash.slice(1) : "dashboard");

async function render() {
  if (!state.me) return;
  const page = currentPage();
  root.innerHTML = `<div class="shell"><aside><div class="brand">ScholarTrack</div>
    ${Object.entries(PAGES).map(([key, name]) => `<a href="#${key}" ${key === page ? 'class="active" aria-current="page"' : ""}>${name}</a>`).join("")}
    <div class="who"><div class="name small">${esc(state.me.full_name)}</div><button class="ghost small" data-act="signout">Sign out</button></div></aside>
    <main id="main"><div class="loading">Loading…</div></main></div>`;
  try {
    const [items, summary] = await Promise.all([api("/scholarships"), page === "dashboard" ? api("/dashboard") : null]);
    state.items = items;
    if (page !== currentPage()) return;
    views[page](summary);
  } catch (error) {
    const main = $("#main");
    if (main) main.innerHTML = empty(esc(error.message), '<button data-act="retry">Try again</button>');
  }
}

const heading = (title, sub) => `<div class="head"><h1>${title}</h1><p class="muted">${sub}</p></div>`;

const views = {
  dashboard(s) {
    const stat = (value, label, cls = "") => `<div class="card stat ${cls}"><b>${value}</b><span class="muted">${label}</span></div>`;
    const results = state.items.filter(i => i.application_info.days_left >= 0);
    const rest = s.open - s.eligible - s.needs_review;
    const a = 100 * s.eligible / (s.open || 1), b = a + 100 * s.needs_review / (s.open || 1);
    const active = state.items.filter(i => i.status !== "Not Started");
    const picks = results.filter(i => i.eligibility.result === "Eligible" && i.status === "Not Started")
      .sort((x, y) => x.application_info.days_left - y.application_info.days_left).slice(0, 3);
    $("#main").innerHTML = heading(`Hello, ${esc(state.me.full_name.split(" ")[0])}`, "Your scholarship readiness at a glance") + demoBanner
      + `<div class="stats">${stat(s.eligible, "Open and eligible", "hero")}${stat(s.total, `Scholarships listed (${s.open} open)`)}${stat(s.started, "Applications started")}${stat(s.pending_documents, "Pending documents")}${stat(s.deadlines.filter(d => d.days_left >= 0).length, "Upcoming deadlines")}</div>
      <div class="two">
        <section class="card"><h2>Open scholarships for you</h2><div class="donutwrap">
          <div class="donut" data-label="${s.open}" role="img" aria-label="${s.eligible} eligible, ${s.needs_review} need review, ${rest} not eligible" style="background:conic-gradient(#1e9e68 0 ${a}%,#e9a21f ${a}% ${b}%,#d8d8e8 ${b}% 100%)"></div>
          <div class="key"><div><i style="background:#1e9e68"></i>${s.eligible} eligible</div><div><i style="background:#e9a21f"></i>${s.needs_review} to review</div><div><i style="background:#d8d8e8"></i>${rest} not eligible</div></div></div></section>
        <section class="card"><h2>Deadlines to act on</h2><ul class="list">${s.deadlines.slice(0, 5).map(d => `<li class="row"><span><a href="#" data-open="${d.scholarship_id}">${esc(d.name)}</a><br><span class="small muted">${d.kind} · ${nice(d.date)}</span></span>${badge(d.status, daysText(d.days_left))}</li>`).join("") || "<li class='muted'>Start an application to see its deadlines here.</li>"}</ul></section>
        <section class="card"><h2>Application progress</h2><ul class="list">${active.map(i => `<li><div class="row"><a href="#" data-open="${i.id}">${esc(i.name)}</a>${badge(i.status, statusLabel(i.status))}</div>${bar(i.completion)}<span class="small muted">${i.documents_done} of ${i.documents.length} documents ready</span></li>`).join("") || "<li class='muted'>No applications yet. <a href='#discover'>Find a scholarship</a></li>"}</ul></section>
        <section class="card"><h2>Suggested next</h2><ul class="list">${picks.map(i => `<li class="row"><span><a href="#" data-open="${i.id}">${esc(i.name)}</a><br><span class="small amount">${esc(i.benefit)}</span></span>${badge(i.application_info.status, daysText(i.application_info.days_left))}</li>`).join("") || "<li class='muted'>No new confirmed matches. Check the ones that need review.</li>"}</ul></section>
      </div>`;
  },

  discover() {
    const f = state.filters;
    const opts = (name, list) => `<select data-filter="${name}" aria-label="${name}">${list.map(([v, t]) => `<option value="${v}" ${f[name] === v ? "selected" : ""}>${t}</option>`).join("")}</select>`;
    $("#main").innerHTML = heading("Discover scholarships", "Eligibility is checked against your profile") + demoBanner
      + `<div class="filters"><input type="search" data-filter="q" aria-label="Search" placeholder="Search by name, provider or keyword" value="${esc(f.q)}">
        ${opts("result", [["", "All results"], ["Eligible", "Eligible"], ["Needs Review", "Needs Review"], ["Not Eligible", "Not Eligible"]])}
        ${opts("window", [["open", "Open now"], ["closed", "Closed"], ["", "All dates"]])}
        ${opts("sort", [["deadline", "Closing soonest"], ["amount", "Highest amount"], ["name", "Name A–Z"]])}</div><div class="grid" id="cards"></div>`;
    drawCards();
  },

  applications() {
    const mine = state.items.filter(i => i.status !== "Not Started");
    $("#main").innerHTML = heading("My applications", "Your own tracker. ScholarTrack does not submit anything to a scholarship portal.")
      + (mine.length ? `<div class="grid">${mine.map(i => `<article class="card sch"><div>${badge(i.status, statusLabel(i.status))}</div><h3>${esc(i.name)}</h3>
          <div>${bar(i.completion)}<span class="small muted">${i.completion}% · ${i.documents_done} of ${i.documents.length} documents</span></div>
          ${deadline("Apply by", i.application_info)}${deadline("College verification", i.verification_info)}
          ${i.college_verified ? '<span class="small">✔ College verification recorded</span>' : ""}
          <div class="foot"><button data-open="${i.id}">Continue</button></div></article>`).join("")}</div>`
        : empty("You have not started any application.", "<a href='#discover'>Browse scholarships</a>"));
  },

  deadlines() {
    const rows = state.items.flatMap(i => [["Application", i.application_info], ["College verification", i.verification_info]]
      .map(([kind, d]) => ({ ...d, kind, item: i })));
    const table = (title, list) => `<section class="card" style="margin-bottom:16px"><h2>${title} (${list.length})</h2>${list.length ? `<div class="scroll"><table class="table">
      <thead><tr><th>Scholarship</th><th>Deadline type</th><th>Date</th><th>Days remaining</th><th>Status</th></tr></thead><tbody>
      ${list.map(r => `<tr><td><a href="#" data-open="${r.item.id}">${esc(r.item.name)}</a><br><span class="small muted">${statusLabel(r.item.status)}</span></td><td>${r.kind}</td><td>${nice(r.date)}</td><td>${daysText(r.days_left)}</td><td>${badge(r.status)}</td></tr>`).join("")}
      </tbody></table></div>` : "<p class='muted'>Nothing here.</p>"}</section>`;
    $("#main").innerHTML = heading("Deadline tracker", "Application and college verification dates are tracked separately")
      + table("Upcoming", rows.filter(r => r.days_left >= 0).sort((a, b) => a.days_left - b.days_left))
      + table("Expired", rows.filter(r => r.days_left < 0).sort((a, b) => b.days_left - a.days_left));
  },

  profile() {
    $("#main").innerHTML = heading("My profile", "Eligibility updates as soon as you save")
      + `<form class="card form">${profileFields(state.me)}<button type="submit" class="full">Save profile</button></form>`;
    bindForm($("#main form"), async data => { state.me = await api("/profile", "PUT", data); toast("Profile saved"); });
  }
};

function drawCards() {
  const f = state.filters, q = f.q.trim().toLowerCase();
  const list = state.items.filter(i =>
    (!q || [i.name, i.provider, i.description, i.benefit].join(" ").toLowerCase().includes(q)) &&
    (!f.result || i.eligibility.result === f.result) &&
    (!f.window || (f.window === "open") === (i.application_info.days_left >= 0)))
    .sort({ deadline: (a, b) => a.application_info.days_left - b.application_info.days_left, amount: (a, b) => b.amount - a.amount, name: (a, b) => a.name.localeCompare(b.name) }[f.sort]);
  $("#cards").innerHTML = list.map(i => `<article class="card sch">
    <div class="row">${badge(i.eligibility.result)}${sourceBadge(i)}${i.status !== "Not Started" ? badge(i.status, statusLabel(i.status)) : ""}</div>
    <div><h3>${esc(i.name)}</h3><span class="small muted">${esc(i.provider)}</span></div>
    <div class="amount">${esc(i.benefit)}</div><p class="small">${esc(i.description)}</p>
    <div class="small muted">${requirements(i).slice(0, 2).join(" · ")}</div>
    ${deadline("Apply by", i.application_info)}${deadline("College verification", i.verification_info)}
    ${i.is_demo ? "" : `<span class="small muted">Dates checked ${nice(i.last_verified)}</span>`}
    <div class="foot"><button data-open="${i.id}">Check eligibility &amp; documents</button></div></article>`).join("")
    || empty("No scholarships match these filters.", '<button data-act="reset">Reset filters</button>');
}

const allowed = list => list.map(v => String(v).replace(/\?$/, " (to confirm)")).join(", ");
const inr = n => "₹" + n.toLocaleString("en-IN");
function requirements(i) {
  return [
    i.min_percentage != null ? `Minimum marks ${i.min_percentage}%` : "No minimum marks",
    i.max_income != null ? `Family income up to ${inr(i.max_income)}` : "No income limit",
    i.courses.length && `Courses: ${allowed(i.courses)}`,
    i.years.length && `Years: ${allowed(i.years)}`,
    i.categories.length && `Category: ${i.categories.join(", ")}`,
    i.states.length && `States: ${i.states.join(", ")}`
  ].filter(Boolean).map(esc);
}

/* ---------- detail dialog ---------- */
function openDetail(id) {
  const i = state.items.find(x => x.id === Number(id));
  if (!i) return;
  const e = i.eligibility, started = i.status !== "Not Started", submitted = i.status === "Submitted";
  const closed = i.application_info.days_left < 0, ready = i.documents_done === i.documents.length;
  const why = (title, list, cls) => list.length ? `<div class="why ${cls}"><b>${title}</b><ul>${list.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div>` : "";
  const actions = !started
    ? `<button data-app="POST" ${closed ? "disabled" : ""}>${closed ? "Applications closed" : "Start application"}</button>`
    : (submitted
        ? `<button class="ghost" data-patch='{"submitted":false}'>Undo submitted</button>
           <button data-patch='{"college_verified":${!i.college_verified}}'>${i.college_verified ? "Undo college verification" : "Mark college verification done"}</button>`
        : `<button data-patch='{"submitted":true}' ${ready ? "" : "disabled"}>I have submitted on the official site</button>`)
      + `<button class="ghost" data-app="DELETE">Stop tracking</button>`;
  dialog.innerHTML = `<div class="sheet" data-id="${i.id}">
    <div class="row"><div>${badge(e.result)} ${sourceBadge(i)} ${badge(i.status, statusLabel(i.status))}</div><button class="ghost" data-act="close">Close</button></div>
    <div><h2>${esc(i.name)}</h2><span class="muted small">${esc(i.provider)}</span><p>${esc(i.description)}</p><p class="amount">${esc(i.benefit)}</p></div>
    <div>${deadline("Apply by", i.application_info)}${deadline("College verification", i.verification_info)}</div>
    ${provenance(i)}
    <div><h3>Eligibility requirements</h3><ul>${requirements(i).map(r => `<li>${r}</li>`).join("")}</ul></div>
    ${why("Requirements met", e.met, "ok")}${why("Requirements not met", e.failed, "bad")}${why("Conditions to verify", e.review, "warn")}
    <p class="small muted">This is a screening based on details you entered. The provider makes the final decision.</p>
    <div><div class="row"><h3>Document checklist</h3><span>${i.completion}% complete · ${i.documents.length - i.documents_done} pending</span></div>${bar(i.completion)}
      ${i.documents.map(d => `<label class="check"><input type="checkbox" data-doc="${d.id}" ${d.completed ? "checked" : ""}>${esc(d.name)}</label>`).join("")}</div>
    ${started && !submitted && !ready ? '<p class="small muted">Tick every document to unlock "I have submitted".</p>' : ""}
    ${submitted ? `<p class="small">You recorded this as submitted on ${nice(i.submitted_on)}. ScholarTrack has not verified it with the provider.</p>` : ""}
        <div class="row" style="justify-content:flex-start">
      ${safeUrl(i.url) ? `<a class="btn ghost" href="${esc(safeUrl(i.url))}" target="_blank" rel="noopener noreferrer">${i.is_demo ? "Open placeholder link (demo)" : "Visit official website"} ↗</a>` : ""}
      ${actions}
    </div></div>`;
  if (!dialog.open) dialog.showModal();
}

/* Save, then redraw the dialog and the page behind it from fresh server data. */
async function change(id, request) {
  try { await request(); }
  catch (error) { toast(error.message); }
  try {
    const page = currentPage();
    const [items, summary] = await Promise.all([api("/scholarships"), page === "dashboard" ? api("/dashboard") : null]);
    state.items = items;
    if (page !== "profile") views[page](summary);
    if (dialog.open) {
      const scroll = dialog.scrollTop;
      openDetail(id);
      dialog.scrollTop = scroll;
    }
  } catch (error) { toast(error.message); }
}

document.addEventListener("click", event => {
  const t = event.target.closest("[data-open],[data-act],[data-app],[data-patch]");
  if (!t) return;
  const id = dialog.querySelector(".sheet")?.dataset.id;
  if (t.dataset.open) { event.preventDefault(); openDetail(t.dataset.open); }
  else if (t.dataset.app) change(id, () => api(`/applications/${id}`, t.dataset.app));
  else if (t.dataset.patch) change(id, () => api(`/applications/${id}`, "PATCH", JSON.parse(t.dataset.patch)));
  else if (t.dataset.act === "close") dialog.close();
  else if (t.dataset.act === "signout") api("/logout", "POST").catch(() => {}).finally(signOut);
  else if (t.dataset.act === "retry") render();
  else if (t.dataset.act === "reset") { Object.assign(state.filters, { q: "", result: "", window: "open" }); views.discover(); }
});
document.addEventListener("change", event => {
  const doc = event.target.dataset.doc;
  if (doc) change(dialog.querySelector(".sheet").dataset.id, () => api(`/documents/${doc}`, "PUT", { completed: event.target.checked }));
});
document.addEventListener("input", event => {
  const name = event.target.dataset.filter;
  if (name) { state.filters[name] = event.target.value; drawCards(); }
});
window.addEventListener("hashchange", () => { if (dialog.open) dialog.close(); render(); });

async function start() {
  try {
    state.options ||= await api("/options");
    state.token ||= store.get();
    if (!state.token) return authView();
    state.me = await api("/profile");
    await render();
  } catch (error) {
    if (state.token || !state.options) root.innerHTML = empty(esc(error.message), '<button onclick="location.reload()">Try again</button>');
  }
}
start();
