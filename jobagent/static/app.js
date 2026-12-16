const STATUSES = ["new", "shortlist", "applied", "interviewing", "offer", "ignored", "rejected"];

// ---------- tabs ----------
function showTab(name) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelector(".tab-btn.active")?.scrollIntoView({ inline: "nearest", block: "nearest" });
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === name + "-tab"));
  if (name === "pipeline") loadPipeline();
  if (name === "help") loadHelp();
  history.replaceState(null, "", "#" + name);
}
// Links to a tab (the header's Help link, links inside Help answers).
document.addEventListener("click", e => {
  const a = e.target.closest("a[data-tab]");
  if (!a) return;
  e.preventDefault();
  if (typeof closeModal === "function") closeModal();
  showTab(a.dataset.tab);
  window.scrollTo(0, 0);
});

// ---------- help ----------
// Questions and answers from docs/FAQ.md, grouped by topic, searchable.
let helpLoaded = false;
async function loadHelp() {
  if (helpLoaded) return;
  helpLoaded = true;
  const sections = await (await fetch("/api/help")).json();
  document.getElementById("help-sections").innerHTML = sections.map(s =>
    `<a href="#help-${s.id}" data-jump="${s.id}">${escapeHtml(s.title)}</a>`).join("");
  document.getElementById("help-list").innerHTML = sections.map(s => `
    <section class="help-section" id="help-${s.id}">
      <h3>${escapeHtml(s.title)}</h3>
      ${s.items.map(i => `<details class="help-item" data-text="${escapeHtml((i.q + " " + i.text).toLowerCase())}">
        <summary>${escapeHtml(i.q)}</summary><div class="help-answer">${i.html}</div></details>`).join("")}
    </section>`).join("");
  document.querySelectorAll("[data-jump]").forEach(a => a.addEventListener("click", e => {
    e.preventDefault();
    document.getElementById("help-" + a.dataset.jump).scrollIntoView({ behavior: "smooth", block: "start" });
  }));
  document.getElementById("help-search").addEventListener("input", e => {
    const words = e.target.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    document.querySelectorAll(".help-section").forEach(sec => {
      let any = false;
      sec.querySelectorAll(".help-item").forEach(item => {
        const hit = words.every(w => item.dataset.text.includes(w));
        item.classList.toggle("hidden", !hit);
        item.open = words.length > 0 && hit;
        any ||= hit; shown += hit;
      });
      sec.classList.toggle("hidden", !any);
    });
    document.getElementById("help-sections").classList.toggle("hidden", words.length > 0);
    document.getElementById("help-empty").classList.toggle("hidden", shown > 0);
  });
}
document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => showTab(btn.dataset.tab));
});

function escapeHtml(s) {
  // Escapes quotes too, not just <>& — several call sites use this inside
  // attribute values (title="...", value="...") where an unescaped quote
  // would break out of the attribute.
  return (s ?? "").toString()
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function safeHref(url) {
  // Only allow http(s) links as hrefs — blocks javascript:/data: URI XSS
  // even after HTML-escaping, since an escaped javascript: URI still runs.
  try {
    const u = new URL(url, window.location.origin);
    if (u.protocol === "http:" || u.protocol === "https:") return escapeHtml(url);
  } catch (e) { /* invalid URL */ }
  return "#";
}

function closeModal() {
  document.getElementById("modal-backdrop").classList.add("hidden");
  const modal = document.getElementById("modal");
  modal.innerHTML = "";
  delete modal.dataset.sticky;
}
document.getElementById("modal-backdrop").addEventListener("click", e => {
  // A "sticky" modal (the setup wizard) only closes from its own buttons.
  if (e.target.id === "modal-backdrop" && !document.getElementById("modal").dataset.sticky) closeModal();
});
function openModal(html) {
  document.getElementById("modal").innerHTML = html;
  document.getElementById("modal-backdrop").classList.remove("hidden");
  document.querySelectorAll(".close-x").forEach(b => b.addEventListener("click", closeModal));
}

function fillSelect(select, values, placeholder) {
  const current = select.value;
  select.innerHTML = `<option value="">${placeholder}</option>` +
    values.map(v => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join("");
  select.value = current;
}

// ---------- summary ----------
async function loadSummary() {
  const r = await fetch("/api/status");
  const s = await r.json();
  const el = document.getElementById("summary");
  const parts = STATUSES.map(st => `<span class="${s.counts[st] ? "" : "zero"}"><b>${s.counts[st] ?? 0}</b> ${st}</span>`);
  parts.push(`<span><b>${s.total}</b> total</span>`);
  parts.push(`<span><b>${s.contacts}</b> contacts</span>`);
  el.innerHTML = parts.join("");
  loadReminders();
}

// On narrow screens tables show as cards; each cell carries its column name.
function labelCells(tbody) {
  const heads = [...tbody.closest("table").querySelectorAll("thead th")].map(th => th.textContent.trim());
  tbody.querySelectorAll("tr").forEach(tr => [...tr.children].forEach((td, i) => {
    if (heads[i]) td.dataset.label = heads[i];
    td.classList.toggle("blank", td.textContent.trim() === "—");
  }));
}

// ---------- needs your attention ----------
// Status moves suggested by replies from employers (accept or dismiss), and
// applications that have had no news for the follow-up period.
const STATUS_WORDS = { applied: "an application confirmation", interviewing: "an interview invitation",
                       offer: "an offer", rejected: "a rejection" };
async function loadReminders() {
  const box = document.getElementById("reminders");
  const r = await (await fetch("/api/reminders")).json();
  const n = r.updates.length + r.follow_ups.length;
  box.classList.toggle("hidden", !n);
  if (!n) { box.innerHTML = ""; return; }
  // Starts open, except on phones where it would push the page down.
  const open = box.querySelector("details")?.open ?? !matchMedia("(max-width: 720px)").matches;
  box.innerHTML = `<details ${open ? "open" : ""}><summary>Needs your attention <span class="count-pill">${n}</span></summary>
    ${r.updates.map(u => `
      <div class="reminder" data-sid="${u.id}">
        <div class="reminder-text"><b>${escapeHtml(u.company)}</b> · ${escapeHtml(u.title)}
          <div class="hint">An email${u.sender ? ` from ${escapeHtml(u.sender)}` : ""} looks like ${STATUS_WORDS[u.status]}:
            “${escapeHtml(u.evidence)}”</div></div>
        <div class="reminder-actions">
          <button type="button" class="primary" data-accept="true">Move to ${escapeHtml(u.status)}</button>
          <button type="button" data-accept="false">Not right</button>
          <button type="button" class="link-button" data-open="${u.job_id}">View job</button>
        </div>
      </div>`).join("")}
    ${r.follow_ups.map(f => `
      <div class="reminder follow" data-jid="${f.id}">
        <div class="reminder-text"><b>${escapeHtml(f.company)}</b> · ${escapeHtml(f.title)}
          <div class="hint">No news for ${f.days_quiet} days (${escapeHtml(f.status)}). Time to follow up?</div></div>
        <div class="reminder-actions">
          <button type="button" data-followed="${f.id}">I followed up</button>
          <button type="button" class="link-button" data-open="${f.id}">View job</button>
        </div>
      </div>`).join("")}
  </details>`;
  box.querySelectorAll("[data-accept]").forEach(b => b.addEventListener("click", async () => {
    const sid = b.closest(".reminder").dataset.sid;
    const res = await fetch(`/api/suggestions/${sid}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ accept: b.dataset.accept === "true" }),
    });
    if (!res.ok) alert((await res.json()).error);
    loadSummary(); loadJobs(); loadPipeline();
  }));
  box.querySelectorAll("[data-followed]").forEach(b => b.addEventListener("click", async () => {
    await fetch(`/api/jobs/${b.dataset.followed}/notes`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: "Followed up" }),
    });
    loadReminders(); loadPipeline();
  }));
  box.querySelectorAll("[data-open]").forEach(b => b.addEventListener("click", () => showJobDetail(Number(b.dataset.open))));
}

// Ingest stores everything a source hands back — a company's whole board,
// every RSS item — the matcher only scores/rejects after the fact. Default
// the score filter to the same bar config.json's min_score already applies,
// so listings the matcher already rejected (Account Executive, Graphic
// Designer, ...) aren't the first thing shown. One-shot: only runs before
// the initial loadJobs(), never overwrites a filter you've since changed.
async function applyDefaultScoreFilter() {
  try {
    const s = await (await fetch("/api/status")).json();
    const el = document.getElementById("job-min-score");
    if (s.min_score != null && !el.value) el.value = s.min_score;
  } catch (e) { /* dashboard still works with no default filter */ }
}

// ---------- filter options ----------
async function loadFilterOptions() {
  const j = await (await fetch("/api/jobs/filter-options")).json();
  fillSelect(document.getElementById("job-company-filter"), j.company, "All companies");
  fillSelect(document.getElementById("job-state-filter"), j.state, "All states");
  fillSelect(document.getElementById("job-source-filter"), j.source, "All sources");

  const c = await (await fetch("/api/contacts/filter-options")).json();
  fillSelect(document.getElementById("contact-channel-filter"), c.channel, "All channels");
}

// ---------- jobs ----------
async function loadJobs() {
  const q = document.getElementById("job-search").value.trim();
  const status = document.getElementById("job-status-filter").value;
  const company = document.getElementById("job-company-filter").value;
  const state = document.getElementById("job-state-filter").value;
  const source = document.getElementById("job-source-filter").value;
  const minScore = document.getElementById("job-min-score").value;
  const hasHm = document.getElementById("job-has-hm").checked;
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (status) params.set("status", status);
  if (company) params.set("company", company);
  if (state) params.set("state", state);
  if (source) params.set("source", source);
  if (minScore) params.set("min_score", minScore);
  if (hasHm) params.set("has_hiring_manager", "true");
  document.getElementById("job-export-link").href = "/api/export.csv?" + params.toString();
  const r = await fetch("/api/jobs?" + params.toString());
  const rows = await r.json();
  const tbody = document.getElementById("jobs-tbody");
  tbody.innerHTML = rows.map(j => {
    const cityState = [j.city, j.state].filter(Boolean).join(", ");
    const where = cityState || j.remote_label || "—";
    return `
    <tr data-id="${j.id}">
      <td title="raw score: ${j.score}"><span class="score-pill ${j.score_pct >= 70 ? "high" : j.score_pct >= 40 ? "mid" : "low"}">${j.score_pct}</span></td>
      <td class="truncate" title="${escapeHtml(j.title)}">${escapeHtml(j.title)}</td>
      <td>${escapeHtml(j.company)}</td>
      <td class="truncate" title="${escapeHtml(j.location)}">${escapeHtml(where)}</td>
      <td>${escapeHtml(j.salary_label) || "—"}</td>
      <td>
        <select class="status-select" data-id="${j.id}">
          ${STATUSES.map(s => `<option value="${s}" ${s === j.status ? "selected" : ""}>${s}</option>`).join("")}
        </select>
      </td>
      <td>${escapeHtml(j.hiring_manager) || "—"}</td>
      <td>${escapeHtml(j.source)}</td>
      <td><a href="${safeHref(j.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">open ↗</a></td>
    </tr>
  `;
  }).join("") || `<tr><td colspan="9" class="empty">No jobs match these filters. Clear them, or click <b>Find new jobs</b>.</td></tr>`;
  labelCells(tbody);

  tbody.querySelectorAll("tr[data-id]").forEach(tr => {
    tr.addEventListener("click", e => {
      if (e.target.tagName === "SELECT" || e.target.tagName === "A") return;
      showJobDetail(tr.dataset.id);
    });
  });
  tbody.querySelectorAll(".status-select").forEach(sel => {
    sel.addEventListener("click", e => e.stopPropagation());
    sel.addEventListener("change", async () => {
      await fetch(`/api/jobs/${sel.dataset.id}/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: sel.value }),
      });
      loadSummary();
    });
  });
}

