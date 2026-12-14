"use strict";
const TOKEN = new URLSearchParams(location.search).get("t") || "";
const S = { view: "dashboard", result: null, hole: null, filter: "issues", ai: {}, aiBusy: {}, config: {}, update: {}, version: "" };
const $ = (sel) => document.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (v, d = 2) => (v === null || v === undefined || v === "" ? "" : Number(v).toLocaleString("id-ID", { maximumFractionDigits: d }));

async function api(path, body) {
  const opt = { method: body === undefined ? "GET" : "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" } };
  if (body !== undefined) opt.body = JSON.stringify(body);
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
function toast(msg, ms = 4000) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), ms); }
function loading(on, text = "Memeriksa…") {
  let el = $("#loading");
  if (on && !el) { el = document.createElement("div"); el.id = "loading"; el.className = "loading"; el.innerHTML = `<span class="spinner"></span> ${esc(text)}`; document.body.appendChild(el); }
  if (!on && el) el.remove();
}
function md(text) {
  const lines = esc(text).split(/\r?\n/);
  let html = "", list = null;
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  for (let l of lines) {
    l = l.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
    let m;
    if ((m = l.match(/^\s*\d+[.)]\s+(.*)/))) { if (list !== "ol") { close(); html += "<ol>"; list = "ol"; } html += `<li>${m[1]}</li>`; }
    else if ((m = l.match(/^\s*[-*•]\s+(.*)/))) { if (list !== "ul") { close(); html += "<ul>"; list = "ul"; } html += `<li>${m[1]}</li>`; }
    else if (l.trim().startsWith("#")) { close(); html += `<p><strong>${l.replace(/^#+\s*/, "")}</strong></p>`; }
    else if (l.trim()) { close(); html += `<p>${l}</p>`; }
  }
  close();
  return html;
}

/* ------------------------------------------------------------ actions */
async function pickFolder() {
  try {
    const { path } = await api("/api/pick-folder", {});
    if (path) await analyze(path);
  } catch (e) { toast(e.message); }
}
async function analyze(path) {
  loading(true, "Memeriksa folder DPO…");
  try {
    S.result = await api("/api/analyze", { path, project: $("#project").value });
    S.ai = {}; S.hole = null; S.view = "dashboard";
    render();
  } catch (e) { toast(e.message, 7000); }
  finally { loading(false); }
}
async function askAI(key, hole, question) {
  S.aiBusy[key] = true; render();
  try { const r = await api("/api/ai", { hole, question }); S.ai[key] = { text: r.text, q: question }; }
  catch (e) { S.ai[key] = { error: e.message, q: question }; }
  S.aiBusy[key] = false; render();
}
async function exportReport() {
  try { const r = await api("/api/export", {}); if (r.path) toast("Laporan disimpan: " + r.path, 6000); }
  catch (e) { toast(e.message); }
}
async function openPath(p) { try { await api("/api/open", { path: p }); } catch (e) { toast(e.message); } }

/* ------------------------------------------------------------- update */
async function refreshUpdate(action) {
  try { S.update = await api(action ? `/api/update/${action}` : "/api/update", action ? {} : undefined); } catch (e) { toast(e.message); }
  renderUpdate();
  if (["downloading", "extracting", "checking"].includes(S.update.status)) setTimeout(() => refreshUpdate(), 700);
  if (S.update.status === "restarting" && !S.watchingRestart) { S.watchingRestart = true; watchRestart(); }
}
async function watchRestart() {
  // server lama berhenti -> tandai jendela ini sebagai jendela lama
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    try { await fetch("/api/update", { headers: { "X-Token": TOKEN } }); }
    catch { S.oldClosed = true; renderUpdate(); setTimeout(() => window.close(), 8000); return; }
  }
}
function renderUpdate() {
  const u = S.update || {}, b = $("#update-banner");
  $("#upd-dot").hidden = !["available", "ready"].includes(u.status);
  let html = "";
  if (u.status === "available") html = `<strong>Versi baru ${esc(u.latest)} tersedia</strong> (sekarang ${esc(u.current)}). <button class="btn primary" data-act="upd-download">Download update</button> <button class="btn" data-view="settings">Lihat perubahan</button>`;
  else if (u.status === "downloading" || u.status === "extracting") html = `Mengunduh update ${esc(u.latest)}… <div class="progress"><div style="width:${u.progress || 0}%"></div></div> ${u.progress || 0}%`;
  else if (u.status === "ready") html = `<strong>Update ${esc(u.latest)} siap dipasang.</strong> <button class="btn primary" data-act="upd-apply">Restart sekarang</button>`;
  else if (u.status === "restarting") html = S.oldClosed
    ? `<strong>Versi lama sudah ditutup.</strong> Versi ${esc(u.latest)} terbuka di jendela baru dalam beberapa detik — jendela ini boleh ditutup. <button class="btn" data-act="close-window">Tutup jendela ini</button>`
    : `<span class="spinner"></span> Memasang update ${esc(u.latest)}… aplikasi akan tertutup dan terbuka lagi.`;
  b.innerHTML = html; b.hidden = !html;
  if (S.view === "settings") render();
}

