"use strict";
/* Panneau de statistiques. Python envoie tout l'historique (window.rlStats) ; les filtres se font ici. */

const PERIODS = [[7, "7 j"], [30, "30 j"], [90, "90 j"], [0, "Tout"]];
const DIVISION_STARTS = [0, 0.16, 0.43, 0.72], DIVISIONS = ["I", "II", "III", "IV"];
const DAY = 86400;
let S = null;                       // données reçues
// Fonctions ajoutées dans web/extras/ (une par fichier) : chacune s'inscrit ici et se redessine avec la page.
const RL_EXTRAS = [];
function rlExtra(draw) { RL_EXTRAS.push(draw); if (S) draw(); }
const ui = { mode: null, period: 30, day: null, open: new Set(), clean: false };  // open : parties dépliées du jour ; clean : sans les parties perturbées

const pad2 = (n) => String(n).padStart(2, "0");
const keyOf = (date) => `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
const dateOf = (key) => { const [y, m, d] = key.split("-").map(Number); return new Date(y, m - 1, d); };
const dayLabel = (key, opts = { day: "numeric", month: "short" }) => dateOf(key).toLocaleDateString("fr-FR", opts).replace(".", "");
const longDay = (key) => { const s = dateOf(key).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }); return s[0].toUpperCase() + s.slice(1); };
const hhmm = (ts) => { const d = new Date(ts * 1000); return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`; };
const plural = (n, one, many) => `${n} ${n > 1 ? many : one}`;
const duration = (sec) => { const m = Math.round(sec / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${pad2(m % 60)}`; };
const mmrText = (v, approx) => v == null ? "—" : `${approx ? '<span class="approx">≈</span>' : ""}${fmt(v)}`;
const rankText = (r) => r ? `${esc(r.name)}${r.division ? " · div " + r.division : ""}` : "";
const one = (n) => n == null ? "—" : n.toLocaleString("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const record = (t) => `<span class="w">${t.w}V</span>-<span class="l">${t.l}D</span>`;
function ago(ts) {
  const d = Math.round((dateOf(keyOf(new Date())) - dateOf(keyOf(new Date(ts * 1000)))) / (DAY * 1000));
  return d <= 0 ? "aujourd'hui" : d === 1 ? "hier" : d < 60 ? `il y a ${d} j` : `il y a ${Math.round(d / 30)} mois`;
}

let MATCHES = new Map();  // id -> partie
let PEOPLE = new Map();   // id joueur -> { id, name, names, platform, seen: [{ m, r }] }, du plus ancien au plus récent
function indexData() {
  MATCHES = new Map(S.matches.map((m) => [m.id, m]));
  markSessions(S.matches);  // rang de chaque partie dans sa session, tous modes confondus
  PEOPLE = new Map();
  for (const m of S.matches) for (const r of (m.ps || [])) {
    if (!r[0]) continue;  // bot
    let p = PEOPLE.get(r[0]);
    if (!p) PEOPLE.set(r[0], p = { id: r[0], platform: r[0].split(":")[0], names: [], seen: [] });
    p.name = r[1];
    if (!p.names.includes(r[1])) p.names.push(r[1]);
    p.seen.push({ m, r });
  }
}

function modeById(id) { return S.modes.find((m) => m.id === id) || null; }
/* Mode dont on montre le MMR : celui choisi, sinon le mode classé le plus joué. */
function mmrMode() {
  if (ui.mode != null) return modeById(ui.mode);
  return S.modes.find((m) => m.ranked) || S.modes[0] || null;
}
function periodStart() {
  if (!ui.period) return -Infinity;
  const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ui.period + 1);
  return d.getTime() / 1000;
}
const inMode = (m) => ui.mode == null || m.pl === ui.mode;
function inPeriod() { const t0 = periodStart(); return S.matches.filter((m) => inMode(m) && m.at >= t0); }
function filtered() { return inPeriod().filter((m) => !ui.clean || !isLaggy(m)); }

/* --------------------------------------------------------------------------- en-tête, filtres -- */
function renderFilters() {
  const modes = [[null, "Tous"], ...S.modes.map((m) => [m.id, m.name])];
  $("modes").innerHTML = modes.map(([id, name]) => `<button data-mode="${id}" class="${ui.mode === id ? "on" : ""}">${esc(name)}</button>`).join("");
  $("periods").innerHTML = PERIODS.map(([d, n]) => `<button data-period="${d}" class="${ui.period === d ? "on" : ""}">${n}</button>`).join("");
  $("lagf").innerHTML = [[0, "Toutes les parties"], [1, "Sans lag"]].map(([v, n]) =>
    `<button data-clean="${v}" class="${+ui.clean === v ? "on" : ""}"${v ? ' title="Écarte les parties perturbées : figeages, coupure, réseau instable ou ping élevé"' : ""}>${n}</button>`).join("");
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-mode],[data-period],[data-clean],[data-day],[data-player],[data-match],[data-expand]");
  if (!b) return;
  if (b.dataset.expand !== undefined) { const id = Number(b.dataset.expand); ui.open.has(id) ? ui.open.delete(id) : ui.open.add(id); renderDay(); return; }
  if (b.dataset.player !== undefined) { openSheet("player", b.dataset.player); return; }
  if (b.dataset.match !== undefined) { openSheet("match", Number(b.dataset.match)); return; }
  if ($("sheet").open) $("sheet").close();
  if (b.dataset.mode !== undefined) { ui.mode = b.dataset.mode === "null" ? null : Number(b.dataset.mode); ui.day = null; }
  if (b.dataset.period !== undefined) ui.period = Number(b.dataset.period);
  if (b.dataset.clean !== undefined) ui.clean = b.dataset.clean === "1";
  if (b.dataset.day !== undefined) {
    if (ui.day !== b.dataset.day) ui.open.clear();
    ui.day = b.dataset.day; renderHeat(); renderDay(); $("day-card").scrollIntoView({ behavior: "smooth", block: "nearest" }); return;
  }
  render();
});

/* ------------------------------------------------------------------------------- chiffres clés -- */
function mmrDelta(pts, t0) {
  if (!pts.length) return null;
  const before = pts.filter((p) => p[0] < t0);
  const base = before.length ? before[before.length - 1] : pts[0];
  return pts[pts.length - 1][1] - base[1];
}
function renderKpis() {
  const F = filtered(), mm = mmrMode();
  const wins = F.filter((m) => m.res === "W").length, losses = F.filter(isLoss).length;
  const days = new Set(F.map((m) => m.d)).size;
  const ranked = F.filter((m) => m.ranked).length;
  // Période précédente de même durée, pour comparer le volume de jeu
  let cmp = "";
  if (ui.period) {
    const t0 = periodStart(), prev = S.matches.filter((m) => inMode(m) && m.at >= t0 - ui.period * DAY && m.at < t0 && (!ui.clean || !isLaggy(m))).length;
    if (prev) { const pct = Math.round((F.length - prev) / prev * 100); cmp = `<span class="${pct > 0 ? "up" : pct < 0 ? "down" : ""}">${pct > 0 ? "+" : ""}${pct} %</span> vs ${ui.period} j d'avant`; }
    else cmp = F.length ? "rien la période d'avant" : "";
  }
  const pct = wins + losses ? Math.round(wins / (wins + losses) * 100) : null;
  const pts = mm ? (S.points[mm.id] || []) : [];
  const d = mmrDelta(pts, periodStart());
  const tag = ui.mode == null && mm ? ` <span class="faint">· ${esc(mm.name)}</span>` : "";
  const cur = mm && mm.current, pk = mm && mm.peak;
  $("kpis").innerHTML = `
    <article class="card kpi"><span class="lbl">Parties</span><span class="val">${fmt(F.length)}</span>
      <span class="sub">${ui.mode == null ? `dont ${fmt(ranked)} classées · ` : ""}${plural(days, "jour joué", "jours joués")}</span><span class="sub">${cmp}</span></article>
    <article class="card kpi"><span class="lbl">Bilan</span><span class="val"><span class="w">${wins}V</span><small>·</small><span class="l">${losses}D</span></span>
      <span class="sub">${pct == null ? "aucune partie" : `${pct} % de victoires`}</span>${pct == null ? "" : `<div class="bar"><i style="width:${pct}%"></i></div>`}</article>
    <article class="card kpi"><span class="lbl">MMR actuel${tag}</span><span class="val">${cur ? badge(mm.rank, 30) : ""}${mmrText(cur && cur.mmr, cur && cur.approx)}</span>
      <span class="sub">${cur ? rankText(mm.rank) || "pas de rang pour ce mode" : "pas encore de relevé"}</span></article>
    <article class="card kpi"><span class="lbl">Peak${tag}</span><span class="val">${pk ? badge(mm.peak_rank, 30) : ""}${mmrText(pk && pk.mmr, pk && pk.approx)}</span>
      <span class="sub">${pk ? `le ${dayLabel(keyOf(new Date(pk.at * 1000)), { day: "numeric", month: "long" })}${mm.peak_rank ? " · " + rankText(mm.peak_rank) : ""}` : "pas encore de relevé"}</span></article>
    <article class="card kpi"><span class="lbl">MMR sur la période${tag}</span><span class="val ${d > 0 ? "up" : d < 0 ? "down" : ""}">${d == null ? "—" : sign(d)}</span>
      <span class="sub">${d == null ? "pas de relevé" : ui.period ? `sur ${ui.period} jours` : "depuis le premier relevé"}</span></article>`;
}