async function showJobDetail(id) {
  const r = await fetch(`/api/jobs/${id}`);
  const j = await r.json();
  openModal(`
    <button class="close-x">&times;</button>
    <h2>${escapeHtml(j.title)}</h2>
    <div class="job-sub">${escapeHtml(j.company) || "Unknown company"}${j.location ? ` · ${escapeHtml(j.location)}` : ""}
      <span class="badge ${j.status}">${j.status}</span>${j.stale ? ' <span class="badge stale">stale (30+ days)</span>' : ""}</div>
    <dl class="facts">
      <div><dt>Match</dt><dd><span class="score-pill ${j.score_pct >= 70 ? "high" : j.score_pct >= 40 ? "mid" : "low"}">${j.score_pct}</span>
        <small>/100 (raw ${j.score})</small></dd></div>
      <div><dt>Salary</dt><dd>${escapeHtml(j.salary_label) || "Not listed"}</dd></div>
      <div><dt>Where</dt><dd>${[j.city, j.state, j.country].filter(Boolean).map(escapeHtml).join(", ") || escapeHtml(j.remote_label || j.location) || "—"}</dd></div>
      <div><dt>Source</dt><dd>${escapeHtml(j.source)}${j.department ? ` · ${escapeHtml(j.department)}` : ""}</dd></div>
      <div><dt>Resume for this job</dt><dd>${j.resume_path
        ? `${escapeHtml(j.resume_path.split(/[\\/]/).pop())}${/tailored/.test(j.resume_path) ? ` · <a href="/api/jobs/${j.id}/tailored-resume">Download</a>` : ""}`
        : "Your main resume"}</dd></div>
    </dl>
    ${j.facts && j.facts.length ? `<div class="field"><label>Quick facts from the posting</label>
      <div class="facts-chips">${j.facts.map(f => `<button type="button" class="fact" aria-pressed="false" data-quote="${escapeHtml(f.quote)}"><small>${escapeHtml(f.label)}</small> ${escapeHtml(f.value)}</button>`).join("")}</div>
      <div class="fact-quote hidden"></div>
      <small class="hint">Picked out of the posting's text. Click a fact to see the sentence it came from.</small></div>` : ""}
    ${(j.onsite_risk && j.onsite_risk.length) ? `<div class="field"><label>Location risk</label>
      <div class="reasons">The job description mentions ${escapeHtml(j.onsite_risk.join(", "))} —
      the location field says remote, so check before applying.</div></div>` : ""}
    <div class="field"><label>Why it matched</label><div class="reasons">${escapeHtml(j.reasons)}</div></div>
    <div class="field"><label>Hiring manager</label>
      <input id="edit-hm" value="${escapeHtml(j.hiring_manager)}" placeholder="Name, once you find one">
    </div>
    <div class="field"><label>Next step</label>
      <div class="next-step-row">
        <input id="edit-next-step" value="${escapeHtml(j.next_step)}" placeholder="e.g. Phone screen with recruiter" maxlength="200">
        <input id="edit-next-step-at" type="date" value="${escapeHtml(j.next_step_at)}" aria-label="Next step date">
      </div>
    </div>
    <div class="field"><label>Notes &amp; history</label>
      <div class="note-row"><input id="new-note" placeholder="Add a note: who you talked to, what's next" maxlength="2000">
        <button type="button" id="add-note">Add note</button></div>
      <ul id="timeline" class="timeline"></ul>
    </div>
    <div class="field"><label>Description</label><pre class="desc">${escapeHtml(j.description)}</pre></div>
    <div id="job-tool-result" class="field"></div>
    <div class="tool-row">
      <a href="${safeHref(j.url)}" target="_blank" rel="noopener"><button type="button">Open listing ↗</button></a>
      <button id="run-ai" title="Summary, what's missing, and suggested rewordings you can save as a tailored resume">AI match &amp; tailor resume</button>
      <button id="run-tailor">Keyword gap report</button>
      <button id="run-findhm">Find hiring manager</button>
      <button id="run-apply">Pre-fill application</button>
    </div>
    <div class="actions">
      <button class="danger" id="delete-job">Delete</button>
      <span class="spacer"></span>
      <button class="close-x">Close</button>
      <button class="primary" id="save-job-hm">Save</button>
    </div>
  `);

  const resultBox = document.getElementById("job-tool-result");
  document.querySelectorAll(".fact").forEach(b => b.addEventListener("click", () => {
    const quote = document.querySelector(".fact-quote"), on = b.getAttribute("aria-pressed") !== "true";
    document.querySelectorAll(".fact").forEach(o => o.setAttribute("aria-pressed", "false"));
    b.setAttribute("aria-pressed", String(on));
    quote.textContent = on ? `“${b.dataset.quote}”` : "";
    quote.classList.toggle("hidden", !on);
  }));
  loadTimeline(id);
  document.getElementById("add-note").addEventListener("click", async () => {
    const input = document.getElementById("new-note");
    if (!input.value.trim()) return;
    await fetch(`/api/jobs/${id}/notes`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: input.value.trim() }),
    });
    input.value = "";
    loadTimeline(id);
  });

  document.getElementById("save-job-hm").addEventListener("click", async () => {
    await fetch(`/api/jobs/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        hiring_manager: document.getElementById("edit-hm").value.trim(),
        next_step: document.getElementById("edit-next-step").value.trim(),
        next_step_at: document.getElementById("edit-next-step-at").value,
      }),
    });
    closeModal();
    loadJobs();
    loadFilterOptions();
    if (document.getElementById("pipeline-tab").classList.contains("active")) loadPipeline();
  });

  document.getElementById("delete-job").addEventListener("click", async () => {
    if (!confirm(`Permanently delete "${j.title}" @ ${j.company}? This can't be undone.`)) return;
    await fetch(`/api/jobs/${id}`, { method: "DELETE" });
    closeModal();
    loadJobs();
    loadSummary();
  });

  document.getElementById("run-ai").addEventListener("click", () => runAiMatch(id, resultBox));

  document.getElementById("run-tailor").addEventListener("click", async () => {
    resultBox.innerHTML = "<label>Tailor gap-report</label><div>running…</div>";
    const res = await fetch(`/api/jobs/${id}/tailor`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      resultBox.innerHTML = `<label>Tailor gap-report</label><div class="reasons">${escapeHtml(data.error)}</div>`;
      return;
    }
    resultBox.innerHTML = `<label>Tailor gap-report</label>
      <div class="reasons">JD emphasises ${data.jd_terms} distinct terms; your resume already shows
      ${Math.round(data.coverage * 100)}% of them.</div>`;
  });

  document.getElementById("run-findhm").addEventListener("click", async () => {
    resultBox.innerHTML = "<label>Hiring-manager search</label><div>building…</div>";
    const data = await (await fetch(`/api/jobs/${id}/find-hm`)).json();
    const hits = (data.report_line_hits || []).map(h => `<div>- ${escapeHtml(h)}</div>`).join("");
    resultBox.innerHTML = `
      <label>Hiring-manager search (role family: ${escapeHtml(data.role_family)})</label>
      <div class="reasons">
        <div><b>X-ray (ask Claude to run this):</b> ${escapeHtml(data.x_ray_query)}</div>
        <div><b>LinkedIn Jobs (paste yourself):</b> ${escapeHtml(data.linkedin_jobs_query)}</div>
        <div><b>LinkedIn Posts (paste yourself):</b> ${escapeHtml(data.linkedin_posts_query)}</div>
        ${hits ? `<div><b>Reporting-line mentions in JD:</b></div>${hits}` : ""}
      </div>`;
  });

  document.getElementById("run-apply").addEventListener("click", () => showReread(j, resultBox));
}

// ---------- reread before applying ----------
// Every pre-fill starts here: the posting is shown again and the user scrolls
// through it and confirms before anything is filled in. If they've applied
// to a similar posting, the lines only this one has are pointed out, so
// near-duplicate applications don't miss what this role asks for.
async function showReread(j, box) {
  box.innerHTML = "<label>Before you apply</label><div>Loading the posting…</div>";
  const res = await fetch(`/api/jobs/${j.id}/reread`);
  const r = await res.json();
  if (!res.ok) { box.innerHTML = `<label>Before you apply</label><div class="field-error">${escapeHtml(r.error)}</div>`; return; }
  const differences = new Set();
  const similar = r.similar.map(s => {
    s.only_here.forEach(line => differences.add(line));
    const when = s.applied_at ? ` on ${escapeHtml(s.applied_at.slice(0, 10))}` : "";
    const verb = ["applied", "interviewing", "offer", "rejected"].includes(s.status) || s.applied_at ? "applied to" : "have";
    return `<div class="reread-similar">You ${verb} <b>${escapeHtml(s.title)}</b> at ${escapeHtml(s.company || "?")}${when}:
      ${Math.round(s.similarity * 100)}% the same wording.
      ${s.only_here.length ? `<div>Only in <i>this</i> posting:</div><ul>${s.only_here.map(l => `<li>${escapeHtml(l)}</li>`).join("")}</ul>`
                           : "<div>No lines that the other one doesn't have.</div>"}</div>`;
  }).join("");
  let jd = escapeHtml(r.description);
  for (const line of differences) jd = jd.replace(escapeHtml(line), m => `<mark>${m}</mark>`);
  box.innerHTML = `<label>Before you apply: reread the posting</label>
    <p class="hint">Take a minute to read what this role asks for, so your application fits <i>this</i> job${r.similar.length ? ", not the similar one" : ""}.</p>
    ${similar}
    ${r.description ? `<pre class="desc reread-jd" tabindex="0">${jd}</pre>`
      : `<div class="reasons">No description is saved for this listing. <a href="${safeHref(j.url)}" target="_blank" rel="noopener">Open the posting</a> and read it there.</div>`}
    <small id="reread-hint">${r.description ? "Scroll to the end of the description to continue." : ""}</small>
    <label class="checkbox-label reread-confirm"><input type="checkbox" id="reread-ok" disabled>
      I've reread this posting and my application fits this role</label>
    <div class="mail-row"><button type="button" class="primary" id="reread-go" disabled>Start pre-fill</button>
      <small>Opens the employer's form in a separate browser window and fills in your details. It stops before submitting: you review and submit.</small></div>`;
  const ok = document.getElementById("reread-ok");
  const go = document.getElementById("reread-go");
  const pre = box.querySelector(".reread-jd");
  const unlock = () => { ok.disabled = false; document.getElementById("reread-hint").textContent = ""; };
  if (!pre) unlock();
  else {
    const atEnd = () => pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 4;
    if (atEnd()) unlock();
    pre.addEventListener("scroll", () => { if (atEnd()) unlock(); });
  }
  ok.addEventListener("change", () => { go.disabled = !ok.checked; });
  go.addEventListener("click", async () => {
    go.disabled = true;
    const data = await (await fetch(`/api/jobs/${j.id}/apply`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reread: true }),
    })).json();
    box.innerHTML = `<label>Apply</label><div class="reasons">${escapeHtml(data.message || data.error)}</div>`;
    loadTimeline(j.id);
  });
}