/* -------------------------------------------------------------- views */
function sevCounts(c) { return `<span class="c-err"><strong>${c.error}</strong> error</span> · <span class="c-warn"><strong>${c.warning}</strong> warn</span>`; }
function chip(status) { return status === "error" ? `<span class="chip error">Cek manual</span>` : status === "warning" ? `<span class="chip warning">Perlu review</span>` : `<span class="chip ok">Sesuai SOP</span>`; }
function findingsList(list, showHole) {
  if (!list.length) return `<p class="c-ok">Tidak ada temuan.</p>`;
  const order = { error: 0, warning: 1, info: 2 };
  return [...list].sort((a, b) => order[a.severity] - order[b.severity]).map((f) => `
    <div class="finding"><span class="sev ${f.severity}">${f.severity.toUpperCase()}</span>
      <div><div>${showHole && f.hole ? `<strong class="mono">${esc(f.hole)}</strong> · ` : ""}${f.sample_id ? `<span class="mono">${esc(f.sample_id)}</span> · ` : ""}${esc(f.message)}</div>
      <div class="sop">${esc(f.category)}${f.location ? " · " + esc(f.location) : ""}${f.sop ? " · " + esc(f.sop) : ""}</div></div></div>`).join("");
}
function aiPanel(key, hole, title) {
  const a = S.ai[key], busy = S.aiBusy[key];
  const enabled = S.config.ai_enabled !== false;
  let body = "";
  if (!enabled) body = `<p>AI Insight dimatikan. Aktifkan di <a href="#" data-view="settings" style="color:#5EC2B4">Pengaturan</a>.</p>`;
  else if (busy) body = `<p><span class="spinner"></span> Claude sedang menganalisis…</p>`;
  else if (a && a.error) body = `<p style="color:#FCA5A5">${esc(a.error)}</p>`;
  else if (a) body = `${a.q ? `<p><em>Pertanyaan: ${esc(a.q)}</em></p>` : ""}<div class="body">${md(a.text)}</div>`;
  else body = `<p>Klik <strong>Buat insight</strong> agar Claude merangkum temuan, memberi prioritas perbaikan, dan pola kesalahan.${S.config.api_key_set ? "" : ` <br>API key belum diatur — buka <a href="#" data-view="settings" style="color:#5EC2B4">Pengaturan</a>.`}</p>`;
  return `<aside class="ai side" aria-label="AI Insight">
    <h2><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#5EC2B4" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 3v3M12 18v3M3 12h3M18 12h3M6 6l2 2M16 16l2 2M6 18l2-2M16 8l2-2"/><circle cx="12" cy="12" r="3"/></svg>${esc(title)}</h2>
    ${body}
    ${enabled ? `<div><button class="btn ghost" data-act="ai" data-key="${esc(key)}" data-hole="${esc(hole || "")}" ${busy ? "disabled" : ""}>${a ? "Buat ulang insight" : "Buat insight"}</button></div>
    <form data-act="ask" data-key="${esc(key)}" data-hole="${esc(hole || "")}"><label for="ask-${esc(key)}">Tanya AI</label>
      <input id="ask-${esc(key)}" name="q" type="text" placeholder="mis. Sampel mana yang paling perlu dicek ulang?" ${busy ? "disabled" : ""}></form>` : ""}
    <div class="fine">Insight dibuat AI dari hasil cek aturan — selalu verifikasi di folder/form asli.</div>
  </aside>`;
}