/* Prochain rang au rythme des 30 derniers jours (statscore.js rankForecast) ; mode classé seulement */
function renderForecast() {
  const mm = mmrMode(), box = $("forecast");
  const f = mm && mm.thresholds ? rankForecast(S.points[mm.id] || [], mm.thresholds, Date.now() / 1000) : null;
  box.hidden = !f;
  if (!f) return;
  if (f.top) { box.innerHTML = "Tu es au rang le plus haut du barème."; return; }
  const head = `Prochain rang : <b>${esc(f.next)}</b> dans ${plural(f.gap, "point", "points")} de MMR.`;
  const pace = f.perGame != null ? `${f.perGame > 0 ? "+" : "−"}${one(Math.abs(f.perGame))} MMR par partie, ${one(f.perDay)} partie${f.perDay >= 2 ? "s" : ""} par jour` : "";
  const tail = {
    peu: ` Trop peu de parties classées ces ${FORECAST_DAYS} derniers jours (${f.games}) pour estimer une date.`,
    stable: ` Ta tendance sur ${FORECAST_DAYS} jours est stable (${pace}) : pas de date à annoncer.`,
    baisse: ` Ta tendance sur ${FORECAST_DAYS} jours est en baisse (${pace}) : pas de date à annoncer.`,
    loin: ` Au rythme des ${FORECAST_DAYS} derniers jours (${pace}), il faudrait plus d'un an.`,
  }[f.reason];
  box.innerHTML = head + (tail || ` Environ <b>${plural(f.gamesLeft, "partie", "parties")}</b> au rythme des ${FORECAST_DAYS} derniers jours (${pace}) : vers le <b>${dayLabel(keyOf(new Date(f.eta * 1000)), { day: "numeric", month: "long" })}</b>.`)
    + ` <span class="faint">Estimation : les seuils de rang sont communautaires.</span>`;
}

/* ------------------------------------------------------------------------------ courbe de MMR -- */
function renderCurve() {
  const mm = mmrMode(), box = $("curve");
  $("curve-title").textContent = mm ? `Évolution du MMR · ${mm.name}` : "Évolution du MMR";
  const all = mm ? (S.points[mm.id] || []) : [];
  const t0 = periodStart();
  const before = all.filter((p) => p[0] < t0);
  const pts = [...(before.length ? [before[before.length - 1]] : []), ...all.filter((p) => p[0] >= t0)];
  $("curve-sub").textContent = pts.length ? plural(pts.length, "relevé", "relevés") : "";
  if (pts.length < 2) { box.innerHTML = `<div class="empty">Pas assez de relevés de MMR pour ce mode et cette période.</div>`; return; }

  const W = Math.max(280, box.clientWidth), H = box.clientHeight, L = 46, R = 14, T = 14, B = 26;
  const vals = pts.map((p) => p[1]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const padY = Math.max(15, (hi - lo) * 0.12); lo -= padY; hi += padY;
  const x = (i) => L + (pts.length === 1 ? 0 : i / (pts.length - 1) * (W - L - R));
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  let svg = "";
  // Seuils de rang visibles
  for (const t of (mm.thresholds || [])) {
    if (t.mmr <= lo || t.mmr >= hi) continue;
    const yy = y(t.mmr).toFixed(1);
    svg += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" stroke="${FAMILY_COLOR(t.family)}" stroke-opacity=".45" stroke-dasharray="3 4"/>
      <text x="${L + 6}" y="${+yy - 5}" fill="${FAMILY_COLOR(t.family)}" font-size="11" font-weight="600">${esc(t.name)} · ${t.mmr}</text>`;
  }
  // Graduations verticales (MMR)
  for (let k = 0; k <= 3; k++) {
    const v = lo + (hi - lo) * k / 3, yy = y(v).toFixed(1);
    svg += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" stroke="rgba(255,255,255,.05)"/><text x="${L - 8}" y="${+yy + 4}" text-anchor="end" fill="var(--faint)" font-size="11" class="num">${fmt(v)}</text>`;
  }
  // Changements de jour
  let lastDay = "", lastX = -99;
  pts.forEach((p, i) => {
    const k = keyOf(new Date(p[0] * 1000));
    if (k !== lastDay) {
      const xx = x(i);
      if (i > 0) svg += `<line x1="${xx.toFixed(1)}" x2="${xx.toFixed(1)}" y1="${T}" y2="${H - B}" stroke="rgba(255,255,255,.05)"/>`;
      if (xx - lastX > 46) { svg += `<text x="${xx.toFixed(1)}" y="${H - 8}" fill="var(--faint)" font-size="11" text-anchor="${i ? "middle" : "start"}">${dayLabel(k)}</text>`; lastX = xx; }
      lastDay = k;
    }
  });
  // Tracé : plein entre deux valeurs réelles, pointillé quand une extrémité est saisie à la main
  let area = `M${x(0)} ${H - B}`;
  pts.forEach((p, i) => { area += ` L${x(i).toFixed(1)} ${y(p[1]).toFixed(1)}`; });
  area += ` L${x(pts.length - 1)} ${H - B} Z`;
  svg += `<defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".22"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs><path d="${area}" fill="url(#fill)"/>`;
  for (let i = 1; i < pts.length; i++) {
    const dash = pts[i][2] || pts[i - 1][2];
    svg += `<line x1="${x(i - 1).toFixed(1)}" y1="${y(pts[i - 1][1]).toFixed(1)}" x2="${x(i).toFixed(1)}" y2="${y(pts[i][1]).toFixed(1)}" stroke="var(--accent)" stroke-width="2.2" stroke-linecap="round"${dash ? ' stroke-dasharray="4 4"' : ""}/>`;
  }
  pts.forEach((p, i) => { if (p[2]) svg += `<circle cx="${x(i).toFixed(1)}" cy="${y(p[1]).toFixed(1)}" r="3.2" fill="var(--bg)" stroke="var(--accent)" stroke-width="1.6"/>`; });
  // Plus haut point affiché
  const top = vals.indexOf(Math.max(...vals)), isPeak = mm.peak && Math.max(...vals) >= mm.peak.mmr;
  svg += `<circle cx="${x(top).toFixed(1)}" cy="${y(vals[top]).toFixed(1)}" r="4.5" fill="#ffd166"/>
    <text x="${x(top).toFixed(1)}" y="${(y(vals[top]) - 10).toFixed(1)}" text-anchor="middle" fill="#ffd166" font-size="11" font-weight="700">${isPeak ? "Peak" : "Max"} ${pts[top][2] ? "≈" : ""}${fmt(vals[top])}</text>`;
  const last = pts.length - 1;
  svg += `<circle cx="${x(last).toFixed(1)}" cy="${y(vals[last]).toFixed(1)}" r="4" fill="var(--accent)"/>`;
  svg += `<line id="cursor" y1="${T}" y2="${H - B}" stroke="rgba(255,255,255,.25)" visibility="hidden"/><circle id="dot" r="4.5" fill="#fff" visibility="hidden"/>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${svg}</svg><div class="tip"></div>`;
  const el = box.querySelector("svg"), tip = box.querySelector(".tip"), cur = box.querySelector("#cursor"), dot = box.querySelector("#dot");
  el.onmousemove = (e) => {
    const r = el.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * W;
    const i = Math.max(0, Math.min(last, Math.round((px - L) / (W - L - R) * last)));
    const p = pts[i], xx = x(i), yy = y(p[1]);
    cur.setAttribute("x1", xx); cur.setAttribute("x2", xx); cur.setAttribute("visibility", "visible");
    dot.setAttribute("cx", xx); dot.setAttribute("cy", yy); dot.setAttribute("visibility", "visible");
    const delta = i ? p[1] - pts[i - 1][1] : null;
    tip.innerHTML = `<b class="num">${p[2] ? "≈" : ""}${fmt(p[1])}</b>${delta ? ` <span class="${delta > 0 ? "up" : "down"}">${sign(delta)}</span>` : ""}<br><span class="muted">${dayLabel(keyOf(new Date(p[0] * 1000)))} · ${hhmm(p[0])}${p[2] ? " · saisi à la main" : ""}</span>`;
    tip.style.display = "block"; tip.style.left = `${xx / W * r.width}px`; tip.style.top = `${yy / H * r.height}px`;
  };
  el.onmouseleave = () => { tip.style.display = "none"; cur.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); };
}

