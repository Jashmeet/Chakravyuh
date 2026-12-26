const $ = id => document.getElementById(id);
const inr = n => "₹" + Math.round(n).toLocaleString("en-IN");
const time = ts => new Date(ts * 1000).toLocaleTimeString("en-GB", { timeZone: "Asia/Kolkata" });
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let names = {}, page = "live", paused = false;

// redraw only when content changed, so clicks are not lost
function set(id, html) { if ($(id).dataset.h !== html) { $(id).innerHTML = html; $(id).dataset.h = html; } }
const get = async url => (await fetch(url)).json();
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const chips = a => a.signals.map(s => `<span class="chip" title="${names[s]}">${s.replace("_", " ")}</span>`).join("");

async function refresh() {
  if (page === "daily") return daily();
  const d = await get("/api/live");
  names = d.signals;
  for (const k in d.stats) $(k).textContent = d.stats[k].toLocaleString("en-IN");
  if (!paused) feed("stream", d.tx, txRow);
  feed("alerts", d.alerts, alertCard);
  set("reports", d.alerts.map(a => `<tr data-alert="${a.id}"><td>#${a.id}</td><td>${time(a.ts)}</td><td>${esc(a.account)}</td><td>${inr(a.amount)}</td><td>${chips(a)}</td><td>${a.severity}</td><td>${a.score}</td><td>${a.verdict ? (a.verdict === "fraud" ? "✅ Fraud confirmed" : "⚪ False alarm") : `<button data-v="fraud" data-id="${a.id}">Fraud</button> <button data-v="false" data-id="${a.id}">False alarm</button>`}</td></tr>`).join(""));
}

// add only new items on top, so open cards stay open and only new rows animate
function feed(id, items, make) {
  const box = $(id), have = new Set([...box.children].map(c => c.dataset.key));
  const first = !have.size;
  [...items].reverse().forEach(item => {
    if (have.has(String(item.id))) return;
    const el = make(item);
    el.dataset.key = item.id;
    if (!first) el.classList.add("new");
    const keep = box.scrollTop;
    box.prepend(el);
    if (keep > 0) box.scrollTop = keep + el.offsetHeight; // do not move what the user is reading
  });
  while (box.children.length > 80) box.lastElementChild.remove();
}
const el = (tag, cls, html) => Object.assign(document.createElement(tag), { className: cls, innerHTML: html });
const txRow = t => el("div", "tx" + (t.flagged ? " hot" : ""), `<time>${time(t.ts)}</time><span class="who">${esc(t.src)}<i>→</i>${esc(t.dst)}</span><b>${inr(t.amount)}</b>`);
function alertCard(a) {
  const card = el("article", "case " + a.severity, `<button class="sum" aria-expanded="false">
      <span class="sev">${a.severity}</span>
      <span class="main"><strong>${esc(a.account)}</strong><small>${esc(a.src)} → ${esc(a.dst)} · ${time(a.ts)}</small></span>
      <b>${inr(a.amount)}</b><span class="caret">⌄</span></button>
    <div class="why"><h3>Why is this suspected?</h3>
      <ol>${a.reasons.map((r, i) => `<li><em>${esc(names[a.signals[i]])}</em>${esc(r)}</li>`).join("")}</ol>
      <div class="meter"><span>AI score</span><div><i style="width:${a.score}%"></i></div><b>${a.score}/100</b></div>
      <div class="acts"><button data-graph="${a.id}">View money graph</button><button data-v="fraud" data-id="${a.id}">Confirm fraud</button><button data-v="false" data-id="${a.id}">False alarm</button></div>
      <p class="muted">✓ Sent to RBI Inbox (demo)</p>
    </div>`);
  card.querySelector(".sum").onclick = e => e.currentTarget.setAttribute("aria-expanded", card.classList.toggle("open"));
  return card;
}