function viewEmpty() {
  const last = S.config.last_folder;
  return `<section class="card empty"><h2>Pilih folder DPO untuk mulai</h2>
    <p>Folder DPO berisi beberapa folder Hole ID (masing-masing berisi file Excel logging, foto core box, blank, duplicate, karung, dan koordinat).<br>
    Bisa juga memilih satu folder Hole ID saja.</p>
    <p><button class="btn primary" data-act="pick">Pilih Folder DPO…</button>
    ${last ? ` <button class="btn" data-act="reanalyze" data-path="${esc(last)}">Buka terakhir: ${esc(last)}</button>` : ""}</p></section>`;
}

function viewDashboard() {
  const r = S.result;
  if (!r) return viewEmpty();
  const q = r.qaqc, gc = r.project === "GC";
  const blankOk = q.blank >= q.need_blank;
  const dupOk = gc ? q.dup >= q.need_dup : q.dup === 0;
  const dpoQ = r.findings.filter((f) => f.code.startsWith("Q1") && f.severity === "error");
  const alert = r.manual_check
    ? `<div class="alert warn" role="alert"><strong>⚠</strong><div><strong>DPO ini belum memenuhi kriteria — perlu pengecekan manual pada folder.</strong>
        <div>${dpoQ.length ? dpoQ.map((f) => esc(f.message)).join("<br>") : `Ada ${r.counts.error} error pada data logging. Lihat detail per hole di bawah.`}</div></div></div>`
    : `<div class="alert ok"><strong>✓</strong><div><strong>Semua pengecekan lolos.</strong> QAQC DPO sesuai SOP.</div></div>`;
  const holes = r.holes.map((h) => `<tr class="click" data-hole="${esc(h.hole)}" tabindex="0">
      <th scope="row" class="mono"><a href="#" data-hole="${esc(h.hole)}">${esc(h.hole)}</a></th>
      <td>${h.stats.eoh != null ? num(h.stats.eoh) + " m" : "—"}</td><td>${h.stats.samples ?? 0}</td><td>${h.stats.blanks ?? 0}</td><td>${h.stats.dups ?? 0}</td>
      <td>${h.stats.total_rec_calc != null ? num(h.stats.total_rec_calc) + "%" : "—"}</td><td>${esc(h.project)}</td>
      <td>${sevCounts(h.counts)}</td><td>${chip(h.status)}</td></tr>`).join("");
  const folders = r.holes.map((h) => {
    const ff = h.findings.filter((f) => f.category === "Isi folder");
    return `<div class="mini"><div class="mono" style="font-weight:600">${esc(h.hole)}</div>
      ${ff.length ? ff.map((f) => `<div class="chk ${f.severity === "error" ? "c-err" : f.severity === "warning" ? "c-warn" : "c-muted"}">${esc(f.message)}</div>`).join("") : `<div class="chk c-ok">Lengkap: Excel, foto core box, blank/dup, karung, koordinat</div>`}
      <div class="chk c-muted">${h.stats.photos ?? 0} foto core box</div></div>`;
  }).join("");
  return `
  <section class="head"><div><div class="eyebrow">DPO aktif</div><h1 class="title">${esc(r.dpo_id)}</h1>
    <div class="path mono">${esc(r.path)} · ${r.holes.length} Hole ID · Project ${esc(r.project)}${$("#project").value ? " (dipilih manual)" : " (deteksi dari Hole ID)"}</div></div>
    <div class="actions"><button class="btn" data-act="reanalyze" data-path="${esc(r.path)}">Cek ulang</button>
    <button class="btn" data-act="open" data-path="${esc(r.path)}">Buka folder</button>
    <button class="btn" data-act="export">Export laporan Excel</button></div></section>
  ${alert}
  <section class="kpis" aria-label="Ringkasan">
    <div class="card kpi"><div class="lbl">Total sampel</div><div class="val">${q.samples}</div><div class="note c-muted">${q.samples - q.blank - q.dup} reguler · ${q.blank} blank · ${q.dup} dup</div></div>
    <div class="card kpi"><div class="lbl">Sample Blank</div><div class="val ${blankOk ? "c-ok" : "c-err"}">${q.blank} <small>/ min ${q.need_blank}</small></div><div class="note ${blankOk ? "c-ok" : "c-err"}">${blankOk ? "Sesuai" : "Kurang " + (q.need_blank - q.blank)} · 1 per 50 sampel</div></div>
    <div class="card kpi"><div class="lbl">Sample Duplicate</div><div class="val ${dupOk ? "c-ok" : "c-err"}">${q.dup} <small>${gc ? "/ min " + q.need_dup : "/ tidak dipakai"}</small></div><div class="note ${dupOk ? "c-ok" : "c-err"}">${gc ? (dupOk ? "Sesuai" : "Kurang " + (q.need_dup - q.dup)) + " · 1 per 30 sampel (GC)" : (dupOk ? "Sesuai (RDP tanpa duplicate)" : "RDP tidak memakai duplicate")}</div></div>
    <div class="card kpi"><div class="lbl">Error</div><div class="val c-err">${r.counts.error}</div><div class="note c-muted">Wajib diperbaiki</div></div>
    <div class="card kpi"><div class="lbl">Warning</div><div class="val c-warn">${r.counts.warning}</div><div class="note c-muted">Perlu cek manual</div></div>
  </section>
  <div class="row">
    <section class="card grow"><div class="pad" style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap"><h2>Hole ID dalam DPO</h2><span class="c-muted">Klik hole untuk detail baris</span></div>
      <div class="scroll"><table class="t"><thead><tr><th scope="col">Hole ID</th><th scope="col">EOH</th><th scope="col">Sampel</th><th scope="col">Blank</th><th scope="col">Dup</th><th scope="col">Total Rec</th><th scope="col">Type</th><th scope="col">Temuan</th><th scope="col">Status</th></tr></thead>
      <tbody>${holes || `<tr><td colspan="9">Tidak ada folder Hole ID.</td></tr>`}</tbody></table></div></section>
    ${aiPanel("dpo", null, "AI Insight · DPO")}
  </div>
  ${r.findings.length ? `<section class="card pad"><h2 style="margin-bottom:8px">Temuan tingkat DPO</h2>${findingsList(r.findings)}</section>` : ""}
  <section class="card pad"><h2 style="margin-bottom:12px">Kelengkapan isi folder per Hole ID</h2><div class="minicards">${folders}</div></section>`;
}

