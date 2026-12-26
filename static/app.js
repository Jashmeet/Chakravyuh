const $ = id => document.getElementById(id);
const inr = n => "₹" + Math.round(n).toLocaleString("en-IN");
const FLIGHT = 1.2;          // sim minutes a transfer stays visible as moving dots
const SEC_PER_MIN = 1.3;     // real seconds per sim minute at 1x
let data, caseId, t = 0, playing = false, freezes = {}, selected = null, rings = [], last = 0, ended = false, pos = {}, busy = false;

async function load(keepTime) {
  const q = Object.entries(freezes).map(([a, m]) => `${a}:${m}`).join(",");
  const res = await fetch(`/api/case/${caseId}?freeze=${encodeURIComponent(q)}`);
  if (!res.ok) throw new Error("API error " + res.status);
  data = await res.json();
  if (!keepTime) { drawRace(); layout(); }
  $("metrics").textContent = `Model test (synthetic data): precision ${data.metrics.precision}, recall ${data.metrics.recall}. Asli bank data par abhi test nahi hua.`;
}

const node = id => data.nodes.find(n => n.id === id);
const label = id => id === "CASH" ? "ATM cash" : id === "V" ? node("V").name : `${node(id).name} (${id})`;

// money each account holds at time `time`
function balances(time) {
  const bal = { V: data.outcome.total };
  for (const e of data.events) if (e.t <= time && !e.blocked) {
    bal[e.from] -= e.amount;
    bal[e.to] = (bal[e.to] || 0) + e.amount;
  }
  return bal;
}
const started = () => playing || t > 0;
const holders = () => { const b = balances(t); return data.nodes.filter(n => n.type === "account" && b[n.id] > 0 && !(n.id in freezes)).map(n => ({ n, amt: b[n.id] })); };

async function reset(id = caseId) {
  caseId = id; t = 0; playing = false; freezes = {}; selected = null; rings = []; ended = false; tick.done.clear();
  $("feed").innerHTML = ""; $("banner").className = "";
  await load();
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("on", b.dataset.id === caseId));
  const sc = cases.find(c => c.id === caseId);
  $("story").textContent = `${sc.story} ${sc.victim} · ${inr(sc.amount)}`;
  $("play").textContent = "▶ Fraud shuru karo";
  showDetail(); panels();
}

async function freeze(ids) {
  if (busy) return;
  busy = true;
  const at = Math.round(t * 100) / 100;
  ids.forEach(id => { if (!(id in freezes)) { freezes[id] = at; rings.push({ id, start: performance.now() }); feed(`❄ ${label(id)} freeze kiya`, "stop"); } });
  ended = false; $("banner").className = "";
  await load(true);
  busy = false;
  showDetail(); panels();
}

function feed(text, cls = "") {
  const li = document.createElement("li");
  li.className = cls;
  li.textContent = `T+${clock(t)}  ${text}`;
  $("feed").prepend(li);
}
const clock = m => `${String(Math.floor(m)).padStart(2, "0")}:${String(Math.floor((m % 1) * 60)).padStart(2, "0")}`;