// ---------- import job-alert emails ----------
function showImportEmailForm() {
  openModal(`
    <button class="close-x">&times;</button>
    <h2>Import job-alert emails</h2>
    <p class="hint">Turns LinkedIn, Indeed, Glassdoor and ZipRecruiter alert emails into listings.
      Save the email as a file (Gmail: <b>⋮ &rarr; Download message</b>; Outlook: <b>Save as</b>) and choose it here,
      or paste the email's source (Gmail: <b>⋮ &rarr; Show original</b>).
      Copying the email's visible text doesn't work: the job links get lost.</p>
    <div class="field"><label>Email files (.eml, .html, .txt)</label>
      <input id="import-files" type="file" accept=".eml,.html,.htm,.txt,message/rfc822" multiple></div>
    <div class="field"><label>Or paste the email source</label>
      <textarea id="import-paste" rows="6" placeholder="Paste from Show original"></textarea></div>
    <div id="import-result" class="field"></div>
    <div class="actions">
      <button class="primary" id="import-go">Import</button>
      <button class="close-x">Close</button>
    </div>`);
  document.getElementById("import-go").addEventListener("click", async () => {
    const box = document.getElementById("import-result");
    const emails = await Promise.all([...document.getElementById("import-files").files].map(f => f.text()));
    const pasted = document.getElementById("import-paste").value.trim();
    if (pasted) emails.push(pasted);
    if (!emails.length) { box.innerHTML = `<div class="field-error">Choose a file or paste an email.</div>`; return; }
    box.innerHTML = "Importing…";
    const res = await fetch("/api/import-email", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ emails }),
    });
    const data = await res.json();
    if (!res.ok) { box.innerHTML = `<div class="field-error">${escapeHtml(data.error)}</div>`; return; }
    const t = data.reduce((a, r) => ({ found: a.found + r.found, added: a.added + r.added, dup: a.dup + r.duplicates }),
                          { found: 0, added: 0, dup: 0 });
    const missed = data.filter(r => r.found === 0).length;
    const byAi = data.filter(r => r.read_by_ai).length;
    const aiError = data.map(r => r.ai_error).find(Boolean);
    box.innerHTML = `<div class="reasons">${t.added} new listing(s) added, ${t.dup} you already had.
      ${byAi ? `<br>${byAi} email(s) were read by AI: check the jobs it added.` : ""}
      ${missed ? `<br>${missed} email(s) had no job listings job-agent recognises.` : ""}
      ${aiError ? `<br>AI couldn't read them: ${escapeHtml(aiError)}` : ""}</div>
      <ul>${data.flatMap(r => r.listings).map(j => `<li>${escapeHtml(j.title)} @ ${escapeHtml(j.company || "?")}</li>`).join("")}</ul>`;
    loadJobs(); loadSummary(); loadFilterOptions();
  });
}

// ---------- AI match & tailor resume ----------
// With a saved API key the provider is called and the answer shown here.
// Without one, the user can save a key or copy a prompt into their own
// Claude/ChatGPT chat. Results are suggestions only; nothing is written to
// the resume.
async function runAiMatch(id, box) {
  box.innerHTML = `<label>AI match &amp; tailor resume</label><div>Reading the job and your resume…</div>`;
  const res = await fetch(`/api/jobs/${id}/ai-match`, { method: "POST" });
  const data = await res.json();
  if (data.needs_key) return showAiSetup(id, box);
  if (!res.ok) {
    box.innerHTML = `<label>AI match &amp; tailor resume</label>
      <div class="reasons field-error">${escapeHtml(data.error)}</div>
      <div class="ai-footer"><button type="button" class="ai-change-key">Change API key</button>
      <button type="button" class="ai-copy-prompt">Copy prompt instead</button></div>`;
    wireAiFooter(id, box);
    return;
  }
  const list = items => items.length ? `<ul>${items.map(i => `<li>${escapeHtml(i)}</li>`).join("")}</ul>` : "<div>—</div>";
  // Each rewrite can be ticked, edited, and saved into a tailored copy of the resume.
  const rewrites = data.rewrites.map((r, i) => `
    <div class="ai-rewrite">
      <div class="ai-original"><small>Your resume</small>${escapeHtml(r.original)}</div>
      <div class="ai-suggested"><small>Suggested (you can edit it)</small>
        <textarea class="ai-edit" data-i="${i}" rows="2">${escapeHtml(r.suggested)}</textarea></div>
      <small>${escapeHtml(r.why)}</small>
      ${r.new_numbers.length ? `<div class="ai-warn">${escapeHtml(r.new_numbers.join(", "))} isn't on your resume, so this can't be saved as is. Remove it, or add it to your resume first if it's true.</div>` : ""}
      <label class="ai-use"><input type="checkbox" data-i="${i}"> Use this change</label>
    </div>`).join("") || "<div>No rewrites suggested.</div>";
  const tailorBar = data.rewrites.length ? `
    <div class="ai-tailor"><button type="button" class="primary ai-save-tailored" disabled>Save tailored resume</button>
      <small class="ai-tailor-status">Tick the changes you want. Your original resume isn't changed; a tailored copy is saved for this job and used when you apply.</small></div>` : "";
  box.innerHTML = `<label>AI match &amp; tailor resume <small>(${escapeHtml(data.provider)} · ${escapeHtml(data.model)})</small></label>
    <div class="ai-result">
      <p>${escapeHtml(data.summary)}</p>
      <div class="ai-cols"><div><b>Must-haves</b>${list(data.must_haves)}</div>
        <div><b>Nice-to-haves</b>${list(data.nice_to_haves)}</div></div>
      <b>Suggested rewrites</b>${rewrites}${tailorBar}
      ${data.dropped_rewrites ? `<small>${data.dropped_rewrites} suggestion(s) hidden because they didn't start from a real line on your resume.</small>` : ""}
      <b>Gaps to prepare for</b>${list(data.gaps)}
      <div class="ai-note">Your original resume never changes. Use wording only where it's true.</div>
    </div>
    <div class="ai-footer"><button type="button" class="ai-change-key">Change API key</button>
      <button type="button" class="ai-forget-key">Forget API key</button></div>`;
  wireAiFooter(id, box);
  wireTailor(id, box, data.rewrites);
}

function wireTailor(id, box, rewrites) {
  const save = box.querySelector(".ai-save-tailored");
  if (!save) return;
  const status = box.querySelector(".ai-tailor-status");
  const ticked = () => [...box.querySelectorAll(".ai-use input:checked")].map(c => +c.dataset.i);
  box.querySelectorAll(".ai-use input").forEach(c => c.addEventListener("change", () => {
    save.disabled = !ticked().length;
  }));
  save.addEventListener("click", async () => {
    const changes = ticked().map(i => ({
      original: rewrites[i].original,
      replacement: box.querySelector(`.ai-edit[data-i="${i}"]`).value,
    }));
    save.disabled = true;
    status.className = "ai-tailor-status"; status.textContent = "Saving…";
    const res = await fetch(`/api/jobs/${id}/tailored-resume`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ changes }),
    });
    const r = await res.json();
    save.disabled = false;
    if (!res.ok) { status.className = "ai-tailor-status field-error"; status.textContent = r.error; return; }
    status.innerHTML = `Saved with ${r.changes} change${r.changes === 1 ? "" : "s"}. ` +
      `<a href="${safeHref(r.download)}">Download ${escapeHtml(r.filename)}</a>. Apply will attach this copy.`;
    loadTimeline(id);
  });
}

function wireAiFooter(id, box) {
  box.querySelector(".ai-change-key")?.addEventListener("click", () => showAiSetup(id, box));
  box.querySelector(".ai-copy-prompt")?.addEventListener("click", () => copyAiPrompt(id, box));
  box.querySelector(".ai-forget-key")?.addEventListener("click", async () => {
    if (!confirm("Remove the saved API key from this computer?")) return;
    await fetch("/api/llm", { method: "DELETE" });
    box.innerHTML = `<label>AI match &amp; tailor resume</label><div>API key removed.</div>`;
  });
}

async function showAiSetup(id, box) {
  const s = await (await fetch("/api/llm")).json();
  const opts = Object.entries(s.providers).map(([k, p]) =>
    `<option value="${k}" ${k === (s.provider || "anthropic") ? "selected" : ""}>${escapeHtml(p.label)}</option>`).join("");
  box.innerHTML = `<label>AI match &amp; tailor resume</label>
    <div class="ai-setup">
      <div class="ai-option">
        <b>Have an API key?</b>
        <small>A Claude or ChatGPT subscription doesn't include one: API keys come from a separate,
          pay-per-use developer account. Your key stays on this computer; your resume and this job
          description are sent to the provider you pick.</small>
        <div class="ai-row"><select id="ai-provider">${opts}</select>
          <input id="ai-key" type="password" autocomplete="off" placeholder="Paste your API key"></div>
        <div class="ai-row"><input id="ai-model" type="text" aria-label="Model"></div>
        <small id="ai-key-link"></small>
        <div class="ai-row"><button type="button" class="primary" id="ai-save">Save key and run</button>
          <small id="ai-setup-error" class="field-error"></small></div>
      </div>
      <div class="ai-option">
        <b>No API key? Use your Claude or ChatGPT subscription</b>
        <small>Copy a ready-made prompt with this job and your resume, then paste it into a chat at
          <a href="https://claude.ai/new" target="_blank" rel="noopener">claude.ai</a> or
          <a href="https://chatgpt.com/" target="_blank" rel="noopener">chatgpt.com</a>.</small>
        <div class="ai-row"><button type="button" class="ai-copy-prompt">Copy prompt</button></div>
      </div>
    </div>`;
  const provider = document.getElementById("ai-provider");
  const model = document.getElementById("ai-model");
  const syncProvider = () => {
    const p = s.providers[provider.value];
    model.value = (s.configured && s.provider === provider.value) ? s.model : p.default_model;
    document.getElementById("ai-key-link").innerHTML =
      `Get a key: <a href="${safeHref(p.key_url)}" target="_blank" rel="noopener">${escapeHtml(p.key_url)}</a>. Model can be changed.`;
  };
  provider.addEventListener("change", syncProvider);
  syncProvider();
  document.getElementById("ai-save").addEventListener("click", async () => {
    const res = await fetch("/api/llm", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider: provider.value, api_key: document.getElementById("ai-key").value,
                             model: model.value.trim() }),
    });
    const data = await res.json();
    if (!res.ok) { document.getElementById("ai-setup-error").textContent = data.error; return; }
    runAiMatch(id, box);
  });
  wireAiFooter(id, box);
}

async function copyAiPrompt(id, box) {
  const res = await fetch(`/api/jobs/${id}/ai-prompt`);
  const data = await res.json();
  if (!res.ok) { box.insertAdjacentHTML("beforeend", `<div class="field-error">${escapeHtml(data.error)}</div>`); return; }
  let copied = false;
  try { await navigator.clipboard.writeText(data.prompt); copied = true; } catch (e) { /* show it to copy by hand */ }
  box.innerHTML = `<label>AI match &amp; tailor resume</label>
    <div class="ai-setup"><div class="ai-option">
      <b>${copied ? "Prompt copied." : "Copy this prompt."}</b>
      <small>Paste it into a new chat at <a href="https://claude.ai/new" target="_blank" rel="noopener">claude.ai</a>
        or <a href="https://chatgpt.com/" target="_blank" rel="noopener">chatgpt.com</a>.
        ${data.includes_resume ? "" : "Your resume isn't set up in Settings, so paste your resume text where the prompt says."}</small>
      <textarea class="ai-prompt" rows="8" readonly>${escapeHtml(data.prompt)}</textarea>
    </div></div>`;
}

function showAddJobForm() {
  openModal(`
    <button class="close-x">&times;</button>
    <h2>Add a listing manually</h2>
    <div class="field"><label>Title *</label><input id="new-job-title"></div>
    <div class="field"><label>Company</label><input id="new-job-company"></div>
    <div class="field"><label>Location (as written on the posting)</label><input id="new-job-location"></div>
    <div class="field"><label>URL *</label><input id="new-job-url" placeholder="https://..."></div>
    <div class="field"><label>Description (paste the JD for scoring/tailoring)</label>
      <textarea id="new-job-description" style="min-height:8em"></textarea>
    </div>
    <div class="actions">
      <button class="close-x">Cancel</button>
      <button class="primary" id="save-new-job">Add listing</button>
    </div>
  `);
  document.getElementById("save-new-job").addEventListener("click", async () => {
    const title = document.getElementById("new-job-title").value.trim();
    const url = document.getElementById("new-job-url").value.trim();
    if (!title || !url) { alert("Title and URL are required."); return; }
    const res = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        url,
        company: document.getElementById("new-job-company").value.trim(),
        location: document.getElementById("new-job-location").value.trim(),
        description: document.getElementById("new-job-description").value.trim(),
      }),
    });
    const data = await res.json();
    if (!res.ok) { alert(data.error || "Could not add listing."); return; }
    closeModal();
    loadJobs();
    loadSummary();
    loadFilterOptions();
  });
}

document.getElementById("job-refresh").addEventListener("click", loadJobs);
document.getElementById("job-search").addEventListener("keydown", e => { if (e.key === "Enter") loadJobs(); });
document.getElementById("job-status-filter").addEventListener("change", loadJobs);
document.getElementById("job-company-filter").addEventListener("change", loadJobs);
document.getElementById("job-state-filter").addEventListener("change", loadJobs);
document.getElementById("job-source-filter").addEventListener("change", loadJobs);
document.getElementById("job-has-hm").addEventListener("change", loadJobs);
document.getElementById("job-min-score").addEventListener("keydown", e => { if (e.key === "Enter") loadJobs(); });
document.getElementById("job-add-btn").addEventListener("click", showAddJobForm);
document.getElementById("job-import-btn").addEventListener("click", showImportEmailForm);

// ---------- contacts ----------
async function loadContacts() {
  const company = document.getElementById("contact-search").value.trim();
  const channel = document.getElementById("contact-channel-filter").value;
  const params = new URLSearchParams();
  if (company) params.set("company", company);
  if (channel) params.set("channel", channel);
  const r = await fetch("/api/contacts?" + params.toString());
  const rows = await r.json();
  const tbody = document.getElementById("contacts-tbody");
  tbody.innerHTML = rows.map(c => `
    <tr data-id="${c.id}">
      <td>${escapeHtml(c.contacted_at)}</td>
      <td>${escapeHtml(c.name)}</td>
      <td>${escapeHtml(c.title) || "—"}</td>
      <td>${escapeHtml(c.company)}</td>
      <td>${escapeHtml(c.channel) || "—"}</td>
      <td class="truncate" title="${escapeHtml(c.outcome)}">${escapeHtml(c.outcome) || "—"}</td>
      <td class="truncate" title="${escapeHtml(c.follow_up)}">${escapeHtml(c.follow_up) || "—"}</td>
      <td>${c.listing_id ? `#${c.listing_id}` : ""}</td>
    </tr>
  `).join("") || `<tr><td colspan="8" class="empty">No contacts logged yet.</td></tr>`;
  labelCells(tbody);

  tbody.querySelectorAll("tr[data-id]").forEach(tr => {
    tr.addEventListener("click", () => showContactDetail(tr.dataset.id));
  });
}

async function showContactDetail(id) {
  const r = await fetch(`/api/contacts/${id}`);
  const c = await r.json();
  openModal(`
    <button class="close-x">&times;</button>
    <h2>${escapeHtml(c.name)} — ${escapeHtml(c.company)}</h2>
    <div class="field"><label>Title / channel / date</label>
      <div>${escapeHtml(c.title) || "—"} · ${escapeHtml(c.channel) || "—"} · ${escapeHtml(c.contacted_at)}</div>
    </div>
    <div class="field"><label>Linked listing</label><div>${c.listing_id ? `#${c.listing_id}` : "none"}</div></div>
    <div class="field"><label>Outcome</label><textarea id="edit-outcome">${escapeHtml(c.outcome)}</textarea></div>
    <div class="field"><label>Follow-up</label><textarea id="edit-followup">${escapeHtml(c.follow_up)}</textarea></div>
    <div class="actions">
      <button class="close-x">Cancel</button>
      <button class="danger" id="delete-contact">Delete</button>
      <button class="primary" id="save-contact">Save changes</button>
    </div>
  `);
  document.getElementById("save-contact").addEventListener("click", async () => {
    await fetch(`/api/contacts/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        outcome: document.getElementById("edit-outcome").value,
        follow_up: document.getElementById("edit-followup").value,
      }),
    });
    closeModal();
    loadContacts();
  });
  document.getElementById("delete-contact").addEventListener("click", async () => {
    if (!confirm(`Permanently delete contact "${c.name}" @ ${c.company}? This can't be undone.`)) return;
    await fetch(`/api/contacts/${id}`, { method: "DELETE" });
    closeModal();
    loadContacts();
    loadSummary();
    loadFilterOptions();
  });
}