function cellClass(s, field) {
  const f = s.flags.filter((x) => x.field === field);
  if (f.some((x) => x.severity === "error")) return "cell-error";
  if (f.some((x) => x.severity === "warning")) return "cell-warning";
  return "";
}
const PROFILE_COLORS = { LIM: "#C0502E", FSAP: "#E8B04A", RSAP: "#7FA65A", BRK: "#2F4F63", CST: "#8E7CC3" };

function viewHole() {
  const r = S.result, h = r && r.holes.find((x) => x.hole === S.hole);
  if (!h) { S.view = "dashboard"; return viewDashboard(); }
  const st = h.stats, hd = h.header || {};
  const chk = (ok, txt) => `<div class="chk ${ok ? "c-ok" : "c-err"}">${ok ? "✓" : "✗"} ${esc(txt)}</div>`;
  const near = (a, b) => a != null && b != null && Math.abs(Number(a) - Number(b)) < 0.02;
  const parseN = (s) => { if (!s) return null; const v = parseFloat(String(s).replace(/[^\d,.-]/g, "").replace(",", ".")); return isNaN(v) ? null : v; };
  const codes = new Set(h.findings.map((f) => f.code));
  const cards = `
    <div class="mini"><div class="lbl">EOH</div><div class="val">${esc(hd.eoh || "—")}</div>${chk(!codes.has("H02") && !codes.has("R04"), st.pipe_depth != null ? `rumus pipa ${num(st.pipe_depth)} m` : "sesuai log")}</div>
    <div class="mini"><div class="lbl">Tebal Limonite</div><div class="val">${esc(hd.thick_lim || "—")}</div>${chk(near(parseN(hd.thick_lim), st.thick_lim), `hitungan log ${num(st.thick_lim)} m`)}</div>
    <div class="mini"><div class="lbl">Tebal SAP</div><div class="val">${esc(hd.thick_sap || "—")}</div>${chk(near(parseN(hd.thick_sap), st.thick_sap), `FSAP+RSAP ${num(st.thick_sap)} m`)}</div>
    <div class="mini"><div class="lbl">Total Rec</div><div class="val">${esc(hd.total_rec || "—")}</div>${chk(!codes.has("R05"), st.total_rec_calc != null ? `hitung ${num(st.total_rec_calc)}%` : "")}</div>
    <div class="mini"><div class="lbl">Bedrock di EOH</div><div class="val">${num(st.brk_at_eoh)} m</div>${chk(!codes.has("E01") && !codes.has("E02"), "target 5–8 m")}</div>
    <div class="mini"><div class="lbl">Number of samples</div><div class="val" style="font-size:14px">${esc(hd.number_of_samples || "—")}</div>${chk(!codes.has("H05") && !codes.has("S01") && !codes.has("S02") && !codes.has("S03"), `${st.samples} baris, Sample ID ${codes.has("S01") || codes.has("S02") ? "bermasalah" : "urut"}`)}</div>
    <div class="mini"><div class="lbl">DPO ID</div><div class="val" style="font-size:16px">${esc(hd.dpo_id || "—")}</div><div class="chk c-muted">${esc(hd.rig_number || "")} · ${esc(hd.core_size || "")}</div></div>`;
  const reg = h.samples.filter((s) => s.kind === "regular" && s.from != null && s.to != null);
  const total = reg.length ? reg[reg.length - 1].to : 1;
  const segs = []; for (const s of reg) { const last = segs[segs.length - 1]; if (last && last.major === s.major) last.to = s.to; else segs.push({ major: s.major, from: s.from, to: s.to }); }
  const bar = segs.map((g) => `<div title="${esc(g.major)} ${num(g.from)}–${num(g.to)} m" style="flex:${g.to - g.from};background:${PROFILE_COLORS[g.major] || "#999"}"></div>`).join("");
  const legend = segs.map((g) => `<div><strong>${esc(g.major)}</strong> ${num(g.from)}–${num(g.to)} m</div>`).join("");
  const rows = h.samples.filter((s) => S.filter === "all" || s.flags.length || s.kind !== "regular");
  const td = (s, field, v) => `<td class="${cellClass(s, field)}">${v === "" || v == null ? "" : esc(v)}</td>`;
  const table = rows.map((s) => {
    const worst = s.flags.some((f) => f.severity === "error") ? "error" : s.flags.some((f) => f.severity === "warning") ? "warning" : "";
    const status = s.flags.length ? s.flags.map((f) => `<div class="${f.severity === "error" ? "c-err" : f.severity === "warning" ? "c-warn" : "c-muted"}">${esc(f.message)}</div>`).join("") : s.kind === "blank" ? `<span class="chip info">Blank</span>` : s.kind === "dup" ? `<span class="chip info">Duplicate</span>` : `<span class="c-ok">OK</span>`;
    return `<tr class="kind-${s.kind}">${td(s, "from", num(s.from))}${td(s, "to", num(s.to))}${td(s, "length", num(s.length))}${td(s, "rec", num(s.rec))}${td(s, "major", s.major)}${td(s, "minor", s.minor)}${td(s, "minor_pct", num(s.minor_pct))}${td(s, "rock_pct", num(s.rock_pct))}${td(s, "rock_type", s.rock_type)}
      <th scope="row" class="mono ${worst ? "c-" + (worst === "error" ? "err" : "warn") : ""}" style="font-weight:500">${esc(s.sample_id)}</th>${td(s, "minerals", s.minerals.join(", "))}${td(s, "wd_major", num(s.wd_major))}${td(s, "wd_minor", num(s.wd_minor))}${td(s, "serp", s.serp)}${td(s, "remark", s.remark)}<td style="min-width:240px">${status}</td></tr>`;
  }).join("");
  const nonSample = h.findings.filter((f) => !f.sample_id);
  return `
  <section class="head"><div><a href="#" data-view="dashboard">← DPO ${esc(r.dpo_id)}</a>
    <h1 class="title mono">${esc(h.hole)} ${chip(h.status)}</h1>
    ${h.sheets ? `<div class="path">Sheet dibaca: <strong>${esc(h.sheets.logging.join(", ") || "—")}</strong> · recovery: <strong>${esc(h.sheets.recovery || "—")}</strong>${h.sheets.skipped.length ? ` · diabaikan: ${esc(h.sheets.skipped.join(", "))}` : ""}</div>` : ""}
    <div class="path">Project ${esc(h.project)}${h.project_detected ? ` (Hole ID ${h.project_detected === "GC" ? "3" : "2"} huruf)` : ""} · ${sevCounts(h.counts)}</div></div>
    <div class="actions"><button class="btn" data-act="open" data-path="${esc(h.path)}">Buka folder hole</button>${h.excel ? `<button class="btn" data-act="open" data-path="${esc(h.excel)}">Buka Excel</button>` : ""}</div></section>
  <div class="row">
    <section class="grow"><h2 style="font-size:15px;margin-bottom:10px" class="c-muted">Header form vs hasil hitung aplikasi</h2><div class="minicards">${cards}</div></section>
    <section class="card pad side" style="flex:0 1 300px"><div class="profile"><div class="bar" role="img" aria-label="Profil laterit">${bar}</div><div class="legend">${legend}<div class="c-muted" style="margin-top:6px">Total ${num(total)} m</div></div></div></section>
  </div>
  <section class="card"><div class="pad" style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:center"><h2>Sample log</h2>
    <div class="filters"><button data-filter="issues" class="${S.filter === "issues" ? "on" : ""}">Bermasalah + QAQC</button><button data-filter="all" class="${S.filter === "all" ? "on" : ""}">Semua baris (${h.samples.length})</button></div></div>
    <div class="scroll" style="max-height:620px"><table class="t"><thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">Len</th><th scope="col">Rec%</th><th scope="col">Major</th><th scope="col">Minor</th><th scope="col">Min%</th><th scope="col">Rock%</th><th scope="col">Rock</th><th scope="col">Sample ID</th><th scope="col">Mineral</th><th scope="col">WD</th><th scope="col">WD min</th><th scope="col">Serp</th><th scope="col">Remark</th><th scope="col">Hasil cek</th></tr></thead>
    <tbody>${table || `<tr><td colspan="16" class="c-ok">Tidak ada baris bermasalah.</td></tr>`}</tbody></table></div></section>
  <div class="row">
    <section class="card pad grow"><h2 style="margin-bottom:8px">Temuan lain (header, recovery, EOH, folder)</h2>${findingsList(nonSample)}</section>
    ${aiPanel("hole:" + h.hole, h.hole, "AI Insight · " + h.hole)}
  </div>`;
}