function panels() {
  const b = balances(t), total = data.outcome.total;
  const lost = b.CASH || 0;
  const inNet = data.nodes.filter(n => n.type === "account").reduce((s, n) => s + (b[n.id] || 0), 0);
  const held = data.nodes.filter(n => n.id in freezes).reduce((s, n) => s + (b[n.id] || 0), 0) + (b.V || 0);
  $("clock").textContent = clock(t);
  $("sTotal").textContent = inr(started() ? total : 0);
  $("sRisk").textContent = inr(inNet - data.nodes.filter(n => n.id in freezes).reduce((s, n) => s + (b[n.id] || 0), 0));
  $("sLost").textContent = inr(lost);
  $("sSaved").textContent = inr(!started() ? 0 : ended ? data.outcome.saved : Object.keys(freezes).length ? held : total - lost);
  $("freezeAll").disabled = !started() || ended || !holders().length;

  // prediction: uses only each account's PAST behaviour, never the scripted future
  const list = holders().map(({ n, amt }) => {
    const arrived = Math.max(...data.events.filter(e => e.to === n.id && e.t <= t && !e.blocked).map(e => e.t));
    return { n, amt, eta: Math.max(0, arrived + n.median_hold - t) };
  }).sort((a, z) => a.eta - z.eta || z.amt - a.amt).slice(0, 3);
  const html = list.map(({ n, amt, eta }) => `<div class="row"><div><b>${n.name}</b> <span class="muted">${n.id}</span><br><span class="muted">${inr(amt)} · ${eta < .5 ? "kabhi bhi nikal sakta hai" : "~" + (eta > 60 ? "1 ghante+" : clock(eta) + " mein aage jayega")}${n.cash_share > .2 ? " · cash risk" : ""}</span></div><button class="freeze" data-freeze="${n.id}">❄</button></div>`).join("")
    || `<p class="muted">${started() ? "Abhi kisi khule account mein paisa nahi." : "Fraud shuru hote hi yahan prediction aayega."}</p>`;
  if ($("predict").dataset.html !== html) { $("predict").innerHTML = html; $("predict").dataset.html = html; }
}

function showDetail() {
  const n = selected && node(selected);
  if (!n || n.type !== "account") { $("detail").innerHTML = `<p class="muted">Graph mein kisi account par click karo.</p>`; return; }
  const color = n.risk > 70 ? "var(--red)" : n.risk > 40 ? "var(--amber)" : "var(--green)";
  $("detail").innerHTML = `<div class="row"><div><b>${n.name}</b><br><span class="muted">${n.id} · ${n.bank}</span></div><div class="big" style="color:${color}">${n.risk}<span class="muted">/100</span></div></div><ul>${n.reasons.map(r => `<li>${r}</li>`).join("")}</ul>${n.id in freezes ? "<b style='color:var(--cyan)'>❄ Frozen</b>" : `<button class="freeze" data-freeze="${n.id}" ${started() ? "" : "disabled"}>❄ Ise freeze karo</button>`}`;
}

// ---------- graph ----------
const cv = $("cv"), g = cv.getContext("2d");
let W = 0, H = 0;
function layout() {
  const r = cv.getBoundingClientRect(), d = devicePixelRatio || 1;
  W = r.width; H = r.height; cv.width = W * d; cv.height = H * d; g.setTransform(d, 0, 0, d, 0, 0);
  if (!data) return;
  const cols = {};
  data.nodes.forEach(n => (cols[n.depth] ||= []).push(n));
  const max = Math.max(...Object.keys(cols)), tall = W < 600; // phones: top to bottom
  for (const [depth, list] of Object.entries(cols)) list.forEach((n, i) => {
    const along = depth / max, across = (i + 1) / (list.length + 1);
    pos[n.id] = tall ? { x: across * W, y: 90 + along * (H - 180) } : { x: 55 + along * (W - 110), y: 30 + across * (H - 60) };
  });
}
addEventListener("resize", layout);

function curve(a, b, p) { // point on the edge's bezier
  const tall = W < 600, c1 = tall ? { x: a.x, y: (a.y + b.y) / 2 } : { x: (a.x + b.x) / 2, y: a.y }, c2 = tall ? { x: b.x, y: c1.y } : { x: c1.x, y: b.y };
  const q = 1 - p, f = k => q * q * q * a[k] + 3 * q * q * p * c1[k] + 3 * q * p * p * c2[k] + p * p * p * b[k];
  return { x: f("x"), y: f("y"), c1, c2 };
}
function dot(x, y, r, color, glow = 14) { g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = color; g.shadowColor = color; g.shadowBlur = glow; g.fill(); g.shadowBlur = 0; }