/* ------------------------------------------------------------------- jours joués, à la GitHub -- */
function dayTable() {
  const by = new Map();
  for (const m of S.matches) {
    if (!inMode(m)) continue;
    const e = by.get(m.d) || { games: 0, wins: 0, losses: 0, delta: 0, hasDelta: false };
    e.games++; if (m.res === "W") e.wins++; if (isLoss(m)) e.losses++;
    if (m.ranked && m.before != null && m.after != null) { e.delta += m.after - m.before; e.hasDelta = true; }
    by.set(m.d, e);
  }
  return by;
}
function lastDays(n) {
  const out = [], d = new Date(); d.setHours(0, 0, 0, 0);
  for (let i = n - 1; i >= 0; i--) { const x = new Date(d); x.setDate(d.getDate() - i); out.push(keyOf(x)); }
  return out;
}
function renderHeat() {
  const by = dayTable(), today = keyOf(new Date());
  const first = new Date(); first.setHours(0, 0, 0, 0); first.setDate(first.getDate() - 364);
  first.setDate(first.getDate() - ((first.getDay() + 6) % 7));  // commence un lundi
  const keys = []; for (const d = new Date(first); keyOf(d) <= today; d.setDate(d.getDate() + 1)) keys.push(keyOf(d));
  const peak = Math.max(1, ...keys.map((k) => (by.get(k) || {}).games || 0));
  const cols = Math.ceil(keys.length / 7);
  // Cases aussi grandes que la largeur le permet (défilement horizontal en dessous de 10 px)
  const cell = Math.max(10, Math.min(16, Math.floor(($("heat").clientWidth - 34) / cols) - 3));
  $("heat").style.setProperty("--cell", `${cell}px`);
  let cells = "", months = "", lastMonth = -1;
  keys.forEach((k, i) => {
    const col = Math.floor(i / 7) + 1, row = (i % 7) + 1, date = dateOf(k), e = by.get(k);
    if (date.getMonth() !== lastMonth && row === 1) { months += `<span style="grid-column:${col}">${date.toLocaleDateString("fr-FR", { month: "short" }).replace(".", "")}</span>`; lastMonth = date.getMonth(); }
    const lvl = e ? Math.max(1, Math.ceil(e.games / peak * 4)) : 0;
    const tip = `${dayLabel(k, { weekday: "short", day: "numeric", month: "short" })} · ${e ? `${plural(e.games, "partie", "parties")} · ${e.wins}V ${e.losses}D${e.hasDelta && e.delta ? ` · ${sign(e.delta)} MMR` : ""}` : "aucune partie"}`;
    cells += `<button data-day="${k}" data-l="${lvl}" class="${k === ui.day ? "sel" : ""}${k === today ? " today" : ""}" title="${esc(tip)}" aria-label="${esc(tip)}" style="grid-column:${col};grid-row:${row}"${k > today ? " disabled" : ""}></button>`;
  });
  $("heat").innerHTML = `<div class="heat-wrap"><div class="heat-days"><b></b>${["Lun", "", "Mer", "", "Ven", "", "Dim"].map((d) => `<b>${d}</b>`).join("")}</div>
    <div><div class="heat-months" style="grid-template-columns:repeat(${cols},var(--cell))">${months}</div><div class="heat" style="grid-template-columns:repeat(${cols},var(--cell))">${cells}</div></div></div>
    <div class="heat-legend">Moins <i style="background:var(--heat-0)"></i><i style="background:var(--heat-1)"></i><i style="background:var(--heat-2)"></i><i style="background:var(--heat-3)"></i><i style="background:var(--heat-4)"></i> Plus</div>`;
  const wrap = $("heat").querySelector(".heat-wrap");
  wrap.scrollLeft = wrap.scrollWidth;  // si ça déborde, on montre d'abord les jours récents
  const year = lastDays(365).filter((k) => by.has(k));
  $("heat-sub").textContent = `${plural(year.length, "jour joué", "jours joués")} sur 365 · clique un jour pour son détail`;
}
function renderStreaks() {
  const by = dayTable(), days = lastDays(365), today = days[days.length - 1];
  let best = 0, bestEnd = null, run = 0;
  days.forEach((k) => { run = by.has(k) ? run + 1 : 0; if (run > best) { best = run; bestEnd = k; } });
  // Série en cours : aujourd'hui compte, ou hier si tu n'as pas encore joué aujourd'hui
  let cur = 0, i = days.length - 1;
  if (!by.has(today)) i--;
  while (i >= 0 && by.has(days[i])) { cur++; i--; }
  const curStart = cur ? days[i + 1] : null;
  const bestStart = best ? days[days.indexOf(bestEnd) - best + 1] : null;
  // Victoires d'affilée (les abandons cassent la série)
  const ms = S.matches.filter(inMode);
  let wBest = 0, w = 0; for (const m of ms) { w = m.res === "W" ? w + 1 : 0; wBest = Math.max(wBest, w); }
  let now = 0, kind = null; for (let j = ms.length - 1; j >= 0; j--) { const r = ms[j].res === "W" ? "W" : "L"; if (kind && r !== kind) break; kind = r; now++; }
  const span = (a, b) => a === b ? `le ${dayLabel(a)}` : `du ${dayLabel(a)} au ${dayLabel(b)}`;
  $("streaks").innerHTML = `
    <div class="tile"><strong>${plural(cur, "jour", "jours")}</strong><span>série en cours</span><small>${cur ? `depuis le ${dayLabel(curStart)}${by.has(today) ? "" : " · pas encore joué aujourd'hui"}` : "pas joué hier ni aujourd'hui"}</small></div>
    <div class="tile"><strong>${plural(best, "jour", "jours")}</strong><span>meilleure série sur 365 jours</span><small>${best ? span(bestStart, bestEnd) : "aucun jour joué"}</small></div>
    <div class="tile"><strong>${wBest}</strong><span>victoires d'affilée au mieux</span><small>tout l'historique${ui.mode == null ? ", tous modes" : ""}</small></div>
    <div class="tile"><strong class="${kind === "W" ? "w" : kind ? "l" : ""}">${now ? `${now}${kind === "W" ? "V" : "D"}` : "—"}</strong><span>série actuelle</span><small>${now ? (kind === "W" ? "victoires de suite" : "défaites de suite") : "aucune partie"}</small></div>`;
}