function viewRules() {
  return `<section><div class="eyebrow">Referensi</div><h1 class="title">Aturan SOP per type project</h1>
    <p class="c-muted">Type project dideteksi dari Hole ID: <strong>3 huruf</strong> di depan (mis. KRG7913) = GC, <strong>2 huruf</strong> = RDP. Bisa diganti manual di menu atas.</p></section>
  <section class="card"><div class="scroll"><table class="t"><thead><tr><th scope="col" style="width:22%">Aturan</th><th scope="col" style="width:30%">GC · Grade Control</th><th scope="col" style="width:30%">RDP · Resource Development</th><th scope="col">Sumber</th></tr></thead><tbody>
    <tr><th scope="row">Sample Blank</th><td>1 per 50 sampel · min 2 per DPO ±100</td><td>1 per 50 sampel · min 2 per DPO ±100</td><td>Logging hal. 21–22</td></tr>
    <tr><th scope="row">Sample Duplicate</th><td>1 per 30 sampel · min 3 per DPO ±100</td><td class="c-err"><strong>Tidak dipakai</strong></td><td>Logging hal. 21–22</td></tr>
    <tr><th scope="row">Panjang sampel</th><td>1 core 1 m = 1 sampel</td><td>Facies ≥25 cm dipisah; &lt;25 cm jadi minor</td><td>Logging hal. 12, 19–20</td></tr>
    <tr><th scope="row">Cara sampling</th><td>Half core</td><td>Presisi, mixing chart priority</td><td>Logging hal. 19, 28</td></tr></tbody></table></div></section>
  <section class="kpis">
    <div class="card pad"><h3>Sample log</h3><ul>
      <li>Kolom wajib: From, To, Length, Rec%, Major, Sample ID, WD major</li>
      <li>Rock% boleh kosong untuk LIM/FSAP tanpa minor batuan; wajib bila ada CST/RSAP/RZ/BRK</li>
      <li>Serpentinization rate hanya untuk FSAP, RSAP, BRK (wajib di RSAP/BRK)</li>
      <li>Minor → Minor% &amp; WD minor wajib</li>
      <li>Panjang 0,25–1 m; Rec% = Length/(To−From)×100</li>
      <li>Kedalaman bersambung 0 → EOH, tanpa gap/overlap</li></ul></div>
    <div class="card pad"><h3>Sample ID &amp; header</h3><ul>
      <li>Sample ID = HOLEID + 01, 02, … urut, tanpa dobel, tanpa spasi</li>
      <li>Number of samples (mis. KRG791301-KRG791337) cocok dengan Sample ID pertama/terakhir dan jumlah baris</li>
      <li>Hole ID folder = nama file Excel = DRILL HOLE di RECOVERY</li>
      <li>EOH, tebal LIM, tebal SAP, Total Rec header = hasil hitung</li>
      <li>DPO ID sama untuk semua hole dalam satu DPO</li></ul></div>
    <div class="card pad"><h3>QAQC</h3><ul>
      <li>Blank: baris tanpa kedalaman, remark "BLANK"</li>
      <li>Duplicate (FD1) harus identik dengan induk (P1) kecuali Sample ID</li>
      <li>Setiap P harus punya pasangan FD dan sebaliknya</li>
      <li>Foto BLANK (open/close) dan DUP ada di folder hole</li></ul></div>
    <div class="card pad"><h3>Recovery &amp; EOH</h3><ul>
      <li>Recovery% = core/run×100; Total Rec = Σcore/total depth</li>
      <li>Depth = Barrel + Pipa − (Stick up + Sisa pipa)</li>
      <li>Recovery &lt;90% wajib recovery test; toleransi 50% hanya silika/boxwork/cavity</li>
      <li>EOH 5–8 m ke bedrock (non-ultramafik 3–5 m)</li>
      <li>Foto core box menutup 0 → EOH, ukuran 5–10 MB</li></ul></div>
  </section>`;
}