function showAddContactForm() {
  openModal(`
    <button class="close-x">&times;</button>
    <h2>Add contact</h2>
    <div class="field"><label>Company *</label><input id="new-company"></div>
    <div class="field"><label>Name *</label><input id="new-name"></div>
    <div class="field"><label>Title</label><input id="new-title"></div>
    <div class="field"><label>Channel</label><input id="new-channel" placeholder="LinkedIn, Slack, email..."></div>
    <div class="field"><label>Date</label><input id="new-date" type="date"></div>
    <div class="field"><label>Linked listing id</label><input id="new-listing" type="number"></div>
    <div class="field"><label>Outcome</label><textarea id="new-outcome"></textarea></div>
    <div class="field"><label>Follow-up</label><textarea id="new-followup"></textarea></div>
    <div class="actions">
      <button class="close-x">Cancel</button>
      <button class="primary" id="save-new-contact">Add contact</button>
    </div>
  `);
  document.getElementById("save-new-contact").addEventListener("click", async () => {
    const company = document.getElementById("new-company").value.trim();
    const name = document.getElementById("new-name").value.trim();
    if (!company || !name) { alert("Company and name are required."); return; }
    await fetch("/api/contacts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        company, name,
        title: document.getElementById("new-title").value.trim(),
        channel: document.getElementById("new-channel").value.trim(),
        contacted_at: document.getElementById("new-date").value,
        listing_id: document.getElementById("new-listing").value || null,
        outcome: document.getElementById("new-outcome").value.trim(),
        follow_up: document.getElementById("new-followup").value.trim(),
      }),
    });
    closeModal();
    loadContacts();
    loadSummary();
    loadFilterOptions();
  });
}

document.getElementById("contact-refresh").addEventListener("click", loadContacts);
document.getElementById("contact-search").addEventListener("keydown", e => { if (e.key === "Enter") loadContacts(); });
document.getElementById("contact-channel-filter").addEventListener("change", loadContacts);
document.getElementById("contact-add-btn").addEventListener("click", showAddContactForm);

// ---------- actions bar ----------
// One line describing a /api/mail/check result.
function mailSummary(r) {
  if (r.emails === 0) return "No job-alert emails from the last 14 days.";
  return `${r.added} new listing(s) added from ${r.imported} alert email(s)` +
    (r.duplicates ? `, ${r.duplicates} you already had` : "") + "." +
    (r.trashed ? ` ${r.trashed} email(s) moved to Trash.` : "") +
    (r.unrecognised.length ? ` ${r.unrecognised.length} email(s) left in your inbox.` : "") +
    (r.read_by_ai ? ` ${r.read_by_ai} email(s) were read by AI.` : "") +
    (r.ai_error ? ` AI couldn't read the rest: ${r.ai_error}` : "") +
    (r.updates ? ` ${r.updates} reply(ies) from employers may change an application's status: see Needs your attention.` : "");
}

// Top-bar Check email: sweeps the connected mailbox, or takes the user to
// Settings to connect one.
async function checkEmail(btn) {
  const mail = await (await fetch("/api/mail")).json();
  if (!mail.connected) {
    showTab("settings");
    document.getElementById("mail-settings")?.scrollIntoView({ behavior: "smooth", block: "start" });
    showActionOutput("Connect your email below, then click Check email again.", "");
    return;
  }
  btn.disabled = true;
  showActionOutput("Checking your email…", "");
  try {
    const res = await fetch("/api/mail/check", { method: "POST" });
    const r = await res.json();
    showActionOutput(res.ok ? mailSummary(r) : r.error, res.ok ? "success" : "error");
  } finally {
    btn.disabled = false;
  }
  loadSummary(); loadJobs(); loadFilterOptions();
}
function showActionOutput(text, kind) {
  const el = document.getElementById("action-output");
  el.textContent = text;
  el.className = "action-output" + (kind ? " " + kind : "");
}

// The pipeline endpoints return a structured "result" (counts, failed
// boards) or an "error" code; these turn them into sentences for people.
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const ACTION_ERRORS = {
  not_configured: "Finish setting up first: open Settings, fill in what you're looking for, and click Save.",
  timeout: "That took too long and was stopped. Check your internet connection and try again.",
};
function describeIngest(r) {
  let text = r.new === 0 ? "No new jobs since last time."
    : `Found ${plural(r.new, "new job")}` +
      (r.matches === r.new ? "." : `, ${r.matches} of them a good match for your search.`);
  if (r.failed?.length) {
    const names = r.failed.map(label => label.split(":").pop()).join(", ");
    text += ` Couldn't read ${plural(r.failed.length, "job board")} (${names}): it may have moved. ` +
      `Use "Find a company's job board" in Settings to look it up again.`;
  }
  return text;
}
function describeMail(m) {
  if (!m) return "";
  if (m.error) return ` Job-alert emails weren't checked: ${m.error}`;
  return m.emails === 0 ? "" : ` ${plural(m.added, "more job")} from your job-alert emails.`;
}
const ACTIONS = {
  ingest: { endpoint: "/api/actions/ingest", busy: "Looking for new jobs…", failed: "finding new jobs",
            describe: describeIngest },
  rescore: { endpoint: "/api/actions/rescore", busy: "Re-ranking your jobs…", failed: "re-ranking your jobs",
             describe: r => `Re-ranked ${plural(r.rescored, "job")} using your current settings.` },
  digest: { endpoint: "/api/actions/digest", busy: "Running the daily check…", failed: "running the daily check",
            describe: r => describeIngest(r) + describeMail(r.mail) +
              ` Today's summary is saved as ${r.report} in the reports folder.` },
};

async function runAction(name) {
  const action = ACTIONS[name];
  showActionOutput(action.busy, "");
  let data;
  try {
    data = await (await fetch(action.endpoint, { method: "POST" })).json();
  } catch {
    data = { ok: false, error: "unreachable" };
  }
  if (data.ok && data.result) {
    showActionOutput(action.describe(data.result), data.result.failed?.length ? "error" : "success");
  } else {
    showActionOutput(ACTION_ERRORS[data.error] ||
      `Something went wrong while ${action.failed}. Try again in a minute; if it keeps happening, open the Help tab.`, "error");
  }
  loadSummary();
  loadJobs();
  loadFilterOptions();
  return data;
}

// schtasks dates look like "12/11/2026 8:00:00 AM"; show "Fri 8:00 AM".
function friendlyTime(s) {
  const d = new Date(s);
  return isNaN(d) ? s : d.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
}
async function loadScheduleStatus() {
  const el = document.getElementById("schedule-status");
  let r;
  try { r = (await (await fetch("/api/actions/schedule")).json()).result; } catch { r = null; }
  const on = document.getElementById("action-schedule-on"), off = document.getElementById("action-schedule-off");
  on.classList.toggle("hidden", !r || r.enabled);
  off.classList.toggle("hidden", !r || !r.enabled);
  if (!r) { el.textContent = "Daily check: unavailable on this computer"; return; }
  el.textContent = r.enabled
    ? "Daily check: on" + (r.next_run ? `, next ${friendlyTime(r.next_run)}` : "")
    : "Daily check: off";
  if (r.exists && r.last_run && !r.last_ok) el.textContent += " (last run didn't finish; see Help)";
}

async function setSchedule(state) {
  showActionOutput(state === "on" ? "Turning the daily check on…" : "Turning the daily check off…", "");
  let r;
  try {
    r = (await (await fetch("/api/actions/schedule", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ state }),
    })).json()).result;
  } catch { r = null; }
  if (r?.ok) {
    showActionOutput(state === "on"
      ? "Daily check is on: job-agent will look for new jobs every day at 8:00 AM while your computer is on."
      : "Daily check is off. You can still click Run daily check now any time.", "success");
  } else {
    showActionOutput("Couldn't change the daily check. It needs Windows; on other computers, run it yourself with Run daily check now.", "error");
  }
  loadScheduleStatus();
}

document.getElementById("action-ingest").addEventListener("click", () => runAction("ingest"));
document.getElementById("action-check-email").addEventListener("click", e => checkEmail(e.currentTarget));
document.getElementById("action-rescore").addEventListener("click", () => runAction("rescore"));
document.getElementById("action-digest").addEventListener("click", () => runAction("digest"));
document.getElementById("action-schedule-on").addEventListener("click", () => setSchedule("on"));
document.getElementById("action-schedule-off").addEventListener("click", () => setSchedule("off"));

// ---------- notes & history ----------
async function loadTimeline(id) {
  const list = document.getElementById("timeline");
  if (!list) return;
  const events = await (await fetch(`/api/jobs/${id}/timeline`)).json();
  list.innerHTML = events.map(e => `
    <li class="${e.kind}">
      <small>${escapeHtml(new Date(e.at).toLocaleString())}</small>
      ${e.kind === "status" ? `Moved to <span class="badge ${escapeHtml(e.text)}">${escapeHtml(e.text)}</span>`
                            : escapeHtml(e.text)}
      ${e.kind === "note" ? `<button type="button" class="note-delete" data-note="${e.id}" aria-label="Delete note">&times;</button>` : ""}
    </li>`).join("") || `<li class="empty">No notes yet. Status changes are recorded here automatically.</li>`;
  list.querySelectorAll(".note-delete").forEach(b => b.addEventListener("click", async () => {
    if (!confirm("Delete this note?")) return;
    await fetch(`/api/jobs/${id}/notes/${b.dataset.note}`, { method: "DELETE" });
    loadTimeline(id);
  }));
}

async function loadFunnel() {
  const data = await (await fetch("/api/pipeline/funnel")).json();
  const pct = (n, d) => d ? `${Math.round(100 * n / d)}%` : "—";
  const table = (title, groups) => `
    <table class="funnel-table"><thead><tr><th>${title}</th><th>Applied</th><th>Interview</th><th>Offer</th></tr></thead>
    <tbody>${groups.map(g => `<tr><td>${escapeHtml(g.name)}</td><td>${g.applied}</td>
      <td>${g.interviewed} <small>(${pct(g.interviewed, g.applied)})</small></td>
      <td>${g.offers} <small>(${pct(g.offers, g.applied)})</small></td></tr>`).join("")}</tbody></table>`;
  document.getElementById("funnel-tables").innerHTML = data.total.length
    ? table("Overall", data.total) + table("By source", data.by_source) + table("By match score", data.by_score)
    : `<p class="pipeline-hint">Nothing yet: this fills in once you mark listings as applied.</p>`;
}

const DUE_LABEL = { overdue: "Overdue", today: "Today", soon: "Coming up" };

// ---------- pipeline board ----------
async function setStatus(id, status) {
  // Only a canonical positive integer id ever reaches the URL.
  const idStr = String(id);
  if (!/^\d+$/.test(idStr)) return;
  const jobId = Number.parseInt(idStr, 10);
  if (!Number.isSafeInteger(jobId) || jobId <= 0) return;
  await fetch(`/api/jobs/${jobId}/status`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  loadSummary();
}

// The card being dragged, remembered from dragstart. Drop reads this rather
// than the drag data, which anything dragged in from another window can set.
let draggedJobId = null;

async function loadPipeline() {
  loadFunnel();
  const data = await (await fetch("/api/pipeline")).json();
  document.getElementById("follow-up-days").textContent = data.follow_up_days;
  const board = document.getElementById("pipeline-board");
  board.innerHTML = data.columns.map(col => {
    const cards = data.jobs.filter(j => j.status === col);
    return `<div class="pipeline-col" data-status="${col}">
      <h3><span class="badge ${col}">${col}</span> <span class="count">${cards.length}</span></h3>
      ${cards.map(j => `
        <div class="pipeline-card${j.follow_up ? " follow-up" : ""}${j.next_step_due ? " due-" + j.next_step_due : ""}" draggable="true" data-id="${j.id}">
          <div class="card-title">${escapeHtml(j.title)}</div>
          <div class="card-meta">${escapeHtml(j.company) || "—"}${j.salary_label ? " · " + escapeHtml(j.salary_label) : ""}</div>
          ${j.days_since_applied != null ? `<div class="card-meta">applied ${j.days_since_applied}d ago</div>` : ""}
          ${j.next_step || j.next_step_at ? `<div class="card-next ${j.next_step_due || ""}">
            ${j.next_step_due ? `<b>${DUE_LABEL[j.next_step_due]}:</b> ` : "Next: "}${escapeHtml(j.next_step) || "next step"}${j.next_step_at ? ` · ${escapeHtml(new Date(j.next_step_at + "T00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" }))}` : ""}
          </div>` : ""}
          ${j.follow_up ? `<div class="card-flag">Follow up</div>` : ""}
        </div>`).join("") || `<div class="pipeline-empty">Nothing here yet</div>`}
    </div>`;
  }).join("");

  board.querySelectorAll(".pipeline-card").forEach(card => {
    card.addEventListener("dragstart", e => {
      draggedJobId = card.dataset.id;
      e.dataTransfer.setData("text/plain", "");  // some browsers won't start a drag without data
    });
    card.addEventListener("dragend", () => { draggedJobId = null; });
    card.addEventListener("click", () => showJobDetail(card.dataset.id));
  });
  board.querySelectorAll(".pipeline-col").forEach(col => {
    col.addEventListener("dragover", e => { e.preventDefault(); col.classList.add("drop-target"); });
    col.addEventListener("dragleave", () => col.classList.remove("drop-target"));
    col.addEventListener("drop", async e => {
      e.preventDefault();
      col.classList.remove("drop-target");
      if (draggedJobId === null) return;  // something dropped from outside the board
      const id = draggedJobId;
      draggedJobId = null;
      await setStatus(id, col.dataset.status);
      loadPipeline();
    });
  });
}