function draw(now) {
  g.clearRect(0, 0, W, H);
  const b = balances(t);
  for (const e of data.events) {
    const a = pos[e.from], z = pos[e.to], { c1, c2 } = curve(a, z, 0), on = e.t <= t;
    g.beginPath(); g.moveTo(a.x, a.y); g.bezierCurveTo(c1.x, c1.y, c2.x, c2.y, z.x, z.y);
    g.strokeStyle = !on ? "#1a2442" : e.blocked ? "#38e1ff88" : "#ff4d6a77";
    g.lineWidth = on ? 1 + Math.min(4, e.amount / data.outcome.total * 5) : 1;
    g.setLineDash(on && e.blocked ? [5, 6] : []); g.stroke(); g.setLineDash([]);
    const p = (t - e.t) / FLIGHT;
    if (on && !e.blocked && p < 1) for (let k = 0; k < 6; k++) { const q = p - k * .045; if (q > 0) { const s = curve(a, z, q); dot(s.x, s.y, 5 - k * .6, k ? "#ffb547" : "#fff3c4"); } }
  }
  for (const n of data.nodes) {
    const { x, y } = pos[n.id], frozen = n.id in freezes, money = b[n.id] || 0;
    const touched = started() && (n.id === "V" || data.events.some(e => e.to === n.id && e.t <= t && !e.blocked));
    const color = frozen ? "#38e1ff" : n.type === "victim" ? "#3dffa2" : !touched ? "#3a466e" : n.type === "cash" || n.risk > 70 ? "#ff4d6a" : n.risk > 40 ? "#ffb547" : "#3dffa2";
    const r = n.type === "account" ? 17 : 22;
    if (money > 0 && !frozen && n.type === "account") { const w = (now / 900) % 1; g.beginPath(); g.arc(x, y, r + w * 18, 0, 7); g.strokeStyle = `rgba(255,181,71,${1 - w})`; g.lineWidth = 2; g.stroke(); }
    dot(x, y, r, "#0b1124", 0);
    g.beginPath(); g.arc(x, y, r, 0, 7); g.strokeStyle = color; g.lineWidth = selected === n.id ? 5 : 2.5; g.shadowColor = color; g.shadowBlur = touched || frozen ? 20 : 0; g.stroke(); g.shadowBlur = 0;
    g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = color; g.font = "700 12px system-ui";
    g.fillText(frozen ? "❄" : n.id === "V" ? "YOU" : n.id === "CASH" ? "ATM" : n.id, x, y);
    g.fillStyle = "#8490b5"; g.font = "11px system-ui"; g.fillText(n.type === "cash" ? "Cash" : n.name, x, y + r + 12);
    if (started() && money > 0 && n.id !== "V") { g.fillStyle = frozen ? "#38e1ff" : "#e8edff"; g.font = "700 12px system-ui"; g.fillText(inr(money), x, y - r - 10); }
  }
  rings = rings.filter(k => now - k.start < 800);
  for (const k of rings) { const p = (now - k.start) / 800, { x, y } = pos[k.id]; g.beginPath(); g.arc(x, y, 17 + p * 70, 0, 7); g.strokeStyle = `rgba(56,225,255,${1 - p})`; g.lineWidth = 4; g.stroke(); }
}

function tick(now) {
  const dt = Math.min(.1, (now - (last || now)) / 1000); last = now;
  if (playing && data) {
    t = Math.min(data.end, t + dt * $("speed").value / SEC_PER_MIN);
    const due = data.events.filter(e => e.t <= t);
    for (const e of due) {
      const key = `${e.t}-${e.from}-${e.to}`;
      if (tick.done.has(key)) continue;
      tick.done.add(key);
      feed(e.blocked ? `🛡 ${inr(e.amount)} roka: ${label(e.from)} → ${label(e.to)}` : `${inr(e.amount)}  ${label(e.from)} → ${label(e.to)}`, e.blocked ? "stop" : e.to === "CASH" ? "cash" : "");
    }
    if (t >= data.end) finish();
    panels();
  }
  if (data) draw(now);
  requestAnimationFrame(tick);
}
tick.done = new Set();