function viewSettings() {
  const c = S.config, u = S.update || {};
  let upd = "";
  if (u.status === "available") upd = `<p><strong>Versi ${esc(u.latest)} tersedia.</strong></p><button class="btn primary" data-act="upd-download">Download update</button>`;
  else if (u.status === "downloading" || u.status === "extracting") upd = `<p>Mengunduh… ${u.progress || 0}%</p><div class="progress"><div style="width:${u.progress || 0}%"></div></div>`;
  else if (u.status === "ready") upd = `<p><strong>Update ${esc(u.latest)} siap.</strong> Aplikasi akan tertutup dan terbuka lagi.</p><button class="btn primary" data-act="upd-apply">Restart sekarang</button>`;
  else if (u.status === "uptodate") upd = `<p class="c-ok">Sudah versi terbaru (${esc(u.current)}).</p>`;
  else if (u.status === "error") upd = `<p class="c-err">${esc(u.error)}</p>`;
  else if (u.status === "checking") upd = `<p><span class="spinner"></span> Memeriksa…</p>`;
  return `<section><div class="eyebrow">Pengaturan</div><h1 class="title">Pengaturan</h1></section>
  <section class="card pad"><h2>Update aplikasi</h2><p class="c-muted">Versi terpasang: <strong>${esc(S.version)}</strong>. Update diambil dari GitHub Releases.</p>
    <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:8px"><button class="btn" data-act="upd-check">Cek update sekarang</button>
    <label><input type="checkbox" data-set="auto_check_update" ${c.auto_check_update !== false ? "checked" : ""}> Cek otomatis saat aplikasi dibuka</label></div>
    ${upd}${u.notes ? `<details style="margin-top:10px"><summary>Catatan rilis ${esc(u.latest)}</summary><div>${md(u.notes)}</div></details>` : ""}</section>
  <section class="card pad"><h2>AI Insight (Claude)</h2>
    <form class="form" data-act="save-key"><label><input type="checkbox" data-set="ai_enabled" ${c.ai_enabled !== false ? "checked" : ""}> Aktifkan AI Insight</label>
      <label for="key">API key Claude ${c.api_key_set ? `<span class="chip ok">tersimpan ${esc(c.api_key_hint || "")}</span>` : `<span class="chip warning">belum diatur</span>`}</label>
      <input id="key" name="key" type="password" placeholder="sk-ant-…" autocomplete="off">
      <div style="display:flex;gap:8px"><button class="btn primary" type="submit">Simpan API key</button>${c.api_key_set ? `<button class="btn" type="button" data-act="clear-key">Hapus</button>` : ""}</div>
      <p class="c-muted" style="font-size:13px">API key dibuat di console.anthropic.com (Settings › API Keys) dan disimpan hanya di komputer ini (%APPDATA%\\LogCheck). Yang dikirim ke Claude hanya ringkasan hasil cek, bukan file Excel/foto. Model: Claude Opus 5.5.</p></form></section>`;
}

