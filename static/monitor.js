const $ = id => document.getElementById(id);
const inr = n => "₹" + Math.round(n).toLocaleString("en-IN");
const time = ts => new Date(ts * 1000).toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata" });
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const acc = id => id === "ATM" ? "ATM" : `<a class="acc" data-acc="${esc(id)}" tabindex="0">${esc(id)}</a>`;
let names = {}, page = "live", paused = false, region = "", geo = null, state = null, open = "", version = 0;

function set(id, html) { if ($(id).dataset.h !== html) { $(id).innerHTML = html; $(id).dataset.h = html; } }
const get = async url => { const r = await fetch(url); if (!r.ok) throw new Error((await r.json()).detail || r.status); return r.json(); };
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
const chips = a => a.signals.map(s => `<span class="chip" title="${names[s]}">${s.replace("_", " ")}</span>`).join("");
const stateOf = con => geo.districts[geo.cons[con].district].state;
const serverOf = key => !key ? "" : geo.states[key] ? key : geo.districts[key] ? geo.districts[key].state : stateOf(key);

async function refresh() {
  if (page === "daily") return daily();
  if (page === "excel") return;
  geo ||= await get("/api/geo");
  const asked = version, d = await get("/api/state?scope=" + region);
  if (asked !== version) return; // region changed while loading
  state = d; names = d.signals;
  for (const k in d.stats) $(k).textContent = d.stats[k].toLocaleString("en-IN");
  $("online").textContent = `${d.servers.filter(r => r.online).length}/${d.servers.length}`;
  $("msg").dataset.lost && ($("msg").textContent = "", delete $("msg").dataset.lost);
  network(d);
  where(d);
  scope(d);
  if (!paused) feed("stream", d.tx, t => t.uid, txRow);
  feed("alerts", d.alerts, a => a.id, alertCard);
  set("reports", d.alerts.map(a => `<tr data-alert="${a.id}"><td>${a.id}</td><td>${time(a.ts)}</td><td>${acc(a.account)}</td><td>${inr(a.amount)}</td><td>${chips(a)}</td><td>${a.severity}</td><td>${a.score}</td><td>${a.verdict ? (a.verdict === "fraud" ? "✅ Fraud confirmed" : "⚪ False alarm") : `<button data-v="fraud" data-id="${a.id}">Fraud</button> <button data-v="false" data-id="${a.id}">False alarm</button>`}</td></tr>`).join(""));
}

function feed(id, items, key, make) {
  const box = $(id), have = new Set([...box.children].map(c => c.dataset.key)), first = !have.size;
  [...items].reverse().forEach(item => {
    if (have.has(key(item))) return;
    const node = make(item);
    node.dataset.key = key(item);
    if (!first) node.classList.add("new");
    const keep = box.scrollTop;
    box.prepend(node);
    if (keep > 0) box.scrollTop = keep + node.offsetHeight;
  });
  while (box.children.length > 80) box.lastElementChild.remove();
}
const el = (tag, cls, html) => Object.assign(document.createElement(tag), { className: cls, innerHTML: html });
const txRow = t => el("div", "tx" + (t.flagged ? " hot" : ""), `<time>${time(t.ts)}</time>
  <span class="who">${acc(t.src)}<i>→</i>${acc(t.dst)}<small>${esc(t.from_place)} → ${esc(t.to_place)}</small></span><b>${inr(t.amount)}</b>`);
function alertCard(a) {
  const card = el("article", "case " + a.severity, `<button class="sum" aria-expanded="false">
      <span class="sev">${a.severity}</span>
      <span class="main"><strong>${esc(a.account)}</strong><small>${esc(a.place)} · ${time(a.ts)}</small></span>
      <b>${inr(a.amount)}</b><span class="caret">⌄</span></button>
    <div class="why"><h3>Why is this suspected?</h3>
      <ol>${a.reasons.map((r, i) => `<li><em>${esc(names[a.signals[i]])}</em>${esc(r)}</li>`).join("")}</ol>
      <p class="route">${acc(a.src)} → ${acc(a.dst)}</p>
      <div class="meter"><span>AI score</span><div><i style="width:${a.score}%"></i></div><b>${a.score}/100</b></div>
      <div class="acts"><button data-acc="${esc(a.account)}">Full account details</button><button data-graph="${a.id}">Money graph</button><button data-v="fraud" data-id="${a.id}">Confirm fraud</button><button data-v="false" data-id="${a.id}">False alarm</button></div>
      <p class="muted">✓ Sent to RBI Inbox (demo)</p>
    </div>`);
  card.querySelector(".sum").onclick = e => e.currentTarget.setAttribute("aria-expanded", card.classList.toggle("open"));
  return card;
}