// ---------- settings ----------
// The server sends the field list (type, label, help, current value), so this
// renders generically; the server re-validates everything on save.
let settingsFields = [];

function fieldInput(f, i) {
  const id = `setting-${i}`;
  const v = f.value;
  if (f.path === "sources.off") return `<input type="hidden" id="${id}">`;  // read from the switches
  if (f.type === "bool") {
    const sw = f.path.startsWith("sources.") ? ` role="switch" class="switch"` : "";
    return `<label class="checkbox-label"><input type="checkbox" id="${id}"${sw} ${v ? "checked" : ""}> ${escapeHtml(f.label)}</label>`;
  }
  if (f.type === "list" && f.path.startsWith("sources.")) return sourceInput(f, id);
  let input;
  if (f.type === "list") {
    input = `<textarea id="${id}" rows="4">${escapeHtml((v || []).join("\n"))}</textarea>`;
  } else if (f.type === "weights") {
    const lines = Object.entries(v || {}).map(([k, w]) => `${k}: ${w}`);
    input = `<textarea id="${id}" rows="5">${escapeHtml(lines.join("\n"))}</textarea>` +
      `<div class="weight-suggestions" data-input="${id}"></div>`;
  } else if (Array.isArray(f.type)) {
    input = `<select id="${id}">` + f.type.map(o =>
      `<option ${o === v ? "selected" : ""}>${escapeHtml(o)}</option>`).join("") + `</select>`;
  } else {
    const type = f.type === "int" ? "number" : "text";
    input = `<input id="${id}" type="${type}" value="${escapeHtml(v ?? "")}">`;
  }
  return `<label for="${id}">${escapeHtml(f.label)}</label>${input}`;
}

const listLines = s => s.split("\n").map(x => x.trim()).filter(Boolean);

// Each company job site (Greenhouse, Lever, ...) gets an on/off switch over its
// company list. A site with no companies searches nothing, so the line under the
// switch says so instead of looking "on".
function sourceInput(f, id) {
  const ats = f.path.slice(8);
  const off = (settingsFields.find(x => x.path === "sources.off") || {}).value || [];
  const site = f.label.replace(/ boards$/, "");
  return `<label class="checkbox-label"><input type="checkbox" role="switch" class="switch source-on"
      data-ats="${escapeHtml(ats)}" data-input="${id}" ${off.includes(ats) ? "" : "checked"}> ${escapeHtml(site)}</label>
    <small class="source-state" data-for="${id}"></small>
    <div class="source-boards" data-for="${id}">
      <label for="${id}">Companies on ${escapeHtml(site)}, one per line</label>
      <textarea id="${id}" rows="4">${escapeHtml((f.value || []).join("\n"))}</textarea>
    </div>`;
}

function updateSourceStates() {
  let sites = 0, companies = 0;
  document.querySelectorAll(".source-on").forEach(sw => {
    const n = listLines(document.getElementById(sw.dataset.input).value).length;
    const state = document.querySelector(`.source-state[data-for="${sw.dataset.input}"]`);
    document.querySelector(`.source-boards[data-for="${sw.dataset.input}"]`).classList.toggle("hidden", !sw.checked);
    state.classList.toggle("warn", sw.checked && !n);
    state.textContent = !sw.checked ? "Off: not searched." + (n ? ` Your ${n} saved compan${n === 1 ? "y stays" : "ies stay"} here.` : "")
      : !n ? "On, but no companies yet, so nothing is searched. Use Search all companies at the top of Sources, or add some below."
      : `On: searching ${n} compan${n === 1 ? "y" : "ies"}.`;
    if (sw.checked && n) { sites++; companies += n; }
  });
  const feed = settingsFields.findIndex(f => f.path === "sources.remoteok");
  const feedOn = feed >= 0 && document.getElementById(`setting-${feed}`).checked;
  const sum = document.getElementById("sources-summary");
  if (!sum) return;
  sum.classList.toggle("warn", !sites && !feedOn);
  sum.textContent = !sites && !feedOn
    ? "Nothing is being searched yet. Start with Search all companies below, or add companies yourself."
    : `Searching ${companies} compan${companies === 1 ? "y" : "ies"} on ${sites} job site${sites === 1 ? "" : "s"}` +
      (feedOn ? ", plus the RemoteOK feed." : ".");
}

// Adds a company to a job site's list and switches that site on. Unsaved until Save.
function addBoard(ats, slug) {
  const sw = document.querySelector(`.source-on[data-ats="${CSS.escape(ats)}"]`);
  if (!sw) return;
  const area = document.getElementById(sw.dataset.input);
  const lines = listLines(area.value);
  if (!lines.includes(slug)) area.value = [...lines, slug].join("\n");
  sw.checked = true;
  updateSourceStates();
}

function readField(f, i) {
  const el = document.getElementById(`setting-${i}`);
  if (f.path === "sources.off") {
    const switches = [...document.querySelectorAll(".source-on")];
    const shown = switches.map(sw => sw.dataset.ats);
    return [...(f.value || []).filter(a => !shown.includes(a)),
            ...switches.filter(sw => !sw.checked).map(sw => sw.dataset.ats)];
  }
  if (f.type === "bool") return el.checked;
  if (f.type === "int") return el.value === "" ? 0 : Math.trunc(Number(el.value));
  if (f.type === "list") return el.value.split("\n").map(s => s.trim()).filter(Boolean);
  if (f.type === "weights") {
    const out = {};
    for (const line of el.value.split("\n")) {
      if (!line.trim()) continue;
      const at = line.lastIndexOf(":");
      const key = (at < 0 ? line : line.slice(0, at)).trim();
      const weight = at < 0 ? 1 : Number(line.slice(at + 1).trim());
      if (!key) continue;
      if (!Number.isInteger(weight)) throw new Error(`"${line.trim()}": the number after the colon must be a whole number, for example python: 10`);
      out[key] = weight;
    }
    return out;
  }
  return el.value;
}

async function loadSettings() {
  const s = await (await fetch("/api/settings")).json();
  settingsFields = s.fields;
  document.getElementById("setup-banner").classList.toggle("hidden", s.configured);
  const sections = [...new Set(settingsFields.map(f => f.section))];
  document.getElementById("settings-form").innerHTML = sections.map(sec =>
    `<fieldset><legend>${escapeHtml(sec)}</legend>` +
    settingsFields.map((f, i) => f.section !== sec ? "" :
      `<div class="setting" data-key="${escapeHtml(f.file + "." + f.path)}">${fieldInput(f, i)}` +
      (f.help ? `<small>${escapeHtml(f.help)}</small>` : "") +
      `<small class="field-error"></small></div>`).join("") +
    `</fieldset>`).join("") +
    `<div class="settings-actions"><button type="submit" class="primary">Save settings</button>` +
    `<span id="settings-output" class="action-output"></span></div>`;
  const sourcesLegend = [...document.querySelectorAll("#settings-form legend")].find(l => l.textContent === "Sources");
  sourcesLegend?.insertAdjacentHTML("afterend", `<p id="sources-summary" class="sources-summary"></p>`);
  document.querySelectorAll(".source-on, .source-boards textarea, input.switch")
    .forEach(el => el.addEventListener("input", updateSourceStates));
  updateSourceStates();
  loadSuggestions();
  loadDirectorySetting();
  loadBoardFinder();
  loadTitleSuggester();
  loadResumeUpload();
  loadMailSettings();
  return s;
}

// Keyword-weight suggestions learned from what you kept vs ignored. "Apply"
// only edits the textarea; nothing changes until you press Save.
async function loadSuggestions() {
  const box = document.querySelector(".weight-suggestions");
  if (!box) return;
  const { suggestions, triaged } = await (await fetch("/api/settings/suggestions")).json();
  if (!suggestions.length) {
    box.innerHTML = `<small>Suggestions appear here once you've shortlisted or ignored more listings` +
      ` (${triaged} triaged so far).</small>`;
    return;
  }
  box.innerHTML = `<div class="suggest-head">Suggested from your triage:</div>` + suggestions.map((s, i) => `
    <div class="suggestion">
      <span><b>${escapeHtml(s.term)}</b>: ${s.suggested > 0 ? "+" : ""}${s.suggested}
        <small>(in ${s.kept} kept, ${s.ignored} ignored${s.current != null ? `; now ${s.current}` : ""})</small></span>
      <button type="button" data-i="${i}">Apply</button>
    </div>`).join("");
  box.querySelectorAll("button").forEach(btn => btn.addEventListener("click", () => {
    const s = suggestions[btn.dataset.i];
    const area = document.getElementById(box.dataset.input);
    const keep = area.value.split("\n").filter(line => {
      const at = line.lastIndexOf(":");
      return line.trim() && (at < 0 ? line : line.slice(0, at)).trim().toLowerCase() !== s.term;
    });
    area.value = [...keep, `${s.term}: ${s.suggested}`].join("\n");
    btn.disabled = true;
    btn.textContent = "Added — save to keep";
  }));
}

// Resume upload: saves the .docx inside job-agent's resume/ folder and fills
// in the path field, so Tailor, Apply and AI match all work from it.
function loadResumeUpload() {
  const i = settingsFields.findIndex(f => f.file === "profile" && f.path === "resume_path");
  if (i < 0) return;
  const pathInput = document.getElementById(`setting-${i}`);
  pathInput.insertAdjacentHTML("beforebegin", `
    <div class="resume-upload">
      <input id="resume-file" type="file" accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document">
      <span id="resume-upload-status" class="action-output"></span>
    </div>`);
  document.getElementById("resume-file").addEventListener("change", async e => {
    const file = e.target.files[0];
    const status = document.getElementById("resume-upload-status");
    if (!file) return;
    status.textContent = "Uploading…";
    const body = new FormData();
    body.append("file", file);
    const res = await fetch("/api/resume", { method: "POST", body });
    const data = await res.json();
    if (!res.ok) { status.textContent = data.error; e.target.value = ""; return; }
    pathInput.value = data.resume_path;
    status.textContent = `Saved ${data.filename} (${data.words} words). Tailor, Apply and AI match will use it.`;
  });
}