function render() {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.view === (S.view === "hole" ? "dashboard" : S.view)));
  const views = { dashboard: viewDashboard, hole: viewHole, rules: viewRules, settings: viewSettings };
  $("#app").innerHTML = (views[S.view] || viewDashboard)();
}

/* ------------------------------------------------------------ events */
document.addEventListener("click", async (e) => {
  const el = e.target.closest("[data-view],[data-act],[data-hole],[data-filter]");
  if (!el) return;
  if (el.tagName === "A") e.preventDefault();
  if (el.dataset.view) { S.view = el.dataset.view; render(); window.scrollTo(0, 0); return; }
  if (el.dataset.filter) { S.filter = el.dataset.filter; render(); return; }
  const act = el.dataset.act;
  if (!act && el.dataset.hole) { S.hole = el.dataset.hole; S.view = "hole"; S.filter = "issues"; render(); window.scrollTo(0, 0); return; }
  if (act === "pick") pickFolder();
  else if (act === "reanalyze") analyze(el.dataset.path);
  else if (act === "export") exportReport();
  else if (act === "open") openPath(el.dataset.path);
  else if (act === "ai") askAI(el.dataset.key, el.dataset.hole || null, null);
  else if (act === "upd-check") refreshUpdate("check");
  else if (act === "upd-download") refreshUpdate("download");
  else if (act === "upd-apply") refreshUpdate("apply");
  else if (act === "close-window") window.close();
  else if (act === "clear-key") { S.config = await api("/api/settings", { api_key: "" }); render(); toast("API key dihapus"); }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.matches("tr.click")) { S.hole = e.target.dataset.hole; S.view = "hole"; render(); }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  if (f.dataset.act === "ask") { const q = f.q.value.trim(); if (q) askAI(f.dataset.key, f.dataset.hole || null, q); }
  if (f.dataset.act === "save-key") {
    const k = f.key.value.trim(); if (!k) return toast("Isi API key dulu");
    try { S.config = await api("/api/settings", { api_key: k }); render(); toast("API key disimpan"); } catch (err) { toast(err.message); }
  }
});
document.addEventListener("change", async (e) => {
  const k = e.target.dataset.set;
  if (k) { S.config = await api("/api/settings", { [k]: e.target.checked }); render(); }
  if (e.target.id === "project" && S.result) analyze(S.result.path);
});
$("#pick").addEventListener("click", pickFolder);

/* -------------------------------------------------------------- start */
(async function init() {
  try {
    const st = await api("/api/state");
    S.version = st.version; S.config = st.config; S.result = st.result; S.update = st.update;
    $("#ver").textContent = "v" + st.version;
  } catch (e) { $("#app").innerHTML = `<section class="card empty"><h2>Tidak bisa terhubung</h2><p>${esc(e.message)}</p></section>`; return; }
  const hm = location.hash.match(/^#hole=(.+)$/);
  if (hm && S.result) { S.hole = decodeURIComponent(hm[1]); S.view = "hole"; }
  if (location.hash === "#settings") S.view = "settings";
  render();
  if (S.config.auto_check_update !== false) refreshUpdate("check");
  setInterval(() => api("/api/ping", {}).catch(() => {}), 20000);
  api("/api/ping", {}).catch(() => {});
})();