// ---------- network of region servers ----------
const wire = $("wire"), g = wire.getContext("2d");
let spots = {}, pulses = [], seen = null;
function network(d) {
  const box = $("net"), W = box.clientWidth, H = box.clientHeight, ratio = devicePixelRatio || 1;
  if (wire.width !== Math.round(W * ratio) || wire.height !== Math.round(H * ratio)) { wire.width = W * ratio; wire.height = H * ratio; }
  if (box.dataset.scope !== d.boxes.map(b => b.id).join()) {
    box.querySelectorAll(".server, .far").forEach(n => n.remove());
    box.dataset.scope = d.boxes.map(b => b.id).join();
    spots = {}; pulses = [];
  }
  const top = Math.ceil(d.boxes.length / 2), narrow = W < 700;
  box.classList.toggle("many", d.boxes.length > 8);
  d.boxes.forEach((r, i) => {
    const upper = i < top, n = upper ? top : d.boxes.length - top, k = upper ? i : i - top;
    const x = (k + .5) / n, y = (upper ? .17 : .83) + (!narrow && n <= 4 && (k === 0 || k === n - 1) ? (upper ? .1 : -.1) : 0) + (n > 4 && k % 2 ? (upper ? .09 : -.09) : 0);
    spots[r.id] = { x, y, online: r.online };
    let b = box.querySelector(`[data-area="${r.id}"]`);
    if (!b) { b = el("button", "server", ""); b.type = "button"; b.dataset.area = r.id; box.append(b); }
    b.style.left = x * 100 + "%"; b.style.top = y * 100 + "%";
    b.classList.toggle("off", !r.online); b.classList.toggle("on", region === r.id);
    const html = `<strong>${esc(r.name)}</strong><small>${r.online ? `${r.tx.toLocaleString("en-IN")} tx · <em>${r.suspected}</em>` : `OFFLINE · ${r.queued} queued`}</small>`;
    if (b.dataset.h !== html) { b.innerHTML = html; b.dataset.h = html; b.title = r.name; }
  });
  const far = [["india", .08, .5, "Rest of India"], ["abroad", .92, .5, "Abroad"]];
  if (region) far.push(["ncr", .25, .5, "Rest of NCR"]);
  for (const [key, x, y, text] of far) {
    spots[key] = { x, y, online: true };
    if (!box.querySelector(`.far.${key}`)) { const f = el("div", "far " + key, text); f.style.left = x * 100 + "%"; f.style.top = y * 100 + "%"; box.append(f); }
  }
  // where a payment starts or ends on this map
  const end = (con, id) => {
    if (!con) return id.startsWith("IN") ? "india" : id.startsWith("GL") ? "abroad" : null;
    const key = !region ? stateOf(con) : geo.states[region] ? geo.cons[con].district : con;
    return spots[key] ? key : "ncr";
  };
  const fresh = seen ? d.flow.filter(t => !seen.has(t.uid)) : [];
  seen = new Set(d.flow.map(t => t.uid));
  fresh.forEach((t, i) => pulses.push({ a: end(t.from_con, t.src), z: end(t.to_con, t.dst), hot: t.flagged, start: performance.now() + i * 120 }));
}
function draw(now) {
  const W = wire.clientWidth, H = wire.clientHeight, ratio = devicePixelRatio || 1;
  g.setTransform(ratio, 0, 0, ratio, 0, 0); g.clearRect(0, 0, W, H);
  const hub = { x: W / 2, y: H / 2 };
  const at = id => spots[id] ? { x: spots[id].x * W, y: spots[id].y * H } : hub;
  for (const id in spots) {
    const p = at(id);
    g.beginPath(); g.moveTo(hub.x, hub.y); g.lineTo(p.x, p.y); g.setLineDash(spots[id].online ? [] : [4, 6]);
    g.strokeStyle = !spots[id].online ? "#ff4d6a88" : region === id ? "#38e1ff99" : "#2a3a6a"; g.stroke(); g.setLineDash([]);
  }
  pulses = pulses.filter(p => now - p.start < 1400);
  for (const p of pulses) {
    const k = (now - p.start) / 1400;
    if (k < 0) continue;
    const point = q => { const from = q < .5 ? at(p.a) : hub, to = q < .5 ? hub : at(p.z), f = q < .5 ? q * 2 : (q - .5) * 2; return { x: from.x + (to.x - from.x) * f, y: from.y + (to.y - from.y) * f }; };
    for (let n = 0; n < 5; n++) {
      if (k - n * .025 < 0) break;
      const s = point(k - n * .025);
      g.globalAlpha = 1 - n * .2; g.fillStyle = p.hot ? "#ff4d6a" : "#38e1ff";
      g.beginPath(); g.arc(s.x, s.y, (p.hot ? 4.5 : 2.6) * (1 - n * .12), 0, 7); g.fill();
    }
    g.globalAlpha = 1;
  }
  requestAnimationFrame(draw);
}
requestAnimationFrame(draw);