// Job-alert emails: connect a mailbox with an app password, then job-agent
// reads alert emails itself (Check email now, and the daily schedule).
async function loadMailSettings() {
  const actions = document.querySelector("#settings-form .settings-actions");
  if (!actions) return;
  document.getElementById("mail-settings")?.remove();
  actions.insertAdjacentHTML("beforebegin", `<fieldset id="mail-settings"><legend>Job-alert emails</legend></fieldset>`);
  const box = document.getElementById("mail-settings");
  const [mail, ai] = await Promise.all([fetch("/api/mail").then(r => r.json()), fetch("/api/llm").then(r => r.json())]);
  // Opt-in: AI reads alert emails job-agent doesn't recognise (only with an AI key).
  const aiRow = () => {
    if (!ai.configured) return;
    box.insertAdjacentHTML("beforeend", `
      <div class="setting"><label class="checkbox-label"><input type="checkbox" id="mail-ai" ${ai.read_emails ? "checked" : ""}>
        Use AI (${escapeHtml(ai.label)}) to read job emails job-agent doesn't recognise</label>
        <small>For alerts from other job sites or company newsletters. Only those emails are sent to ${escapeHtml(ai.label)};
          ones from LinkedIn, Indeed, Glassdoor and ZipRecruiter are read on this computer as usual.</small></div>`);
    document.getElementById("mail-ai").addEventListener("change", async e => {
      const res = await fetch("/api/llm/read-emails", {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: e.target.checked }),
      });
      if (!res.ok) { e.target.checked = !e.target.checked; alert((await res.json()).error); }
    });
  };
  const intro = `<p class="hint">Get job alerts by email from LinkedIn, Indeed, Glassdoor or ZipRecruiter?
    Connect your email and job-agent adds those jobs for you: when you click <b>Check email now</b>,
    and every morning if the daily schedule is on.</p>`;
  if (mail.connected) {
    box.insertAdjacentHTML("beforeend", intro + `
      <div class="setting">
        <div>Connected: <b>${escapeHtml(mail.address)}</b></div>
        <small>${mail.trash ? "Alert emails that jobs were added from move to Trash, so they aren't added twice."
                            : "Alert emails stay in your inbox; jobs you already have are skipped."}</small>
        <div class="mail-row">
          <button type="button" class="primary" id="mail-check">Check email now</button>
          <button type="button" id="mail-disconnect">Disconnect</button>
        </div>
        <div id="mail-result" class="action-output"></div>
      </div>
      <div class="setting"><label class="checkbox-label"><input type="checkbox" id="mail-replies" ${mail.replies ? "checked" : ""}>
        Look for replies from employers I applied to</label>
        <small>Checks the sender and subject of your recent emails for companies on your Pipeline, and reads only
          the ones that match. An interview invitation or a rejection becomes a suggested status change you confirm.
          Nothing is sent anywhere, and those emails are never moved or deleted.</small></div>`);
    document.getElementById("mail-replies").addEventListener("change", async e => {
      const res = await fetch("/api/mail/replies", {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: e.target.checked }),
      });
      if (!res.ok) { e.target.checked = !e.target.checked; alert((await res.json()).error); }
    });
    aiRow();
    document.getElementById("mail-check").addEventListener("click", async e => {
      const out = document.getElementById("mail-result");
      e.target.disabled = true;
      out.textContent = "Checking your email…";
      const res = await fetch("/api/mail/check", { method: "POST" });
      const r = await res.json();
      e.target.disabled = false;
      if (!res.ok) { out.textContent = r.error; return; }
      out.innerHTML = escapeHtml(mailSummary(r)) +
        (r.unrecognised.length ? `<br>Left in your inbox (no jobs recognised): ${r.unrecognised.map(escapeHtml).join("; ")}` : "");
      loadJobs(); loadSummary(); loadFilterOptions();
    });
    document.getElementById("mail-disconnect").addEventListener("click", async () => {
      await fetch("/api/mail", { method: "DELETE" });
      loadMailSettings();
    });
    return;
  }
  box.insertAdjacentHTML("beforeend", intro + `
    <div class="setting"><label for="mail-address">Email address</label>
      <input id="mail-address" type="email" autocomplete="email" placeholder="you@gmail.com">
      <small id="mail-help">Works with Gmail, Yahoo, iCloud and AOL.</small></div>
    <div class="setting hidden" id="mail-server-row"><label for="mail-server">Email server (IMAP)</label>
      <input id="mail-server" type="text" placeholder="imap.example.com"></div>
    <div class="setting"><label for="mail-password">App password</label>
      <input id="mail-password" type="password" autocomplete="new-password">
      <small>Not your normal password: a separate code you create in your email account's security
        settings (it needs 2-step verification turned on). You can delete it there any time.
        job-agent keeps it in your computer's password store.</small></div>
    <label class="checkbox-label"><input type="checkbox" id="mail-trash" checked>
      Move alert emails to Trash after their jobs are added</label>
    <div class="mail-row"><button type="button" class="primary" id="mail-connect">Connect</button>
      <span id="mail-status" class="action-output"></span></div>`);
  aiRow();
  box.querySelectorAll("input").forEach(i => i.addEventListener("keydown", e => {
    if (e.key === "Enter") e.preventDefault();  // don't submit the settings form
  }));
  const address = document.getElementById("mail-address");
  address.addEventListener("change", async () => {
    const p = await (await fetch(`/api/mail/provider?address=${encodeURIComponent(address.value.trim())}`)).json();
    const help = document.getElementById("mail-help");
    document.getElementById("mail-server-row").classList.toggle("hidden", !!p.server || p.microsoft || !address.value.includes("@"));
    if (p.microsoft) help.textContent = "Outlook.com and Hotmail don't allow this any more. Use Import alert email on the Jobs tab instead.";
    else if (p.help_url) help.innerHTML = `<a href="${escapeHtml(p.help_url)}" target="_blank" rel="noopener noreferrer">Create an app password</a> for this account, then paste it below.`;
    else help.textContent = "Enter your provider's IMAP server below; their help pages list it.";
  });
  document.getElementById("mail-connect").addEventListener("click", async e => {
    const status = document.getElementById("mail-status");
    e.target.disabled = true;
    status.textContent = "Signing in…";
    const res = await fetch("/api/mail", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        address: address.value, password: document.getElementById("mail-password").value,
        server: document.getElementById("mail-server").value,
        trash: document.getElementById("mail-trash").checked,
      }),
    });
    const r = await res.json();
    e.target.disabled = false;
    if (!res.ok) { status.textContent = r.error; return; }
    loadMailSettings();
  });
}

// ---------- job titles from your resume ----------
// "Suggest titles from my resume": with an AI key the provider suggests
// titles, each with the resume line it's based on, and the user ticks which
// to add. Without a key it copies a prompt to paste into claude.ai or
// chatgpt.com. Either way, nothing is saved until the user saves.
function titleSuggester(box, addTitles) {
  box.innerHTML = `<button type="button" class="ts-go">Suggest titles from my resume</button>
    <div class="ts-out"></div>`;
  const out = box.querySelector(".ts-out");
  const uploadThen = retry => {
    out.innerHTML = `<div class="ts-upload"><small>Upload your resume (Word, .docx) first:</small>
      <input type="file" accept=".docx"> <small class="ts-status"></small></div>`;
    out.querySelector("input").addEventListener("change", async e => {
      const file = e.target.files[0];
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      out.querySelector(".ts-status").textContent = "Uploading…";
      const res = await fetch("/api/resume", { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) { out.querySelector(".ts-status").textContent = data.error; return; }
      retry();
    });
  };
  const copyPrompt = async () => {
    const data = await (await fetch("/api/ai/title-prompt")).json();
    let copied = false;
    try { await navigator.clipboard.writeText(data.prompt); copied = true; } catch (e) { /* copy by hand */ }
    out.innerHTML = `<div class="ai-option"><b>${copied ? "Prompt copied." : "Copy this prompt."}</b>
      <small>Paste it into a new chat at <a href="https://claude.ai/new" target="_blank" rel="noopener">claude.ai</a>
        or <a href="https://chatgpt.com/" target="_blank" rel="noopener">chatgpt.com</a>, then add the titles you like above.
        ${data.includes_resume ? "" : "Your resume isn't uploaded, so paste its text where the prompt says."}</small>
      <textarea class="ai-prompt" rows="6" readonly>${escapeHtml(data.prompt)}</textarea></div>`;
  };
  const suggest = async () => {
    out.innerHTML = "<small>Reading your resume…</small>";
    const res = await fetch("/api/ai/title-suggestions", { method: "POST" });
    const data = await res.json();
    if (data.needs_resume) return uploadThen(suggest);
    if (data.needs_key) {
      out.innerHTML = `<div class="ai-option"><small>No AI key is set up. You can still get suggestions from your own
        Claude or ChatGPT chat: copy a prompt with your resume and paste it there.</small>
        <div class="mail-row"><button type="button" class="ts-copy">Copy prompt</button>
          <button type="button" class="ts-upload-first link-button">Upload my resume first</button></div></div>`;
      out.querySelector(".ts-copy").addEventListener("click", copyPrompt);
      out.querySelector(".ts-upload-first").addEventListener("click", () => uploadThen(copyPrompt));
      return;
    }
    if (!res.ok) { out.innerHTML = `<small class="field-error">${escapeHtml(data.error)}</small>`; return; }
    if (!data.titles.length) { out.innerHTML = "<small>No suggestions this time. Try again.</small>"; return; }
    out.innerHTML = `<div class="ts-list">${data.titles.map((s, i) => `
        <label class="ts-item"><input type="checkbox" data-i="${i}" ${s.fit === "close" ? "checked" : ""}>
          <span><b>${escapeHtml(s.title)}</b> <span class="ts-tag ${s.fit}">${s.fit === "close" ? "Close fit" : "Next step"}</span>
            <small>${escapeHtml(s.why)}<br>From your resume: “${escapeHtml(s.evidence)}”</small></span></label>`).join("")}</div>
      <button type="button" class="primary ts-add">Add selected titles</button>
      <small class="hint">Your resume was sent to the AI provider to make these suggestions.</small>`;
    out.querySelector(".ts-add").addEventListener("click", () => {
      const picked = [...out.querySelectorAll("input:checked")].map(c => data.titles[c.dataset.i].title);
      const added = addTitles(picked);
      const already = picked.length - added;
      out.innerHTML = `<small>Added ${added} title${added === 1 ? "" : "s"}` +
        (already ? ` (${already} already in your list)` : "") + ".</small>";
    });
  };
  box.querySelector(".ts-go").addEventListener("click", suggest);
}

// Adds titles to a one-per-line textarea, skipping ones already there.
// Returns how many were added.
function addTitleLines(area, titles) {
  const lines = area.value.split("\n").map(s => s.trim()).filter(Boolean);
  const before = lines.length;
  for (const title of titles) if (!lines.some(l => l.toLowerCase() === title.toLowerCase())) lines.push(title);
  area.value = lines.join("\n");
  return lines.length - before;
}

function loadTitleSuggester() {
  const idx = settingsFields.findIndex(f => f.file === "config" && f.path === "titles.include");
  const setting = document.getElementById(`setting-${idx}`)?.closest(".setting");
  if (!setting) return;
  setting.insertAdjacentHTML("beforeend", `<div class="title-suggester"></div>`);
  titleSuggester(setting.querySelector(".title-suggester"),
    titles => addTitleLines(document.getElementById(`setting-${idx}`), titles));
}

// ---------- first-run setup wizard ----------
// Four short steps instead of the whole Settings page: what job, where,
// which companies, and (optionally) about you. It saves through the same
// /api/settings endpoint as the Settings tab, then fetches the first listings.
function showSetupWizard() {
  const field = path => settingsFields.find(f => f.path === path) || {};
  const boards = {};  // ats -> Set of slugs, starting from what's already saved
  settingsFields.filter(f => f.path.startsWith("sources.") && f.path !== "sources.off" && f.type === "list")
    .forEach(f => { boards[f.path.slice(8)] = new Set(f.value || []); });
  const savedBoards = Object.fromEntries(Object.entries(boards).map(([a, s]) => [a, s.size]));
  openModal(`
    <h2>Welcome to job-agent</h2>
    <p class="hint">Four quick questions and you'll see your first listings. You can change everything later in Settings.</p>
    <ol class="wizard-steps"><li class="active">Job</li><li>Where</li><li>Companies</li><li>You</li></ol>

    <div class="wizard-step" data-step="0">
      <div id="wz-describe" class="field hidden"><label for="wz-description">Describe the job you want, in your own words</label>
        <textarea id="wz-description" rows="3" placeholder="e.g. I've done IT support for 6 years and want a customer-facing tech role, remote or near Chicago. Not management."></textarea>
        <div class="mail-row"><button type="button" id="wz-suggest">Fill in for me</button>
          <small id="wz-suggest-status"></small></div></div>
      <div class="field"><label for="wz-titles">What job titles are you looking for?</label>
        <textarea id="wz-titles" rows="4" placeholder="One per line, e.g.&#10;Customer Success Manager&#10;Account Manager">${escapeHtml((field("titles.include").value || []).join("\n"))}</textarea>
        <small>A listing shows up if its title contains one of these. Shorter is broader: "analyst" finds more than "senior data analyst".</small>
        <div id="wz-titles-suggester" class="title-suggester"></div></div>
      <div class="field"><label for="wz-exclude">Any titles to skip? (optional)</label>
        <input id="wz-exclude" type="text" placeholder="e.g. intern, director" value="${escapeHtml((field("titles.exclude").value || []).join(", "))}"></div>
    </div>

    <div class="wizard-step hidden" data-step="1">
      <label class="checkbox-label"><input type="checkbox" id="wz-us" ${field("locations.united_states_only").value !== false ? "checked" : ""}>
        Only jobs in the United States</label>
      <div class="field"><label for="wz-cities">Want jobs near you? Enter your city (optional)</label>
        <input id="wz-cities" type="text" placeholder="e.g. Chicago, Evanston" value="${escapeHtml((field("locations.local_cities").value || []).join(", "))}">
        <small>With a city, you'll see remote jobs plus jobs in that city. Leave it empty to see every location.</small></div>
    </div>

    <div class="wizard-step hidden" data-step="2">
      <div class="field"><label for="wz-company">Which companies would you like to work for?</label>
        <div class="board-finder-row"><input id="wz-company" type="text" placeholder="Company name, e.g. Acme Robotics">
          <button type="button" id="wz-find">Find</button></div>
        <small>job-agent looks up each company's job board. Add as many as you like.</small>
        <div id="wz-results"></div></div>
      <div class="field"><label>Not sure? Let job-agent find companies hiring for your titles</label>
        <div id="wz-company-finder" class="company-finder"></div></div>
      <div id="wz-added" class="wizard-added"></div>
      <label class="checkbox-label"><input type="checkbox" id="wz-remoteok" ${field("sources.remoteok").value !== false ? "checked" : ""}>
        Also include jobs from a broad remote-jobs feed (more listings, more noise)</label>
    </div>

    <div class="wizard-step hidden" data-step="3">
      <p class="hint">Optional: used to pre-fill applications. You can skip this.</p>
      <div class="wizard-pair">
        <div class="field"><label for="wz-first">First name</label><input id="wz-first" type="text" autocomplete="given-name"></div>
        <div class="field"><label for="wz-last">Last name</label><input id="wz-last" type="text" autocomplete="family-name"></div>
      </div>
      <div class="field"><label for="wz-email">Email</label><input id="wz-email" type="email" autocomplete="email"></div>
      <small>You can upload your resume in Settings afterwards.</small>
    </div>

    <div id="wz-error" class="field-error"></div>
    <div class="actions wizard-actions">
      <button type="button" id="wz-skip" class="link-button">Skip, I'll use Settings</button>
      <span class="spacer"></span>
      <button type="button" id="wz-back" class="hidden">Back</button>
      <button type="button" class="primary" id="wz-next">Next</button>
    </div>`);
  const modal = document.getElementById("modal");
  modal.dataset.sticky = "1";
  const $ = id => document.getElementById(id);
  const splitList = s => s.split(/[\n,]/).map(x => x.trim()).filter(Boolean);
  let step = 0;
  let suggestedKeywords = null;  // keyword weights and blocks from AI, saved with the rest
  titleSuggester($("wz-titles-suggester"), titles => addTitleLines($("wz-titles"), titles));

  fetch("/api/llm").then(r => r.json()).then(ai => {
    if (!ai.configured || !$("wz-describe")) return;
    $("wz-describe").classList.remove("hidden");
    $("wz-suggest").textContent = `Fill in for me (uses ${ai.label})`;
  });
  $("wz-suggest").addEventListener("click", async () => {
    const status = $("wz-suggest-status");
    $("wz-suggest").disabled = true;
    status.className = ""; status.textContent = "Thinking…";
    try {
      const res = await fetch("/api/ai/search-suggestions", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ description: $("wz-description").value }),
      });
      const s = await res.json();
      if (!res.ok) { status.className = "field-error"; status.textContent = s.error; return; }
      $("wz-titles").value = s["titles.include"].join("\n");
      $("wz-exclude").value = s["titles.exclude"].join(", ");
      $("wz-us").checked = s["locations.united_states_only"];
      $("wz-cities").value = s["locations.local_cities"].join(", ");
      suggestedKeywords = { "keywords.boost": s["keywords.boost"], "keywords.block": s["keywords.block"] };
      const words = Object.entries(s["keywords.boost"]).map(([k, w]) => `${k} ${w > 0 ? "+" : ""}${w}`);
      status.textContent = "Filled in below and in the next step: check and edit before saving." +
        (words.length ? ` Ranking words: ${words.join(", ")}.` : "");
    } finally {
      $("wz-suggest").disabled = false;
    }
  });

  const renderAdded = () => {
    const chips = Object.entries(boards).flatMap(([ats, slugs]) => [...slugs].map(slug =>
      `<span class="chip">${escapeHtml(slug)} <small>${escapeHtml(ats)}</small>
        <button type="button" data-ats="${escapeHtml(ats)}" data-slug="${escapeHtml(slug)}" aria-label="Remove">&times;</button></span>`));
    $("wz-added").innerHTML = chips.length ? `<div class="hint">Added:</div>${chips.join("")}` : "";
    $("wz-added").querySelectorAll("button").forEach(b => b.addEventListener("click", () => {
      boards[b.dataset.ats].delete(b.dataset.slug); renderAdded();
    }));
  };
  const find = async () => {
    const name = $("wz-company").value.trim();
    if (!name) return;
    const out = $("wz-results");
    out.innerHTML = `<small>Searching…</small>`;
    const res = await fetch("/api/boards/find?company=" + encodeURIComponent(name));
    const data = await res.json();
    if (!res.ok) { out.innerHTML = `<small class="field-error">${escapeHtml(data.error)}</small>`; return; }
    if (!data.boards.length) {
      out.innerHTML = `<small>No job board found for "${escapeHtml(name)}". It may use a system job-agent can't read yet.</small>`;
      return;
    }
    // A name can match boards on several systems; the busiest is almost always the real one.
    const b = data.boards.reduce((best, x) => (x.jobs > best.jobs ? x : best));
    (boards[b.ats] ||= new Set()).add(b.slug);
    out.innerHTML = `<small>Added ${escapeHtml(name)}: ${b.jobs} open job${b.jobs === 1 ? "" : "s"}.</small>`;
    $("wz-company").value = "";
    renderAdded();
  };
  companyFinder($("wz-company-finder"), () => ({
    titles: splitList($("wz-titles").value), cities: splitList($("wz-cities").value), us_only: $("wz-us").checked,
  }), picked => { picked.forEach(b => (boards[b.ats] ||= new Set()).add(b.slug)); renderAdded(); });
  $("wz-find").addEventListener("click", find);
  $("wz-company").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); find(); } });
  renderAdded();

  const show = n => {
    step = n;
    modal.querySelectorAll(".wizard-step").forEach(s => s.classList.toggle("hidden", +s.dataset.step !== n));
    modal.querySelectorAll(".wizard-steps li").forEach((li, i) => {
      li.classList.toggle("active", i === n); li.classList.toggle("done", i < n);
    });
    $("wz-back").classList.toggle("hidden", n === 0);
    $("wz-next").textContent = n === 3 ? "Save and find jobs" : "Next";
    $("wz-error").textContent = "";
  };
  $("wz-back").addEventListener("click", () => show(step - 1));
  $("wz-skip").addEventListener("click", closeModal);
  $("wz-next").addEventListener("click", async () => {
    if (step === 0 && !splitList($("wz-titles").value).length) {
      $("wz-error").textContent = "Enter at least one job title.";
      return;
    }
    if (step < 3) return show(step + 1);
    const config = {
      "titles.include": splitList($("wz-titles").value),
      "titles.exclude": splitList($("wz-exclude").value),
      "locations.united_states_only": $("wz-us").checked,
      "locations.local_cities": splitList($("wz-cities").value),
      "sources.remoteok": $("wz-remoteok").checked,
      ...(suggestedKeywords || {}),
    };
    for (const [ats, slugs] of Object.entries(boards)) config["sources." + ats] = [...slugs];
    // Companies picked here switch their job site back on.
    config["sources.off"] = (field("sources.off").value || []).filter(a => (boards[a]?.size || 0) <= (savedBoards[a] || 0));
    const profile = { "name.first": $("wz-first").value.trim(), "name.last": $("wz-last").value.trim(),
                      "email": $("wz-email").value.trim() };
    $("wz-next").disabled = true;
    const res = await fetch("/api/settings", {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ config, profile }),
    });
    const data = await res.json();
    $("wz-next").disabled = false;
    if (!res.ok) {
      $("wz-error").textContent = Object.values(data.fields || {}).join(" ") || data.error;
      return;
    }
    closeModal();
    await loadSettings();
    showTab("jobs");
    runAction("ingest");
  });
}