/* ------------------------------------------------------------------------- habitudes, par mode -- */
function renderPatterns() {
  const F = filtered();
  $("pat-sub").textContent = ui.period ? `${ui.period} derniers jours` : "tout l'historique";
  if (!F.length) { $("patterns").innerHTML = `<div class="empty">Aucune partie sur cette période.</div>`; return; }
  const hours = new Array(24).fill(0); F.forEach((m) => hours[new Date((m.start || m.at) * 1000).getHours()]++);
  const usual = hours.indexOf(Math.max(...hours));
  const days = new Map(); F.forEach((m) => days.set(m.d, (days.get(m.d) || 0) + 1));
  // Session : parties séparées de moins de 45 min
  let best = null, s = null;
  for (const m of F) {
    const start = m.start || m.at;
    if (!s || start - s.end > 45 * 60) s = { start, end: m.at, n: 0 };
    s.end = m.at; s.n++;
    if (!best || s.n > best.n || (s.n === best.n && s.end - s.start > best.end - best.start)) best = { ...s };
  }
  const deltas = new Map();
  F.forEach((m) => { if (m.ranked && m.before != null && m.after != null) deltas.set(m.d, (deltas.get(m.d) || 0) + m.after - m.before); });
  let bestDay = null; deltas.forEach((v, k) => { if (!bestDay || v > bestDay[1]) bestDay = [k, v]; });
  const total = F.reduce((t, m) => t + Math.max(0, m.at - (m.start || m.at)), 0);
  const ot = F.filter((m) => m.ot), otW = ot.filter((m) => m.res === "W").length;
  $("patterns").innerHTML = `
    <div class="tile"><strong>${pad2(usual)} h</strong><span>heure habituelle</span><small>${plural(hours[usual], "partie lancée", "parties lancées")} dans ce créneau</small></div>
    <div class="tile"><strong>${(F.length / days.size).toLocaleString("fr-FR", { maximumFractionDigits: 1 })}</strong><span>parties par jour joué</span><small>${plural(days.size, "jour", "jours")} avec au moins une partie</small></div>
    <div class="tile" data-day="${keyOf(new Date(best.start * 1000))}"><strong>${plural(best.n, "partie", "parties")}</strong><span>plus longue session</span><small>${duration(best.end - best.start)} · ${dayLabel(keyOf(new Date(best.start * 1000)))}</small></div>
    <div class="tile"${bestDay ? ` data-day="${bestDay[0]}"` : ""}><strong class="${bestDay && bestDay[1] > 0 ? "up" : ""}">${bestDay ? `${sign(bestDay[1])}` : "—"}</strong><span>meilleur jour en MMR classé</span><small>${bestDay ? longDay(bestDay[0]) : "aucune partie classée"}</small></div>
    <div class="tile"><strong>${duration(total)}</strong><span>temps en partie</span><small>du coup d'envoi à la fin du match</small></div>
    <div class="tile"><strong>${ot.length ? `${otW}V · ${ot.length - otW}D` : "—"}</strong><span>en prolongation</span><small>${plural(ot.length, "partie", "parties")} allée${ot.length > 1 ? "s" : ""} en prolongation</small></div>`;
}
/* Tes stats de match : moyennes sur la période, et l'écart entre victoires et défaites */
function renderPerf() {
  const F = filtered().filter((m) => m.g != null);
  $("perf-sub").textContent = F.length ? `moyennes sur ${plural(F.length, "partie", "parties")}${ui.period ? ` · ${ui.period} derniers jours` : ""}` : "";
  if (!F.length) { $("perf").innerHTML = `<div class="empty">Aucune partie avec tes stats sur cette période.</div>`; return; }
  const avg = (ms, k) => ms.length ? ms.reduce((t, m) => t + (m[k] || 0), 0) / ms.length : null;
  const W = F.filter((m) => m.res === "W"), L = F.filter(isLoss);
  const split = (k, f = one) => W.length && L.length ? `${f(avg(W, k))} en victoire · ${f(avg(L, k))} en défaite` : "";
  const goals = F.reduce((t, m) => t + (m.g || 0), 0), shots = F.reduce((t, m) => t + (m.sh || 0), 0);
  const tile = (val, lbl, sub = "", attr = "") => `<div class="tile"${attr}><strong>${val}</strong><span>${lbl}</span><small>${sub || "&nbsp;"}</small></div>`;
  // Le record se cherche sur tout l'historique du mode, pas seulement la période
  const all = S.matches.filter((m) => inMode(m) && m.fg != null);
  const best = all.reduce((a, m) => (!a || m.fg > a.fg ? m : a), null);
  const fast = F.filter((m) => m.fg != null);
  // Mesurés depuis peu : touches, démolitions subies, frappes (les moyennes ne portent que sur ces parties)
  const T = F.filter((m) => m.tc != null), H = F.filter((m) => m.hm != null);
  const splitOf = (ms, k) => { const w = ms.filter((m) => m.res === "W"), l = ms.filter(isLoss); return w.length && l.length ? `${one(avg(w, k))} en victoire · ${one(avg(l, k))} en défaite` : ""; };
  const hit = S.matches.filter((m) => inMode(m) && m.hm != null).reduce((a, m) => (!a || m.hm > a.hm ? m : a), null);
  const shares = T.map((m) => { const ms = (m.ps || []).filter((r) => r[2] === 1); return ms.every((r) => r[10] != null) ? m.tc / Math.max(1, m.tc + ms.reduce((t, r) => t + r[10], 0)) : null; });
  const share = avgOf(shares);
  $("perf").innerHTML =
    tile(one(avg(F, "g")), "buts par partie", split("g")) +
    tile(one(avg(F, "as")), "passes décisives", split("as")) +
    tile(one(avg(F, "sv")), "arrêts par partie", split("sv")) +
    tile(one(avg(F, "sh")), "tirs par partie", split("sh")) +
    tile(shots ? `${Math.round(goals / shots * 100)} %` : "—", "tirs transformés", `${plural(goals, "but", "buts")} sur ${plural(shots, "tir", "tirs")}`) +
    tile(one(avg(F, "dm")), "démolitions par partie", split("dm")) +
    tile(fmt(avg(F, "sc")), "score moyen", split("sc", fmt)) +
    tile(one(avg(T, "tc")), "touches de balle", T.length ? splitOf(T, "tc") : "pas encore mesurées") +
    tile(share == null ? "—" : `${Math.round(share * 100)} %`, "des touches de ton équipe", share == null ? "pas encore mesurées" : "en moyenne, coéquipiers compris") +
    tile(one(avg(T, "dd")), "démolitions subies", T.length ? splitOf(T, "dd") : "pas encore mesurées") +
    tile(hit ? `${fmt(hit.hm)} km/h` : "—", "frappe la plus forte",
      hit ? `${dayLabel(hit.d, { day: "numeric", month: "long" })}${H.length ? ` · ${fmt(avg(H, "hm"))} km/h en moyenne` : ""}` : "pas encore mesurée",
      hit ? ` data-match="${hit.id}" title="Voir la partie"` : "") +
    tile(best ? `${fmt(best.fg)} km/h` : "—", "but le plus rapide",
      best ? `${dayLabel(best.d, { day: "numeric", month: "long" })}${fast.length ? ` · ${fmt(avg(fast, "fg"))} km/h en moyenne sur la période` : ""}` : "aucun but mesuré pour l'instant",
      best ? ` data-match="${best.id}" title="Voir la partie"` : "");
}
function renderModeRows() {
  const t0 = periodStart(), F = S.matches.filter((m) => m.at >= t0 && m.pl != null);
  $("modes-sub").textContent = `${plural(F.length, "partie", "parties")} · clique un mode pour filtrer`;
  const rows = S.modes.map((md) => {
    const ms = F.filter((m) => m.pl === md.id), w = ms.filter((m) => m.res === "W").length, l = ms.filter(isLoss).length;
    return { md, n: ms.length, w, l };
  }).filter((r) => r.n).sort((a, b) => b.n - a.n);
  if (!rows.length) { $("mode-rows").innerHTML = `<div class="empty">Aucune partie sur cette période.</div>`; return; }
  const max = rows[0].n;
  $("mode-rows").innerHTML = rows.map(({ md, n, w, l }) => `<button class="mode-row${ui.mode === md.id ? " on" : ""}" data-mode="${md.id}">
      <span>${esc(md.name)}</span><span class="track"><i style="width:${n / max * 100}%"></i></span>
      <span class="rt"><b class="num">${n}</b> · ${w + l ? Math.round(w / (w + l) * 100) : 0} %</span></button>`).join("");
}
/* ----------------------------------------------- écart de MMR, fatigue, lag, coéquipiers -- */
/* Ligne à barre : taux de victoires d'une tranche, coloré selon ton taux habituel (repère blanc) */
function rateRow(label, ms, ref, extra = "", min = 5) {
  const t = tally(ms), r = rate(t);
  const cls = r == null || ref == null || Math.abs(r - ref) < 3 ? "" : r > ref ? "up" : "down";
  return `<div class="stat-row${ms.length < min ? " few" : ""}"${ms.length < min ? ' title="trop peu de parties pour conclure"' : ""}>
    <span>${label}</span><span class="track"><i class="${cls}" style="width:${r ?? 0}%"></i>${ref == null ? "" : `<b style="left:${ref}%"></b>`}</span>
    <span class="rt"><b class="num">${r == null ? "—" : r + " %"}</b> · ${plural(ms.length, "partie", "parties")}${extra}</span></div>`;
}
const deltaText = (d) => d == null ? "" : ` · <span class="${d > 0 ? "up" : d < 0 ? "down" : ""}">${sign(d)}</span>`;