// ---------- where the money goes ----------
function where(d) {
  const from = d.name;
  $("flowsum").innerHTML = `<b>${d.sent.toLocaleString("en-IN")}</b> payments sent from ${esc(from)} today`;
  set("flowlist", d.places.map(([p, n]) => `<div><span>${esc(p)}</span><b>${n}</b></div>`).join("") || `<p class="muted">No payments yet.</p>`);
  set("source", d.source ? `<i class="on"></i><span><small>Connected bank server</small>${esc(d.source)}</span>` : `<i></i><span><small>Data source</small>Demo simulator</span>`);
}

// ---------- check an uploaded sheet ----------
let checked = [];
$("file").onchange = async () => {
  const file = $("file").files[0];
  if (!file) return;
  $("upmsg").textContent = `Checking ${file.name}…`;
  try {
    const res = await fetch("/api/upload?name=" + encodeURIComponent(file.name), { method: "POST", body: file });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail);
    checked = out.rows;
    $("uTotal").textContent = out.total; $("uFlag").textContent = out.flagged; $("uRisk").textContent = inr(out.amount_flagged); $("uClean").textContent = out.total - out.flagged;
    $("upmsg").textContent = `${file.name} checked.` + (out.skipped.length ? ` Skipped rows: ${out.skipped.join(", ")}.` : "");
    $("udl").hidden = false;
    $("uresults").innerHTML = `<table><thead><tr><th>Row</th><th>Time</th><th>From → To</th><th>Amount</th><th>Result</th><th>Why</th></tr></thead><tbody>${[...out.rows].sort((a, b) => b.score - a.score || a.row - b.row).map(r => `<tr class="${r.suspicious ? "hot" : ""}"><td>${r.row}</td><td>${esc(r.time)}</td><td>${esc(r.from)} → ${esc(r.to)}</td><td>${inr(r.amount)}</td><td>${r.suspicious ? `<span class="sev ${r.severity}">${r.severity}</span> ${r.score}/100` : "No pattern"}</td><td class="wrap">${r.reasons.map(esc).join("<br>")}</td></tr>`).join("")}</tbody></table>`;
  } catch (e) { $("upmsg").textContent = "Could not check the file: " + e.message; }
  $("file").value = "";
};
$("udl").onclick = () => {
  const cell = v => { v = String(v); if (/^[=+\-@]/.test(v)) v = "'" + v; return `"${v.replace(/"/g, '""')}"`; };
  const lines = [["Row", "Time", "From", "To", "Amount", "Result", "Severity", "AI score", "Why"], ...checked.map(r => [r.row, r.time, r.from, r.to, r.amount, r.suspicious ? "Possible fraud" : "No pattern", r.severity, r.score, r.reasons.join(" | ")])];
  const link = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob(["\ufeff" + lines.map(l => l.map(cell).join(",")).join("\n")], { type: "text/csv" })), download: "checked_payments.csv" });
  link.click();
};