function bars(id, W, H, labels, series, colors) {
  const max = Math.max(1, ...series.flat()), slot = (W - 20) / labels.length, bw = slot * .7 / series.length;
  $(id).innerHTML = labels.map((l, i) => series.map((s, j) => {
    const h = s[i] / max * (H - 50), x = 10 + i * slot + slot * .15 + j * bw;
    return `<rect x="${x}" y="${H - 25 - h}" width="${bw - 2}" height="${h}" rx="3" fill="${colors[j]}"/>` + (s[i] ? `<text x="${x + bw / 2}" y="${H - 30 - h}" fill="#e8edff" font-size="11" text-anchor="middle">${s[i]}</text>` : "");
  }).join("") + `<text x="${10 + i * slot + slot / 2}" y="${H - 8}" fill="#8490b5" font-size="11" text-anchor="middle">${l}</text>`).join("");
}

async function daily() {
  const day = $("day").value, r = await get("/api/report?day=" + day);
  names = r.signals;
  if (!day) $("day").value = r.day;
  $("csv").href = "/api/report.csv?day=" + r.day;
  [["dTotal", r.total], ["dFlag", r.flagged], ["dFraud", r.fraud], ["dFalse", r.false_alarms]].forEach(([i, v]) => $(i).textContent = v.toLocaleString("en-IN"));
  $("review").textContent = `Analyst review so far: ${r.confirmed} alerts confirmed as fraud, ${r.cleared} marked false alarm.`;
  bars("week", 600, 220, r.days.map(d => d.day.slice(5)), [r.days.map(d => d.flagged), r.days.map(d => d.fraud)], ["#ffb547", "#ff4d6a"]);
  bars("patterns", 600, 220, Object.keys(r.by_signal).map(s => s.replace("_", " ")), [Object.values(r.by_signal)], ["#38e1ff"]);
  bars("hours", 1200, 180, r.hourly.map((_, h) => h), [r.hourly.map(h => h[0]), r.hourly.map(h => h[1])], ["#ff4d6a", "#56618a"]);
  set("list", r.alerts.map(a => `<tr data-alert="${a.id}"><td>${time(a.ts)}</td><td>${esc(a.account)}</td><td>${esc(a.src)} → ${esc(a.dst)}</td><td>${inr(a.amount)}</td><td>${chips(a)}</td><td>${a.truth ? "🔴 Fraud" : "⚪ Genuine"}</td></tr>`).join(""));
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
  $("modal").showModal();
}

document.addEventListener("click", async e => {
  const gb = e.target.closest("[data-graph]"), v = e.target.closest("[data-v]"), row = e.target.closest("[data-alert]"), tab = e.target.closest("[data-page]");
  if (gb) graph(gb.dataset.graph);
  else if (v) {
    await post(`/api/alerts/${v.dataset.id}/verdict`, { verdict: v.dataset.v });
    if (v.closest(".acts")) v.closest(".acts").innerHTML = `<button data-graph="${v.dataset.id}">View money graph</button><span>${v.dataset.v === "fraud" ? "✅ Confirmed as fraud" : "⚪ Marked false alarm"}</span>`;
    refresh();
  }
  else if (row) graph(row.dataset.alert);
  else if (tab) {
    page = tab.dataset.page;
    document.querySelectorAll(".page").forEach(p => p.classList.toggle("on", p.id === page));
    document.querySelectorAll("[data-page]").forEach(b => b.classList.toggle("on", b === tab));
    refresh();
  }
});
$("pay").onsubmit = async e => {
  e.preventDefault();
  const f = new FormData(e.target);
  const res = await post("/api/transactions", { sender: f.get("sender"), receiver: f.get("receiver"), amount: +f.get("amount"), new_account: f.has("new_account") });
  const out = await res.json();
  $("msg").textContent = !res.ok ? "Use letters and numbers only." : out.alerts_raised ? "🚨 Alert raised instantly" : "Payment accepted, no pattern hit";
  refresh();
};
$("inject").onclick = async () => { await post("/api/inject-fraud", {}); $("msg").textContent = "Attack started. Watch the alerts for the next minute."; };
$("pause").onclick = () => { paused = !paused; $("pause").textContent = paused ? "Resume" : "Pause"; };
$("close").onclick = () => $("modal").close();
$("day").onchange = daily;
$("print").onclick = () => print();
(async function loop() { try { if (!document.hidden) await refresh(); } catch { $("msg").textContent = "Server not reachable."; } setTimeout(loop, page === "daily" ? 5000 : 1000); })();