function renderGap() {
  const F = filtered(), rated = F.map((m) => [m, mmrGap(m)]).filter(([, g]) => g != null);
  $("gap-sub").textContent = rated.length ? `${plural(rated.length, "partie classée", "parties classées")} avec le MMR des adversaires` : "";
  if (!rated.length) {
    $("gap").innerHTML = `<div class="empty">Aucune partie classée avec le MMR de tous les joueurs sur cette période (serveur MMR ou Tracker nécessaire).</div>`;
    return;
  }
  const ref = rate(tally(rated.map(([m]) => m))), avg = avgOf(rated.map(([, g]) => g));
  const rows = GAP_BANDS.map(([lo, hi, lbl]) => {
    const ms = rated.filter(([, g]) => g >= lo && g < hi).map(([m]) => m);
    return ms.length ? rateRow(lbl, ms, ref, deltaText(avgDelta(ms))) : "";
  }).join("");
  const harder = rated.filter(([, g]) => g >= 15), easier = rated.filter(([, g]) => g <= -15);
  const pctOf = (list) => list.length ? `${rate(tally(list.map(([m]) => m))) ?? "—"} %` : "—";
  $("gap").innerHTML = `<div class="tiles" style="margin-top:0;grid-template-columns:repeat(3,minmax(0,1fr))">
      <div class="tile"><strong class="${avg > 0 ? "down" : avg < 0 ? "up" : ""}">${sign(avg)}</strong><span>écart moyen</span><small>${Math.round(avg) === 0 ? "adversaires à la hauteur de ton équipe" : `adversaires ${avg > 0 ? "plus forts" : "plus faibles"} que ton équipe`}</small></div>
      <div class="tile"><strong>${pctOf(harder)}</strong><span>contre plus fort</span><small>${plural(harder.length, "partie", "parties")} à +15 ou plus</small></div>
      <div class="tile"><strong>${pctOf(easier)}</strong><span>contre moins fort</span><small>${plural(easier.length, "partie", "parties")} à −15 ou moins</small></div></div>
    <div class="rows" style="margin-top:12px">${rows}</div>
    <div class="note">Écart = MMR moyen des adversaires moins celui de ton équipe (toi compris) ; tranches à ±15 et ±50. Barre : ton taux de victoires dans chaque tranche ; repère blanc : ton taux sur ces parties (${ref ?? "—"} %). À droite, la variation moyenne de MMR par partie.</div>`;
}

/* Fatigue : taux de victoires selon le rang de la partie dans la session */
function renderFatigue() {
  const F = filtered();
  $("fatigue-sub").textContent = F.length ? "une session = parties espacées de moins de 45 min" : "";
  if (F.length < 10) { $("fatigue").innerHTML = `<div class="empty">Pas assez de parties sur cette période.</div>`; return; }
  const ref = rate(tally(F));
  const rows = FATIGUE_BANDS.map(([lo, hi]) => {
    const ms = F.filter((m) => m.si >= lo && m.si <= hi);
    const lbl = lo === hi ? `${lo}${lo === 1 ? "re" : "e"} partie` : hi === Infinity ? `${lo}e et plus` : `${lo}e à ${hi}e`;
    return ms.length ? rateRow(lbl, ms, ref, deltaText(avgDelta(ms))) : "";
  }).join("");
  const best = fatigueBreak(F);
  const note = best && best.drop >= 6
    ? `À partir de ta <b>${best.k + 1}e partie</b> d'une session, tu gagnes <b>${best.b} %</b> de tes parties, contre <b>${best.a} %</b> avant (${plural(best.n, "partie", "parties")} au-delà). Des sessions de ${best.k} parties semblent te réussir le mieux.`
    : "Pas de baisse nette au fil de tes sessions sur cette période : la fatigue ne semble pas peser sur tes résultats.";
  $("fatigue").innerHTML = `<div class="rows">${rows}</div><div class="note">${note}</div>`;
}