// ---------- region scope and search ----------
function choose(id) {
  region = id; version++;
  $("stream").innerHTML = ""; $("alerts").innerHTML = ""; seen = null;
  refresh();
}
// NCR > state > district > constituency
function scope(d) {
  const path = [["", "Delhi NCR"]];
  if (region) {
    const con = geo.cons[region], did = con ? con.district : geo.districts[region] ? region : null;
    const sid = serverOf(region);
    path.push([sid, geo.states[sid]]);
    if (did) path.push([did, geo.districts[did].name + " district"]);
    if (con) path.push([region, con.name]);
  }
  set("crumbs", path.map(([id, name], i) => i === path.length - 1 ? `<b>${esc(name)}</b>` : `<a data-go="${id}" tabindex="0">${esc(name)}</a>`).join(" › "));
  $("streamTitle").textContent = region ? `From or to ${d.name}` : "All transactions";
  $("suspectTitle").textContent = region ? `Suspected in ${d.name}` : "Suspected transactions";
  const server = d.servers.find(x => x.id === serverOf(region));
  $("power").hidden = !server;
  if (server) { $("power").textContent = server.online ? `⏻ Stop ${server.name} server` : `⏻ Start ${server.name} server`; $("power").className = server.online ? "" : "down"; }
}
let typing;
async function search() {
  const q = $("q").value.trim();
  if (!q) return set("results", "");
  const d = await get("/api/search?q=" + encodeURIComponent(q));
  if (q !== $("q").value.trim()) return;
  set("results", d.areas.map(a => `<button data-go="${a.id}" class="${a.sub ? "sub" : ""}"><strong>${esc(a.name)}</strong><small>${esc(a.kind)}</small></button>`).join("")
    + d.accounts.map(a => `<button data-acc="${esc(a.id)}"><strong>${esc(a.name)}</strong><small>${esc(a.id)} · ${esc(a.place)}</small></button>`).join("")
    || `<p class="muted">Nothing found</p>`);
}
$("q").oninput = () => { clearTimeout(typing); typing = setTimeout(search, 200); };
$("q").onfocus = search;

// ---------- account drawer ----------
async function account(id) {
  open = id;
  const box = $("drawer");
  box.classList.add("on");
  box.innerHTML = `<p class="muted">Loading ${esc(id)}…</p>`;
  try { render(await get("/api/account/" + encodeURIComponent(id))); }
  catch (e) { box.innerHTML = `<button data-shut>✕ Close</button><p>${esc(e.message)}</p>`; }
}
function render(a) {
  if (open !== a.id) return;
  if (a.outside) { $("drawer").innerHTML = `<div class="dh"><div><h2>${esc(a.id)}</h2><p class="muted">${esc(a.outside)}</p></div><button data-shut aria-label="Close">✕</button></div><div class="verdict held">Account outside NCR</div><p class="muted">Full profile is not available: it is not a customer of this network.</p>`; return; }
  names = a.signals;
  const risk = a.alerts.length ? Math.max(...a.alerts.map(x => x.score)) : 0;
  const field = (k, v) => `<div><label>${k}</label><span>${esc(v)}</span></div>`;
  $("drawer").innerHTML = `<div class="dh"><div><h2>${esc(a.name)}</h2><p class="muted">${esc(a.id)} · ${esc(a.branch)}</p></div><button data-shut aria-label="Close">✕</button></div>
    <div class="verdict ${a.held ? "held" : a.alerts.length ? "risk" : "ok"}">${a.held ? "❄ On hold: outgoing payments are blocked" : a.alerts.length ? `${a.alerts.length} alert(s) · highest AI score ${risk}/100` : "No alerts on this account"}</div>
    <div class="grid">${field("Account no.", a.number)}${field("Type", a.type)}${field("Mobile", a.mobile)}${field("KYC", a.kyc)}${field("Opened", a.opened)}${field("Age", a.age_days + " days")}${field("Received today", inr(a.in_today))}${field("Sent today", inr(a.out_today))}</div>
    <button data-hold="${esc(a.id)}" data-on="${!a.held}" class="${a.held ? "" : "attack"}">${a.held ? "Release hold" : "❄ Place hold on account"}</button>
    <h3>Alerts</h3>${a.alerts.map(x => `<div class="mini">${chips(x)}<p>${x.reasons.map(esc).join(" ")}</p><small class="muted">${time(x.ts)} · ${inr(x.amount)}</small></div>`).join("") || `<p class="muted">None</p>`}
    <h3>Transaction history</h3><table>${a.history.slice(0, 40).map(t => `<tr><td>${time(t.ts)}<small class="muted"> ${t.day.slice(5)}</small></td><td>${t.src === a.id ? "to " + acc(t.dst) : "from " + acc(t.src)}</td><td class="${t.src === a.id ? "out" : "in"}">${t.src === a.id ? "−" : "+"}${inr(t.amount)}</td></tr>`).join("")}</table>
    <p class="muted">Synthetic record. This profile has been opened ${a.views} time(s); every view is logged.</p>`;
}