document.getElementById("rerun-wizard").addEventListener("click", showSetupWizard);

// ---------- use job-agent from Claude (MCP) ----------
async function loadMcpSettings() {
  const box = document.getElementById("mcp-settings");
  const m = await (await fetch("/api/mcp")).json();
  const json = JSON.stringify(m.snippet, null, 2);
  box.innerHTML = `
    <p class="hint">Ask Claude about your job search in plain words: "What's new today?", "What's waiting on me?",
      "Shortlist the top three", "Find more companies hiring for my titles". Claude uses the same jobs and settings
      as this dashboard, and asks before changing anything. It can't apply to jobs, delete anything or see your
      passwords. <a href="#help" data-tab="help">More in Help</a>.</p>
    ${m.available ? "" : `<p class="field-error">The MCP add-on isn't installed. Run <code>pip install -r requirements.txt</code>
      in the job-agent folder, or run the start script again.</p>`}
    <div class="setting"><label>Claude Desktop</label>
      ${m.desktop.added ? `<div>Added. Quit Claude Desktop fully and open it again if job-agent isn't listed in its tools.</div>` : ""}
      <div class="mail-row">
        <button type="button" class="primary" id="mcp-add-desktop" ${m.desktop.path ? "" : "disabled"}>
          ${m.desktop.added ? "Add again (update)" : "Add to Claude Desktop"}</button>
        <span id="mcp-desktop-status" class="action-output"></span>
      </div>
      <small>${m.desktop.path ? `Adds job-agent to Claude Desktop's settings and keeps a backup of the old file.
        Then quit Claude Desktop completely and open it again.` : "Claude Desktop isn't available on this system; use the settings below."}</small></div>
    <div class="setting"><label>Claude Code</label>
      <div class="mcp-code"><code id="mcp-claude-code">${escapeHtml(m.claude_code)}</code>
        <button type="button" data-copy="mcp-claude-code">Copy</button></div>
      <small>Paste this into a terminal once.</small></div>
    <details class="setting"><summary>Other MCP apps, or set it up by hand</summary>
      <div class="mcp-code"><pre id="mcp-json">${escapeHtml(json)}</pre>
        <button type="button" data-copy="mcp-json">Copy</button></div>
      <small>Add this to your app's MCP settings file. In Claude Desktop: Settings, Developer, Edit Config.</small></details>`;
  box.querySelectorAll("[data-copy]").forEach(b => b.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(document.getElementById(b.dataset.copy).textContent); b.textContent = "Copied"; }
    catch (e) { b.textContent = "Select and copy it"; }
  }));
  document.getElementById("mcp-add-desktop").addEventListener("click", async e => {
    const out = document.getElementById("mcp-desktop-status");
    e.target.disabled = true;
    const res = await fetch("/api/mcp/claude-desktop", { method: "POST" });
    const r = await res.json();
    e.target.disabled = false;
    out.className = "action-output " + (res.ok ? "success" : "error");
    out.textContent = res.ok ? "Added. Quit Claude Desktop completely and open it again." : r.error;
  });
}
loadMcpSettings();

// ---------- find companies hiring for your titles ----------
// A wide net: the AI (or a list the user pastes, e.g. from a chat) names
// companies, the server checks each for a job board with open jobs, and the
// user ticks which to add. Companies on the avoid list are never shown.
// getSearch() returns the search being edited: {titles, avoid, cities, us_only}.
// onAdd(boards) receives [{ats, slug, name}] for the ticked companies.
function companyFinder(box, getSearch, onAdd) {
  box.innerHTML = `
    <div class="cf-actions">
      <button type="button" class="primary cf-ai">Find companies for me</button>
      <button type="button" class="cf-paste-toggle">Paste a list of companies</button>
    </div>
    <div class="cf-paste hidden">
      <small class="hint">Paste company names, one per line. No list yet? Copy the prompt below, ask Claude or
        ChatGPT, and paste its answer here.</small>
      <textarea class="cf-names" rows="5" placeholder="One company per line"></textarea>
      <div class="cf-actions"><button type="button" class="cf-check">Check these companies</button>
        <button type="button" class="link-button cf-copy">Copy a prompt to ask Claude or ChatGPT for a list</button></div>
    </div>
    <div class="cf-status hint"></div>
    <div class="cf-results"></div>`;
  const q = s => box.querySelector(s);
  const status = (text, cls = "hint") => { q(".cf-status").className = "cf-status " + cls; q(".cf-status").textContent = text; };
  fetch("/api/llm").then(r => r.json()).then(ai => {
    if (!ai.configured) { q(".cf-ai").classList.add("hidden"); q(".cf-paste").classList.remove("hidden"); q(".cf-paste-toggle").classList.add("hidden"); }
    else q(".cf-ai").textContent = `Find companies for me (uses ${ai.label})`;
  });
  q(".cf-paste-toggle").addEventListener("click", () => q(".cf-paste").classList.toggle("hidden"));
  q(".cf-copy").addEventListener("click", async () => {
    const res = await fetch("/api/companies/prompt", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ search: getSearch() }) });
    const data = await res.json();
    if (!res.ok) return status(data.error, "field-error");
    let copied = false;
    try { await navigator.clipboard.writeText(data.prompt); copied = true; } catch (e) { /* show it below */ }
    status(copied ? "Copied. Paste it into claude.ai or chatgpt.com, then paste the list it gives you above."
                  : "Copy this, paste it into claude.ai or chatgpt.com, then paste the list it gives you above.");
    if (!copied) q(".cf-results").innerHTML = `<textarea class="ai-prompt" rows="8" readonly>${escapeHtml(data.prompt)}</textarea>`;
  });
  const run = async (url, body, btn, waiting) => {
    btn.disabled = true;
    status(waiting);
    q(".cf-results").innerHTML = "";
    try {
      const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                     body: JSON.stringify({ ...body, search: getSearch() }) });
      const r = await res.json();
      if (!res.ok) return status(r.error, "field-error");
      show(r);
    } finally { btn.disabled = false; }
  };
  q(".cf-ai").addEventListener("click", e => run("/api/companies/suggest", {}, e.target,
    "Finding companies and checking each one's job board. This takes up to a minute…"));
  q(".cf-check").addEventListener("click", e => run("/api/companies/check", { names: q(".cf-names").value }, e.target,
    "Checking each company's job board…"));

  function show(r) {
    const skipped = [
      r.already.length ? `${r.already.length} already in your list` : "",
      r.avoided.length ? `${r.avoided.length} you're avoiding (${r.avoided.map(escapeHtml).join(", ")})` : "",
      r.not_found.length ? `${r.not_found.length} without a job board job-agent can read` : "",
    ].filter(Boolean).join("; ");
    if (!r.companies.length) {
      status("No new companies with open jobs found." + (skipped ? ` Skipped: ${skipped}.` : ""));
      return;
    }
    const matching = r.companies.filter(c => c.matching > 0).length;
    const n = (k, one, many) => `${k} ${k === 1 ? one : many}`;
    status(`${n(r.companies.length, "company has", "companies have")} open jobs; ` +
           `${n(matching, "has", "have")} jobs matching your titles right now${matching ? " (ticked)" : ""}.` +
           (skipped ? ` Skipped: ${skipped}.` : ""));
    q(".cf-results").innerHTML = `
      <div class="cf-list">${r.companies.map((c, i) => `
        <label class="cf-item"><input type="checkbox" data-i="${i}" ${c.matching > 0 ? "checked" : ""}>
          <span><b>${escapeHtml(c.name)}</b>
            <small>${c.matching ? `${c.matching} matching of ${c.jobs} open jobs` : `${c.jobs} open jobs, none matching yet`}${c.why ? ` · ${escapeHtml(c.why)}` : ""}</small></span>
        </label>`).join("")}</div>
      <div class="cf-actions">
        <button type="button" class="primary cf-add">Add selected companies</button>
        <button type="button" class="link-button cf-all">Select all</button>
        <span class="cf-added hint"></span>
      </div>`;
    q(".cf-all").addEventListener("click", () => box.querySelectorAll(".cf-item input").forEach(c => { c.checked = true; }));
    q(".cf-add").addEventListener("click", () => {
      const picked = [...box.querySelectorAll(".cf-item input:checked")].map(c => r.companies[c.dataset.i]);
      if (!picked.length) return;
      onAdd(picked.map(c => ({ ats: c.ats, slug: c.slug, name: c.name })));
      box.querySelectorAll(".cf-item input:checked").forEach(c => c.closest(".cf-item").remove());
      q(".cf-added").textContent = `Added ${picked.length}.`;
    });
  }
}