/* Lag : résultats des parties propres face aux parties perturbées (ignore le filtre « Sans lag ») */
const LAG_LABELS = { coupure: "coupure avec le serveur", figeages: "figeages du jeu", reseau: "réseau instable", ping: "ping élevé" };
function renderLag() {
  const P = inPeriod(), measured = P.filter((m) => m.lag != null);
  const clean = measured.filter((m) => !isLaggy(m)), laggy = measured.filter(isLaggy);
  $("lag-sub").textContent = measured.length ? `${plural(measured.length, "partie mesurée", "parties mesurées")} sur ${P.length} · « Sans lag », en haut, retire les parties perturbées de toutes les stats` : "";
  if (!measured.length) { $("lag").innerHTML = `<div class="empty">Aucune partie mesurée sur cette période : le diagnostic de lag mesure chaque partie depuis sa mise en place.</div>`; return; }
  const rc = rate(tally(clean)), rl = rate(tally(laggy)), ref = rate(tally(measured));
  const gapTxt = rc != null && rl != null ? `<span class="${rl < rc ? "down" : "up"}">${sign(rl - rc)} pts</span> de victoires quand ça lague` : "pas de comparaison possible";
  const dc = avgDelta(clean), dl = avgDelta(laggy);
  const rows = Object.entries(LAG_LABELS).map(([k, lbl]) => {
    const ms = laggy.filter((m) => m.lag.includes(k));
    return ms.length ? rateRow(lbl[0].toUpperCase() + lbl.slice(1), ms, ref, deltaText(avgDelta(ms)), 3) : "";
  }).join("");
  $("lag").innerHTML = `<div class="tiles" style="margin-top:0">
      <div class="tile"><strong>${rc == null ? "—" : rc + " %"}</strong><span>victoires sans lag</span><small>${plural(clean.length, "partie propre", "parties propres")}</small></div>
      <div class="tile"><strong>${rl == null ? "—" : rl + " %"}</strong><span>victoires avec lag</span><small>${plural(laggy.length, "partie perturbée", "parties perturbées")}</small></div>
      <div class="tile"><strong>${Math.round(laggy.length / measured.length * 100)} %</strong><span>parties perturbées</span><small>${gapTxt}</small></div>
      <div class="tile"><strong class="${dl != null && dc != null ? (dl - dc < 0 ? "down" : "up") : ""}">${dl != null && dc != null ? sign(dl - dc) : "—"}</strong><span>MMR par partie perturbée</span><small>par rapport à une partie propre (classées)</small></div></div>
    ${rows ? `<div class="rows" style="margin-top:12px">${rows}</div>` : ""}
    <div class="note">Perturbée : au moins 3 figeages ou un figeage d'une demi-seconde, une coupure, plus de 5 % de pings perdus ou une gigue de 15 ms vers internet, ou un ping de matchmaking 30 ms au-dessus de ton habituel.</div>`;
}

/* Meilleure et pire tranche (au moins `min` parties), pour une phrase de conclusion */
function extremes(groups, min = 5) {
  const ok = [...groups].map(([k, ms]) => [k, ms, rate(tally(ms))]).filter(([, ms, r]) => ms.length >= min && r != null);
  if (ok.length < 2) return null;
  ok.sort((a, b) => b[2] - a[2]);
  return { best: ok[0], worst: ok[ok.length - 1] };
}

/* Scénario : ce que deviennent tes parties selon le déroulé du score */
function renderScenario() {
  const F = filtered(), told = F.map((m) => [m, scenario(m)]).filter(([, s]) => s);
  $("scen-sub").textContent = told.length ? `${plural(told.length, "partie", "parties")} dont tous les buts sont connus` : "";
  if (told.length < 5) { $("scen").innerHTML = `<div class="empty">Pas assez de parties avec tous leurs buts sur cette période.</div>`; return; }
  const ref = rate(tally(told.map(([m]) => m)));
  const rows = SCENARIOS.map(([lbl, test]) => {
    const ms = told.filter(([, s]) => test(s)).map(([m]) => m);
    return ms.length ? rateRow(lbl, ms, ref, deltaText(avgDelta(ms))) : "";
  }).join("");
  const behind = told.filter(([, s]) => s.maxDeficit >= 1), ahead = told.filter(([, s]) => s.maxLead >= 1);
  const comebacks = behind.filter(([, s]) => s.comeback).length, blown = ahead.filter(([, s]) => s.blown).length;
  const pct = (n, d) => d ? `${Math.round(n / d * 100)} %` : "—";
  $("scen").innerHTML = `<div class="tiles" style="margin-top:0;grid-template-columns:repeat(2,minmax(0,1fr))">
      <div class="tile"><strong class="up">${comebacks}</strong><span>remontées</span><small>${pct(comebacks, behind.length)} des parties où tu as été mené</small></div>
      <div class="tile"><strong class="down">${blown}</strong><span>avances perdues</span><small>${pct(blown, ahead.length)} des parties où tu as mené</small></div></div>
    <div class="rows" style="margin-top:12px">${rows}</div>
    <div class="note">Taux de victoires selon le déroulé du score ; repère blanc : ton taux sur ces parties (${ref ?? "—"} %). Les parties rejointes en cours ou dont un but manque sont écartées.</div>`;
}

/* Moments : tranche horaire et jour de la semaine (après minuit, la soirée compte pour la veille) */
function renderWhen() {
  const F = filtered();
  $("when-sub").textContent = F.length ? "heure du coup d'envoi · après minuit, la soirée compte pour la veille" : "";
  if (F.length < 10) { $("when").innerHTML = `<div class="empty">Pas assez de parties sur cette période.</div>`; return; }
  const ref = rate(tally(F));
  const hours = groupBy(F, hourBand), days = groupBy(F, weekday);
  const rowsOf = (groups, labels) => labels.map((lbl, i) => groups.has(i) ? rateRow(lbl, groups.get(i), ref, deltaText(avgDelta(groups.get(i)))) : "").join("");
  const ex = extremes(new Map([...hours].map(([i, ms]) => [HOUR_BANDS[i][3], ms]))),
    exd = extremes(new Map([...days].map(([i, ms]) => [`le ${WEEKDAYS[i].toLowerCase()}`, ms])));
  const say = (e) => e && e.best[2] - e.worst[2] >= 8
    ? `Tu gagnes le plus <b>${e.best[0]}</b> (${e.best[2]} %), le moins <b>${e.worst[0]}</b> (${e.worst[2]} %).` : "";
  const note = [say(ex), say(exd)].filter(Boolean).join(" ")
    || "Pas d'écart net selon l'heure ou le jour sur cette période.";
  $("when").innerHTML = `<div class="cols2"><div><h3>Selon l'heure</h3><div class="rows">${rowsOf(hours, HOUR_BANDS.map((b) => b[2]))}</div></div>
    <div><h3>Selon le jour</h3><div class="rows">${rowsOf(days, WEEKDAYS)}</div></div></div><div class="note">${note}</div>`;
}

/* Arènes : variantes (nuit, orage…) regroupées sous le nom de l'arène */
function renderArenas() {
  const F = filtered(), groups = groupBy(F, (m) => m.ab || null);
  $("arenas-sub").textContent = groups.size ? `${plural(groups.size, "arène", "arènes")} · variantes regroupées · en grisé : moins de 5 parties` : "";
  if (!groups.size) { $("arenas").innerHTML = `<div class="empty">Aucune arène connue sur cette période.</div>`; return; }
  const ref = rate(tally(F));
  const list = [...groups].sort((a, b) => b[1].length - a[1].length);
  const half = Math.ceil(list.length / 2);
  const col = (part) => `<div class="rows">${part.map(([name, ms]) => rateRow(esc(name), ms, ref, deltaText(avgDelta(ms)))).join("")}</div>`;
  const ex = extremes(groups);
  const note = ex && ex.best[2] - ex.worst[2] >= 10
    ? `Ta meilleure arène : <b>${esc(ex.best[0])}</b> (${ex.best[2]} % sur ${ex.best[1].length} parties), la moins bonne : <b>${esc(ex.worst[0])}</b> (${ex.worst[2]} % sur ${ex.worst[1].length}).`
    : "Pas d'écart net entre les arènes jouées au moins 5 fois.";
  $("arenas").innerHTML = `<div class="cols2">${col(list.slice(0, half))}${col(list.slice(half))}</div><div class="note">${note}</div>`;
}