function bars(id, W, H, labels, series, colors) {
  const max = Math.max(1, ...series.flat()), slot = (W - 20) / labels.length, bw = slot * .7 / series.length;
  $(id).innerHTML = labels.map((l, i) => series.map((s, j) => {
    const h = s[i] / max * (H - 50), x = 10 + i * slot + slot * .15 + j * bw;
    return `<rect x="${x}" y="${H - 25 - h}" width="${bw - 2}" height="${h}" rx="3" fill="${colors[j]}"/>` + (s[i] ? `<text x="${x + bw / 2}" y="${H - 30 - h}" fill="#e8edff" font-size="11" text-anchor="middle">${s[i]}</text>` : "");
  }).join("") + `<text x="${10 + i * slot + slot / 2}" y="${H - 8}" fill="#8490b5" font-size="11" text-anchor="middle">${l}</text>`).join("");
}

async function daily() {
  const day = $("day").value, r = await get(`/api/report?day=${day}&scope=${region}`);
  names = r.signals;
  if (!day) $("day").value = r.day;
  $("csv").href = `/api/report.csv?day=${r.day}&scope=${region}`;
  [["dTotal", r.total], ["dFlag", r.flagged], ["dFraud", r.fraud], ["dFalse", r.false_alarms]].forEach(([i, v]) => $(i).textContent = v.toLocaleString("en-IN"));
  $("review").textContent = `Analyst review so far: ${r.confirmed} alerts confirmed as fraud, ${r.cleared} marked false alarm.`;
  bars("week", 600, 220, r.days.map(d => d.day.slice(5)), [r.days.map(d => d.flagged), r.days.map(d => d.fraud)], ["#ffb547", "#ff4d6a"]);
  bars("patterns", 600, 220, Object.keys(r.by_signal).map(s => s.replace("_", " ")), [Object.values(r.by_signal)], ["#38e1ff"]);
  bars("hours", 1200, 180, r.hourly.map((_, h) => h), [r.hourly.map(h => h[0]), r.hourly.map(h => h[1])], ["#ff4d6a", "#56618a"]);
  set("list", r.alerts.map(a => `<tr data-alert="${a.id}"><td>${time(a.ts)}</td><td>${esc(a.account)}</td><td>${acc(a.src)} → ${acc(a.dst)}</td><td>${inr(a.amount)}</td><td>${chips(a)}</td><td>${a.truth === 1 ? "🔴 Fraud" : a.truth === 0 ? "⚪ Genuine" : "Unknown"}</td></tr>`).join(""));
}