function finish() {
  playing = false; ended = true;
  const { saved, total } = data.outcome, el = $("banner");
  const acted = Object.keys(freezes).length > 0;
  el.textContent = acted && saved ? `🛡 ${inr(saved)} bacha liye (${Math.round(saved / total * 100)}%)` : `💸 ${inr(total - saved)} cash nikal gaya. Reset karke jaldi freeze karo!`;
  el.className = "show " + (acted && saved ? "good" : "bad");
  $("play").textContent = "▶ Dobara chalao";
}

function drawRace() {
  const c = data.race, max = data.outcome.total, x = m => 62 + m / (c.length - 1) * 620, y = v => 135 - v / max * 120;
  const line = c.map((p, i) => `${i ? "H" + x(p.minute) + "V" : "M" + x(0) + " "}${y(p.saved)}`).join("");
  $("race").innerHTML = `<defs><linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#3dffa2" stop-opacity=".45"/><stop offset="1" stop-color="#3dffa2" stop-opacity="0"/></linearGradient></defs>
  <path d="${line}V135H62Z" fill="url(#f)"/><path d="${line}" fill="none" stroke="#3dffa2" stroke-width="2.5"/><path d="M62 135H682" stroke="#1f2a4a"/>
  <g fill="#8490b5" font-size="11">${[0, 5, 10, 15, 20, 25, 30, 35].map(m => `<text x="${x(m)}" y="152" text-anchor="middle">${m}m</text>`).join("")}<text x="56" y="19" text-anchor="end">${inr(max)}</text><text x="56" y="139" text-anchor="end">₹0</text></g>`;
}

// ---------- events ----------
$("play").onclick = async () => { if (ended) await reset(); playing = !playing; $("play").textContent = playing ? "⏸ Pause" : "▶ Chalao"; panels(); showDetail(); };
$("reset").onclick = () => reset();
$("freezeAll").onclick = () => freeze(data.nodes.filter(n => n.type === "account" && data.events.some(e => e.to === n.id && e.t <= t && !e.blocked)).map(n => n.id));
document.addEventListener("pointerdown", e => { const b = e.target.closest("[data-freeze]"); if (b && !b.disabled) freeze([b.dataset.freeze]); });
cv.onclick = e => {
  const r = cv.getBoundingClientRect();
  const hit = data.nodes.find(n => Math.hypot(pos[n.id].x - (e.clientX - r.left), pos[n.id].y - (e.clientY - r.top)) < 26);
  selected = hit ? hit.id : null; showDetail();
};
$("report").onclick = () => {
  const trail = data.events.filter(e => e.t <= t && !e.blocked).map(e => `- T+${clock(e.t)}: ${inr(e.amount)}, ${label(e.from)} -> ${label(e.to)}`);
  const sc = cases.find(c => c.id === caseId);
  $("draft").value = `Vishay: Online financial fraud ki shikayat (${sc.title})

Main, ${sc.victim}, batana chahta/chahti hoon ki mere saath ${inr(sc.amount)} ki thagi hui hai.
Kya hua: ${sc.story}

Money trail (SIMULATION):
${trail.join("\n") || "- Abhi koi transaction nahi (pehle fraud chalao)"}

Kripya sambandhit accounts par turant rok lagayein aur meri raqam wapas dilane mein madad karein.

Transaction ID (UTR): ________
Tareekh aur samay: ________
Mobile number: ________`;
  $("modal").showModal();
};
$("copy").onclick = () => navigator.clipboard.writeText($("draft").value).then(() => $("copy").textContent = "Copied ✓");
$("close").onclick = () => { $("modal").close(); $("copy").textContent = "Copy"; };

let cases = [];
(async () => {
  cases = await (await fetch("/api/scenarios")).json();
  $("cases").innerHTML = cases.map(c => `<button data-id="${c.id}">${c.title}</button>`).join("");
  $("cases").onclick = e => e.target.dataset.id && reset(e.target.dataset.id);
  await reset(cases[0].id);
  requestAnimationFrame(tick);
})().catch(err => $("story").textContent = "Server se data nahi aaya: " + err.message);