/* Musique : avec ou sans, par artiste le plus écouté de la partie, par morceau */
function renderMusic() {
  const F = filtered(), heard = F.map((m) => [m, musicOf(m)]).filter(([, x]) => x);
  $("music-sub").textContent = heard.length ? `${plural(heard.length, "partie", "parties")} avec la musique relevée · en grisé : moins de 5 parties` : "";
  if (!heard.length) { $("music").innerHTML = `<div class="empty">Pas encore de musique relevée sur cette période : Luma (ou Spotify) doit tourner pendant tes parties.</div>`; return; }
  const all = heard.map(([m]) => m), ref = rate(tally(all));
  const withM = heard.filter(([, x]) => x.kind === "music").map(([m]) => m), without = heard.filter(([, x]) => x.kind === "silence").map(([m]) => m);
  const tile = (ms, lbl) => { const r = rate(tally(ms)), d = avgDelta(ms);
    return `<div class="tile"><strong>${r == null ? "—" : r + " %"}</strong><span>${lbl} · ${plural(ms.length, "partie", "parties")}</span><small>${ms.length ? `${tally(ms).w}V – ${tally(ms).l}D${d == null ? "" : ` · ${sign(d)} MMR par partie classée`}` : "&nbsp;"}</small></div>`; };
  const artists = groupBy(heard.filter(([, x]) => x.artist), ([, x]) => x.artist);
  const tracks = new Map();
  for (const [m, x] of heard) for (const t of x.tracks) { if (!tracks.has(t)) tracks.set(t, []); tracks.get(t).push(m); }
  const top = (groups, min) => [...groups].map(([k, v]) => [k, v.map((e) => Array.isArray(e) ? e[0] : e)])
    .filter(([, ms]) => ms.length >= min).sort((a, b) => b[1].length - a[1].length).slice(0, 10);
  const rows = (list) => list.length ? `<div class="rows">${list.map(([k, ms]) => rateRow(esc(k), ms, ref, deltaText(avgDelta(ms)))).join("")}</div>`
    : `<div class="empty">Pas encore assez de parties.</div>`;
  const artistList = top(artists, 2), trackList = top(tracks, 3);
  const ex = extremes(new Map(artistList));
  const note = (ex && ex.best[2] - ex.worst[2] >= 10
    ? `Avec <b>${esc(ex.best[0])}</b>, tu gagnes ${ex.best[2]} % de tes parties ; avec <b>${esc(ex.worst[0])}</b>, ${ex.worst[2]} %. `
    : "") + "Une partie compte pour l'artiste le plus écouté pendant le match. Corrélation n'est pas cause : il faut beaucoup de parties pour qu'un écart veuille dire quelque chose.";
  $("music").innerHTML = `<div class="tiles" style="margin-top:0;grid-template-columns:repeat(2,minmax(0,1fr))">${tile(withM, "avec musique")}${tile(without, "sans musique")}</div>
    <div class="cols2" style="margin-top:12px"><div><h3>Par artiste</h3>${rows(artistList)}</div><div><h3>Morceaux les plus écoutés en partie</h3>${rows(trackList)}</div></div>
    <div class="note">${note}</div>`;
}

/* Replays sauvegardés : boost, vitesse et placement, en victoire et en défaite */
function renderReplays() {
  const F = filtered(), all = replaySummary(F);
  $("replay-sub").textContent = all ? `${plural(all.n, "partie", "parties")} avec un replay sauvegardé sur ${F.length}` : "";
  if (!all) { $("replay").innerHTML = `<div class="empty">Aucun replay sur cette période. Le jeu n'en garde un que si tu le sauvegardes en fin de partie.</div>`; return; }
  const W = replaySummary(F.filter((m) => m.res === "W")), L = replaySummary(F.filter(isLoss));
  const p = (v) => v == null ? "—" : `${v} %`, n1 = (v) => v == null ? "—" : one(v), n0 = (v) => v == null ? "—" : fmt(v);
  const tile = (val, lbl, sub) => `<div class="tile"><strong>${val}</strong><span>${lbl}</span><small>${sub || "&nbsp;"}</small></div>`;
  const LINES = [["Boost ramassé par minute", "bpm", n0], ["Boost dépensé par minute", "used", n0], ["Boost moyen en réserve", "avg", n0],
    ["Temps à sec", "empty", p], ["Temps à 100", "full", p], ["Boost gâché (ramassé au-delà de 100)", "wasted", p],
    ["Gros boosts par partie", "big", n1], ["Petits boosts par partie", "small", n1], ["Gros boosts pris chez l'adversaire", "stolen", n1],
    ["Vitesse moyenne (km/h)", "speed", n0], ["Temps en supersonique", "supersonic", p], ["Temps en l'air", "air", p],
    ["Temps dans ton tiers défensif", "def", p], ["Temps au milieu", "mid", p], ["Temps dans le tiers offensif", "off", p],
    ["Temps derrière la balle", "behind", p], ["Temps en dernier défenseur", "back", p]];
  const cell = (s, k, f) => `<td class="num">${s ? f(s[k]) : "—"}</td>`;
  $("replay").innerHTML = `<div class="tiles" style="margin-top:0">${
      tile(n0(all.bpm), "boost ramassé par minute", `${n0(all.used)} dépensé`)}${
      tile(p(all.empty), "du temps à sec", `${n0(all.avg)} de boost en moyenne`)}${
      tile(p(all.supersonic), "du temps en supersonique", `${n0(all.speed)} km/h en moyenne`)}${
      tile(p(all.behind), "du temps derrière la balle", `${p(all.def)} dans ton tiers défensif`)}</div>
    <table class="board" style="margin-top:12px"><thead><tr><th></th><th class="num">Toutes (${all.n})</th><th class="num">Victoires (${W ? W.n : 0})</th><th class="num">Défaites (${L ? L.n : 0})</th></tr></thead>
    <tbody>${LINES.map(([lbl, k, f]) => `<tr><td class="nm">${lbl}</td>${cell(all, k, f)}${cell(W, k, f)}${cell(L, k, f)}</tr>`).join("")}</tbody></table>
    <div class="note">Lu dans les replays que tu sauvegardes, hors ligne. Boost sur 100. Avec peu de replays, un écart entre victoires et défaites ne veut encore rien dire.</div>`;
}

/* Seul ou en groupe, et avec quels partenaires de groupe */
function renderParty() {
  const F = filtered(), known = F.filter((m) => partyKind(m));
  $("party-sub").textContent = known.length ? `${plural(known.length, "partie", "parties")} où l'app sait si tu étais en groupe` : "";
  if (!known.length) { $("party").innerHTML = `<div class="empty">Pas encore de partie où l'app sait si tu étais en groupe : c'est mesuré à chaque recherche depuis cette version.</div>`; return; }
  const ref = rate(tally(known)), solo = known.filter((m) => partyKind(m) === "solo"), group = known.filter((m) => partyKind(m) === "group");
  const tile = (ms, lbl) => { const r = rate(tally(ms)), d = avgDelta(ms);
    return `<div class="tile"><strong>${r == null ? "—" : r + " %"}</strong><span>${lbl} · ${plural(ms.length, "partie", "parties")}</span><small>${ms.length ? `${tally(ms).w}V – ${tally(ms).l}D${d == null ? "" : ` · ${sign(d)} MMR par partie classée`}` : "&nbsp;"}</small></div>`; };
  const partners = new Map();
  for (const m of group) for (const id of partyMates(m)) { if (!partners.has(id)) partners.set(id, []); partners.get(id).push(m); }
  const rows = [...partners].filter(([, ms]) => ms.length >= 2).sort((a, b) => b[1].length - a[1].length).slice(0, 8)
    .map(([id, ms]) => { const p = PEOPLE.get(id); return rateRow(p ? `<button class="link" data-player="${esc(id)}">${platTag(p, "pf")}${esc(p.name)}</button>` : esc(id), ms, ref, deltaText(avgDelta(ms)), 3); }).join("");
  $("party").innerHTML = `<div class="tiles" style="margin-top:0;grid-template-columns:repeat(2,minmax(0,1fr))">${tile(solo, "seul")}${tile(group, "en groupe")}</div>
    ${rows ? `<h3 style="font-size:12px;color:var(--muted);font-weight:600;margin:12px 0 4px">Avec tes partenaires de groupe</h3><div class="rows">${rows}</div>` : ""}
    <div class="note">Seul ou en groupe : lu dans le log du jeu à chaque recherche. Partenaires : quand le groupe forme toute ton équipe (en 3v3 à deux, l'app ne sait pas lequel des deux coéquipiers est avec toi).</div>`;
}