// The company list card at the top of Sources: search every company job-agent
// knows for the user's titles, and (smaller) update that list from Common Crawl.
// Both run on a background thread; this polls for progress.
function loadDirectorySetting() {
  const summary = document.getElementById("sources-summary");
  if (!summary) return;
  summary.insertAdjacentHTML("afterend", `
    <div class="company-list-card" id="directory-setting">
      <h3>Find companies hiring for your job titles</h3>
      <p id="directory-intro">job-agent comes with a list of companies that post their jobs on
        Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee and iCIMS.</p>
      <p>Search them all for open jobs that match your job titles. Companies that are hiring
        are added to the job sites below, and your daily check looks at them from then on.</p>
      <div class="company-list-action">
        <button type="button" class="primary" id="directory-sweep">Search all companies</button>
        <span id="directory-sweep-status" class="hint"></span>
      </div>
      <details class="company-list-more">
        <summary id="directory-status">About the company list</summary>
        <p>The list is gathered from Common Crawl, a free public archive of the web. Updating it
          finds companies that started using these job sites since. It takes about an hour;
          you can keep using job-agent meanwhile.</p>
        <button type="button" id="directory-refresh">Update company list</button>
      </details>
    </div>`);
  const $ = id => document.getElementById(id);
  const titles = (settingsFields.find(f => f.path === "titles.include") || {}).value || [];
  const day = iso => new Date(iso + "T12:00").toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  let sweeping = false;
  const show = async () => {
    if (!document.body.contains($("directory-setting"))) return;
    const d = await (await fetch("/api/directory")).json();
    const total = Object.values(d.counts).reduce((a, b) => a + b, 0);
    if (total) {
      $("directory-intro").innerHTML = `job-agent comes with a list of <b>${total.toLocaleString()} companies</b> ` +
        `that post their jobs on Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee and iCIMS.`;
      $("directory-sweep").textContent = `Search all ${total.toLocaleString()} companies`;
    }
    $("directory-status").textContent = d.running ? `Updating the company list: ${d.progress}`
      : d.error ? `The company list update stopped: ${d.error}`
      : `About the company list (${d.source === "refreshed" ? "updated" : "built"} ${d.built ? day(d.built) : "never"})`;
    $("directory-refresh").disabled = d.running;

    const sw = d.sweep, status = $("directory-sweep-status");
    status.className = "hint";
    if (!titles.length) {
      status.textContent = "Add your job titles under Search above and save first.";
    } else if (sw.running) {
      status.textContent = `Searching: ${sw.progress}`;
    } else if (sw.error) {
      status.className = "field-error";
      status.textContent = `The search stopped: ${sw.error}`;
    } else if (sweeping && sw.result) {
      status.textContent = `Done: ${sw.result.added.toLocaleString()} companies hiring for your titles were added below.`;
      sweeping = false;
      return loadSettings();  // the new companies are saved; show them in the fields
    } else {
      status.textContent = sw.last
        ? `Last searched ${day(sw.last.date)}: ${sw.last.added.toLocaleString()} companies added. Takes 2 to 3 minutes.`
        : "Takes 2 to 3 minutes. You can keep using job-agent meanwhile.";
    }
    $("directory-sweep").disabled = !titles.length || sw.running;
    sweeping = sweeping || sw.running;
    if (d.running || sw.running) setTimeout(show, 3000);
  };
  $("directory-sweep").addEventListener("click", async () => {
    $("directory-sweep").disabled = true;
    sweeping = true;
    await startSweep();
    show();
  });
  $("directory-refresh").addEventListener("click", async () => {
    $("directory-refresh").disabled = true;
    await fetch("/api/directory/refresh", { method: "POST" });
    show();
  });
  show();
}

// Search all companies: checks every company on the company list for jobs
// matching the user's titles and saves those hiring. The note above the job
// list shows progress, then finds their jobs; between searches it reminds
// the user once the last search is over a month old.
async function startSweep() {
  const res = await fetch("/api/directory/sweep", { method: "POST" });
  if (!res.ok) showActionOutput("Save your job titles in Settings first, then search all companies.", "error");
  sessionStorage.setItem("sweep-started", "1");
  loadSweepNote();
}
async function loadSweepNote() {
  const note = document.getElementById("sweep-note");
  let d;
  try { d = (await (await fetch("/api/directory")).json()).sweep; } catch { return; }
  const watching = sessionStorage.getItem("sweep-started");
  const line = (text, button) => {
    note.innerHTML = `<div class="reminder"><span class="reminder-text">${text}</span>${button || ""}</div>`;
    note.classList.remove("hidden");
  };
  if (d.running) {
    line(`<b>Searching all companies for your job titles.</b> <span class="hint">${escapeHtml(d.progress)}</span>`);
    setTimeout(loadSweepNote, 5000);
    return;
  }
  if (watching) {
    sessionStorage.removeItem("sweep-started");
    if (d.error) {
      line(`<b>Search of all companies stopped:</b> ${escapeHtml(d.error)}`);
      return;
    }
    if (d.result) {
      line(`<b>Searched ${d.result.checked.toLocaleString()} companies:</b> ${d.result.added.toLocaleString()} ` +
        `hiring for your titles, added to your search.` + (d.result.added ? " Finding their jobs now." : ""));
      if (d.result.added) runAction("ingest");
      return;
    }
  }
  const days = d.last ? Math.floor((Date.now() - new Date(d.last.date)) / 864e5) : null;
  if (days !== null && days < 30) { note.classList.add("hidden"); return; }
  line(days === null
    ? `<b>Find more companies hiring for your titles.</b> <span class="hint">job-agent can check every company on its list (a few minutes, in the background).</span>`
    : `<b>Last searched all companies ${days} days ago.</b> <span class="hint">New companies may be hiring for your titles.</span>`,
    `<button type="button" id="sweep-start">Search all companies</button>`);
  document.getElementById("sweep-start").addEventListener("click", startSweep);
}

// Find a company's job board: the server probes the supported ATS APIs for
// slugs derived from the name. "Add" appends the slug to that source's list.
function loadBoardFinder() {
  const sources = document.getElementById("directory-setting") || document.getElementById("sources-summary");
  if (!sources) return;
  sources.insertAdjacentHTML("afterend", `
    <div class="setting board-finder">
      <label for="board-finder-input">Find a company's job board</label>
      <div class="board-finder-row">
        <input id="board-finder-input" type="text" placeholder="Company name, e.g. Acme Robotics">
        <button type="button" id="board-finder-btn">Find</button>
      </div>
      <small>Checks Greenhouse, Lever, Ashby, SmartRecruiters, Recruitee, Workable and iCIMS for a board with open jobs.</small>
      <div id="board-finder-results"></div>
    </div>`);
  const input = document.getElementById("board-finder-input");
  const run = async () => {
    const out = document.getElementById("board-finder-results");
    const name = input.value.trim();
    if (!name) return;
    out.innerHTML = `<small>Searching…</small>`;
    const res = await fetch("/api/boards/find?company=" + encodeURIComponent(name));
    const data = await res.json();
    if (!res.ok) { out.innerHTML = `<small class="field-error">${escapeHtml(data.error)}</small>`; return; }
    if (!data.boards.length) {
      out.innerHTML = `<small>No board with open jobs found for "${escapeHtml(name)}". It may use Workday or another system; check its careers page.</small>`;
      return;
    }
    out.innerHTML = data.boards.map((b, i) => `
      <div class="board-result">
        <span><b>${escapeHtml(b.ats)}</b>: ${escapeHtml(b.slug)} <small>(${b.jobs} open jobs)</small></span>
        <button type="button" data-i="${i}">Add</button>
      </div>`).join("");
    out.querySelectorAll("button").forEach(btn => btn.addEventListener("click", () => {
      const b = data.boards[btn.dataset.i];
      addBoard(b.ats, b.slug);
      btn.disabled = true;
      btn.textContent = "Added — save to keep";
    }));
  };
  document.getElementById("board-finder-btn").addEventListener("click", run);
  const finder = document.querySelector(".board-finder");
  finder.insertAdjacentHTML("afterend", `
    <div class="setting">
      <label>Check companies you have in mind</label>
      <small>Paste company names, and job-agent checks each one's job board and ticks the ones with
        matching jobs right now. Companies under "Companies to hide" are never suggested.</small>
      <div id="settings-company-finder" class="company-finder"></div>
    </div>`);
  const valueOf = path => {
    const i = settingsFields.findIndex(f => f.file === "config" && f.path === path);
    try { return i < 0 ? undefined : readField(settingsFields[i], i); } catch (e) { return undefined; }
  };
  companyFinder(document.getElementById("settings-company-finder"), () => ({
    titles: valueOf("titles.include"), avoid: valueOf("companies.exclude"),
    cities: valueOf("locations.local_cities"), us_only: valueOf("locations.united_states_only"),
  }), picked => {
    picked.forEach(b => addBoard(b.ats, b.slug));
    const out = document.getElementById("settings-output");
    out.textContent = `Added ${picked.length} compan${picked.length === 1 ? "y" : "ies"}. Click Save settings to keep them.`;
    out.className = "action-output warn";
  });
  input.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); run(); } });
}

document.getElementById("settings-form").addEventListener("submit", async e => {
  e.preventDefault();
  const out = document.getElementById("settings-output");
  document.querySelectorAll(".field-error").forEach(el => el.textContent = "");
  const body = { config: {}, profile: {} };
  try {
    settingsFields.forEach((f, i) => { body[f.file][f.path] = readField(f, i); });
  } catch (err) {
    out.textContent = err.message; out.className = "action-output error";
    return;
  }
  const res = await fetch("/api/settings", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    for (const [key, msg] of Object.entries(data.fields || {})) {
      const el = document.querySelector(`.setting[data-key="${CSS.escape(key)}"] .field-error`);
      if (el) el.textContent = msg;
    }
    out.textContent = data.error || "save failed"; out.className = "action-output error";
    return;
  }
  out.textContent = ["Saved.", ...data.warnings].join(" ");
  out.className = "action-output " + (data.warnings.length ? "warn" : "success");
  document.getElementById("setup-banner").classList.add("hidden");
  applyDefaultScoreFilter();
});

// ---------- init ----------
// A tab named in the address (#help, #pipeline, ...) opens on load and when it changes.
function tabFromAddress() {
  const name = location.hash.slice(1);
  if (document.querySelector(`.tab-btn[data-tab="${CSS.escape(name)}"]`)) showTab(name);
}
window.addEventListener("hashchange", tabFromAddress);
tabFromAddress();
// First run (no config.json/profile.json yet): open straight onto Settings.
loadSettings().then(s => {
  if (!s.configured) { showTab("settings"); showSetupWizard(); } else loadSweepNote();
});
loadSummary();
applyDefaultScoreFilter().then(loadJobs);
loadContacts();
loadFilterOptions();
loadScheduleStatus();