async function graph(id) {
  const { alert: a, edges } = await get(`/api/alerts/${id}/graph`);
  // column = steps from the first sender
  const depth = {};
  edges.forEach(e => depth[e.src] ??= 0);
  for (let i = 0; i < 5; i++) edges.forEach(e => { if (e.dst !== "ATM") depth[e.dst] = Math.max(depth[e.dst] ?? 0, Math.min(3, depth[e.src] + 1)); });
  if (edges.some(e => e.dst === "ATM")) depth.ATM = Math.max(...Object.values(depth)) + 1;
  const cols = {}, pos = {}, max = Math.max(1, ...Object.values(depth));
  for (const [n, d] of Object.entries(depth)) (cols[d] ||= []).push(n);
  for (const [d, list] of Object.entries(cols)) list.forEach((n, i) => pos[n] = { x: 45 + d / max * 510, y: (i + 1) / (list.length + 1) * 360 });
  $("graph").innerHTML = edges.map(e => { const p = pos[e.src], q = pos[e.dst]; return `<line x1="${p.x}" y1="${p.y}" x2="${q.x}" y2="${q.y}" stroke="#ff4d6a99" stroke-width="2"><title>${inr(e.amount)}</title></line><text x="${(p.x + q.x) / 2}" y="${(p.y + q.y) / 2 - 3}" fill="#ffb547" font-size="10" text-anchor="middle">${inr(e.amount)}</text>`; }).join("")
    + Object.entries(pos).map(([n, p]) => `<circle cx="${p.x}" cy="${p.y}" r="15" fill="#0b1124" stroke="${n === a.account ? "#ff4d6a" : "#38e1ff"}" stroke-width="${n === a.account ? 5 : 2}"/><text x="${p.x}" y="${p.y + 28}" fill="#e8edff" font-size="11" text-anchor="middle">${esc(n)}</text>`).join("");
  $("gTitle").textContent = `Alert #${a.id}: ${a.account}`;
  $("gWhy").textContent = a.signals.map(s => names[s]).join(" · ");
  if (document.fullscreenElement) await document.exitFullscreen();
  $("modal").showModal();
}

document.addEventListener("click", async e => {
  const t = sel => e.target.closest(sel);
  const who = t("[data-acc]"), gb = t("[data-graph]"), v = t("[data-v]"), row = t("[data-alert]"), tab = t("[data-page]"), srv = t("[data-area]"), go = t("[data-go]"), hb = t("[data-hold]");
  if (!t(".search")) set("results", "");
  if (!t("#flowbar")) $("flowbar").open = false;
  if (who) { set("results", ""); account(who.dataset.acc); }
  else if (t("[data-shut]")) { $("drawer").classList.remove("on"); open = ""; }
  else if (hb) { await post(`/api/account/${hb.dataset.hold}/hold?on=${hb.dataset.on}`); account(hb.dataset.hold); }
  else if (gb) graph(gb.dataset.graph);
  else if (v) {
    await post(`/api/alerts/${v.dataset.id}/verdict`, { verdict: v.dataset.v });
    if (v.closest(".acts")) v.closest(".acts").innerHTML = `<button data-graph="${v.dataset.id}">Money graph</button><span>${v.dataset.v === "fraud" ? "✅ Confirmed as fraud" : "⚪ Marked false alarm"}</span>`;
    refresh();
  }
  else if (go) { set("results", ""); $("q").value = ""; choose(go.dataset.go); }
  else if (srv) choose(srv.dataset.area);
  else if (row) graph(row.dataset.alert);
  else if (tab) {
    page = tab.dataset.page;
    document.querySelectorAll(".page").forEach(p => p.classList.toggle("on", p.id === page));
    document.querySelectorAll("[data-page]").forEach(b => b.classList.toggle("on", b === tab));
    refresh();
  }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape") { $("flowbar").open = false; $("drawer").classList.remove("on"); open = ""; set("results", ""); }
  if (e.key === "/" && document.activeElement.tagName !== "INPUT") { e.preventDefault(); $("q").focus(); }
  if (e.key === "Enter" && e.target.matches("a[data-acc],a[data-go]")) e.target.click();
});
$("power").onclick = async () => { const r = state.servers.find(x => x.id === serverOf(region)); $("power").disabled = true; await post(`/api/nodes/${r.id}/${r.online ? "stop" : "start"}`); setTimeout(() => $("power").disabled = false, 3000); };
$("pause").onclick = () => { paused = !paused; $("pause").textContent = paused ? "Resume" : "Pause"; };
$("close").onclick = () => $("modal").close();
$("day").onchange = daily;
$("print").onclick = () => print();
(async function loop() { try { if (!document.hidden) await refresh(); } catch { $("msg").textContent = "Server not reachable. Is the terminal still running?"; $("msg").dataset.lost = 1; } setTimeout(loop, page === "daily" ? 5000 : 1000); })();