/* Coéquipiers réguliers : ton bilan avec chacun face à ton bilan habituel */
function renderMates() {
  const F = filtered(), ids = new Set(F.map((m) => m.id)), ref = rate(tally(F));
  const rows = [];
  for (const p of PEOPLE.values()) {
    const ms = p.seen.filter((e) => e.r[2] === 1 && ids.has(e.m.id)).map((e) => e.m);
    if (ms.length >= 3) rows.push({ p, ms, t: tally(ms) });
  }
  rows.sort((a, b) => b.ms.length - a.ms.length || b.ms[b.ms.length - 1].at - a.ms[a.ms.length - 1].at);
  $("mates-sub").textContent = rows.length ? `au moins 3 parties ensemble · ton taux habituel : ${ref ?? "—"} % · clique un joueur pour sa fiche` : "";
  if (!rows.length) { $("mates").innerHTML = `<div class="empty">Aucun coéquipier avec au moins 3 parties ensemble sur cette période.</div>`; return; }
  const net = (ms) => { const v = ms.filter((m) => m.ranked && m.before != null && m.after != null); return v.length ? v.reduce((t, m) => t + m.after - m.before, 0) : null; };
  $("mates").innerHTML = `<div class="board-wrap"><table class="board"><thead><tr><th>Coéquipier</th><th>Parties</th><th>Bilan</th>
      <th>Victoires</th><th>vs ton habituel</th><th title="Somme des variations de MMR des parties classées ensemble">MMR ensemble</th><th>Dernière</th></tr></thead>
    <tbody>${rows.slice(0, 15).map(({ p, ms, t }) => {
      const r = rate(t), d = r == null || ref == null ? null : r - ref, n = net(ms);
      return `<tr><td class="nm"><button class="link" data-player="${esc(p.id)}">${platTag(p, "pf")}${esc(p.name)}</button></td><td>${ms.length}</td>
        <td>${record(t)}</td><td>${r == null ? "—" : r + " %"}</td><td class="${d > 2 ? "up" : d < -2 ? "down" : "muted"}">${d == null ? "—" : sign(d) + " pts"}</td>
        <td class="${n > 0 ? "up" : n < 0 ? "down" : "muted"}">${n == null ? "—" : sign(n)}</td><td class="muted">${ago(ms[ms.length - 1].at)}</td></tr>`;
    }).join("")}</tbody></table></div>`;
}

const personRow = (p, ms) => `<button class="person" data-player="${esc(p.id)}"><span class="nm">${platTag(p, "pf")}${esc(p.name)}</span>
  <span class="num">${plural(ms.length, "partie", "parties")} · ${record(tally(ms))} <span class="faint">· ${ago(ms[ms.length - 1].at)}</span></span></button>`;
/* Coéquipiers et adversaires croisés au moins deux fois, selon les filtres ; ou recherche dans tous les joueurs */
function renderPeople() {
  const q = $("psearch").value.trim().toLowerCase();
  if (q) {
    const hits = [...PEOPLE.values()].filter((p) => p.names.some((n) => n.toLowerCase().includes(q)))
      .sort((a, b) => b.seen.length - a.seen.length).slice(0, 20);
    $("people-sub").textContent = `${plural(hits.length, "joueur trouvé", "joueurs trouvés")} · tout l'historique`;
    $("people").innerHTML = hits.length ? `<div class="hits">${hits.map((p) => personRow(p, p.seen.map((e) => e.m))).join("")}</div>`
      : `<div class="empty">Personne croisé sous ce nom.</div>`;
    return;
  }
  const t0 = periodStart(), mates = [], opps = [];
  for (const p of PEOPLE.values()) {
    const ms = p.seen.filter((e) => inMode(e.m) && e.m.at >= t0);
    const w = ms.filter((e) => e.r[2] === 1).map((e) => e.m), a = ms.filter((e) => e.r[2] === 0).map((e) => e.m);
    if (w.length >= 2) mates.push([p, w]);
    if (a.length >= 2) opps.push([p, a]);
  }
  const top = (list) => list.sort((a, b) => b[1].length - a[1].length || b[1][b[1].length - 1].at - a[1][a[1].length - 1].at).slice(0, 8);
  const col = (title, list) => `<div><h3>${title}</h3>${list.length ? top(list).map(([p, ms]) => personRow(p, ms)).join("")
    : `<div class="empty">Personne croisé au moins deux fois.</div>`}</div>`;
  const md = ui.mode != null && modeById(ui.mode);
  $("people-sub").textContent = `${md ? md.name : "tous modes"} · ${ui.period ? `${ui.period} derniers jours` : "tout l'historique"} · clique un joueur pour sa fiche`;
  $("people").innerHTML = col("Avec toi", mates) + col("Contre toi", opps);
}
$("psearch").addEventListener("input", () => { if (S) renderPeople(); });

/* ------------------------------------------------------------------- rendu de toute la page -- */
/* Appelle aussi des fonctions de stats-sheets.js : la page charge les deux avant les premières données. */
function render() {
  if (!S) return;
  renderFilters(); renderKpis(); renderCurve(); renderForecast(); renderHeat(); renderStreaks();
  renderPatterns(); renderModeRows(); renderPerf(); renderGap(); renderFatigue(); renderLag(); renderMates(); renderScenario(); renderParty(); renderWhen(); renderArenas(); renderMusic(); renderReplays(); renderPeople(); renderDay();
  RL_EXTRAS.forEach((draw) => draw());
}

window.rlStats = (data) => {
  S = data;
  indexData();
  // Données relues pendant qu'une fiche est ouverte : on la redessine
  if ($("sheet").open && trail.length) { const [k, id] = trail[trail.length - 1]; if (k === "player" ? PEOPLE.has(id) : MATCHES.has(id)) openSheet(k, id, true); else $("sheet").close(); }
  if (data.rank_icons) RANK_ICONS = data.rank_icons;
  if (ui.mode != null && !modeById(ui.mode)) ui.mode = null;
  if (ui.mode == null && !window.__picked) {
    const r = S.modes.find((m) => m.ranked);  // par défaut : le mode classé le plus joué
    ui.mode = r ? r.id : null; window.__picked = true;
  }
  const first = S.matches.length ? S.matches[0].d : null;
  $("who").textContent = S.account ? `${S.account.name} · ${plural(S.matches.length, "partie enregistrée", "parties enregistrées")}` : "Aucun compte détecté : lance Rocket League une fois.";
  $("foot").textContent = `Historique local${first ? ` depuis le ${dayLabel(first, { day: "numeric", month: "long", year: "numeric" })}` : ""} · ≈ : valeur saisie à la main ou estimée par l'overlay · rien ne quitte ce PC`;
  render();
};
let resizeTimer = 0;
window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { if (S) { renderCurve(); renderHeat(); } }, 120); });
