"use strict";
/* Panneau de statistiques : listes de parties, fiches joueur et partie, détail d'un jour. */

const lagText = (m) => m.lag.map((k) => LAG_LABELS[k] || k).join(", ");
function matchRow(m, opts = {}) {
  const md = modeById(m.pl), dl = m.before != null && m.after != null ? m.after - m.before : null;
  const score = m.my != null ? `<span class="num">${m.my} – ${m.opp}</span>${m.ot ? ' <span class="faint">prol.</span>' : ""}` : "—";
  const res = m.res === "A" ? "Ab." : m.res === "W" ? "V" : m.res === "L" ? "D" : "—";
  const mine = m.g != null ? `${plural(m.g, "but", "buts")} · ${plural(m.as || 0, "passe", "passes")} · ${plural(m.sv || 0, "arrêt", "arrêts")} · ${plural(m.sh || 0, "tir", "tirs")}${m.fg != null ? ` · but à ${fmt(m.fg)} km/h` : ""}` : "";
  // expand : la ligne déplie la feuille de match sur place au lieu d'ouvrir la fiche
  return `<button class="match${opts.dated ? " dated" : ""}" ${opts.expand ? "data-expand" : "data-match"}="${m.id}" title="${esc(mine)}">
    <span class="num muted">${opts.dated ? `${dayLabel(m.d)} · ${hhmm(m.at)}` : hhmm(m.at)}</span>
    <span>${esc(md ? md.name : "Mode inconnu")}${opts.tag ? ` <span class="faint">· ${opts.tag}</span>` : ""}${isLaggy(m) ? `<span class="lagtag" title="${esc(lagText(m))}">LAG</span>` : ""}</span>
    <span class="res ${m.res || ""}">${res}</span><span>${score}</span>
    <span class="mmr muted num">${m.before != null ? `${fmt(m.before)} → ${m.exact ? "" : "≈"}${fmt(m.after)}` : ""}</span>
    <span class="dl ${dl > 0 ? "up" : dl < 0 ? "down" : ""}">${dl == null ? "" : (m.exact ? "" : "≈") + sign(dl)}</span></button>`;
}

/* --------------------------------------------------------------------- fiches joueur et partie -- */
let trail = [];  // fiches ouvertes l'une depuis l'autre, pour « Retour »
function openSheet(kind, id, back = false) {
  const d = $("sheet");
  if (!d.open) trail = [];
  const top = trail[trail.length - 1];
  if (!back && !(top && top[0] === kind && top[1] === id)) trail.push([kind, id]);
  $("sheet-body").innerHTML = kind === "player" ? playerSheet(id) : matchSheet(id);
  $("sheet-back").hidden = trail.length < 2;
  if (!d.open) d.showModal();
  d.scrollTop = 0;
}
$("sheet-close").onclick = () => $("sheet").close();
$("sheet-back").onclick = () => { trail.pop(); const [k, id] = trail[trail.length - 1]; openSheet(k, id, true); };
$("sheet").addEventListener("click", (e) => { if (e.target === $("sheet")) $("sheet").close(); });  // clic à côté

// [clé dans tes stats de partie, colonne de la feuille de match, libellé, format, en-tête court, moins = mieux]
const STAT_COLS = [["sc", 3, "Score", fmt, "Score"], ["g", 4, "Buts", one, "B"], ["as", 5, "Passes décisives", one, "P"],
  ["sv", 6, "Arrêts", one, "A"], ["sh", 7, "Tirs", one, "T"], ["dm", 8, "Démolitions", one, "D"],
  ["tc", 10, "Touches de balle", one, "Tch"], ["dd", 11, "Démolitions subies", one, "DS", true],
  ["hm", 12, "Frappe la plus forte (km/h)", fmt, "Frappe"]];
/* Colonnes qui ont au moins une valeur (les parties anciennes n'ont ni touches ni frappes) */
const colsFor = (rows) => STAT_COLS.filter(([, i]) => rows.some((r) => r[i] != null));

function playerSheet(id) {
  const p = PEOPLE.get(id);
  if (!p) return `<div class="empty">Ce joueur n'apparaît dans aucune partie enregistrée.</div>`;
  const seen = p.seen, mates = seen.filter((e) => e.r[2] === 1), opps = seen.filter((e) => e.r[2] === 0);
  const first = seen[0].m, last = seen[seen.length - 1].m;
  const tw = tally(mates.map((e) => e.m)), ta = tally(opps.map((e) => e.m)), rm = rate(tally(S.matches));
  const vs = (r) => r == null || rm == null ? "" : `<span class="${r > rm ? "up" : r < rm ? "down" : ""}">${sign(r - rm)} pts</span> vs tes ${rm} % habituels`;
  const together = seen.reduce((t, e) => t + Math.max(0, e.m.at - (e.m.start || e.m.at)), 0);
  const md = (m) => { const x = modeById(m.pl); return x ? x.name : "Mode inconnu"; };
  const lastRes = { W: "victoire", L: "défaite", A: "abandon" }[last.res] || "";

  // MMR : dernier relevé connu (Tracker…) et valeurs vues dans vos parties classées
  const known = Object.entries((S.player_mmr || {})[id] || {}).map(([pl, e]) => `<span class="chip">${esc(pl)} <b>${fmt(e.mmr)}</b>${e.tier ? ` · ${esc(e.tier)}${e.division ? " " + esc(e.division) : ""}` : ""} <span class="faint">· ${ago(e.at)}</span></span>`);
  const inGames = new Map();
  for (const e of seen) if (e.r[9] != null && e.m.pl != null) { const v = inGames.get(e.m.pl); inGames.set(e.m.pl, [v ? v[0] : e.r[9], e.r[9]]); }
  const seenMmr = [...inGames].map(([pl, [a, b]]) => `<span class="chip">${esc(md({ pl }))} <b>${fmt(b)}</b>${a !== b ? ` <span class="${b > a ? "up" : "down"}">${sign(b - a)}</span> depuis ${fmt(a)}` : ""}</span>`);

  const myRows = (list) => list.map((e) => e.m);
  const table = colsFor(seen.map((e) => e.r)).map(([k, i, lbl, f]) => `<tr><td class="lbl">${lbl}</td><td>${f(avgOf(mates.map((e) => e.r[i])))}</td><td>${f(avgOf(opps.map((e) => e.r[i])))}</td>
    <td>${f(avgOf(myRows(mates).map((m) => m[k])))}</td><td>${f(avgOf(myRows(opps).map((m) => m[k])))}</td><td class="muted">${f(avgOf(S.matches.map((m) => m[k])))}</td></tr>`).join("");

  const modes = new Map();
  for (const e of seen) {
    const x = modes.get(e.m.pl) || { w: [], a: [] };
    if (e.r[2] === 1) x.w.push(e.m); else if (e.r[2] === 0) x.a.push(e.m);
    modes.set(e.m.pl, x);
  }
  const rec = (ms) => ms.length ? `${ms.length} · ${record(tally(ms))}` : '<span class="faint">—</span>';
  const byMode = [...modes].sort((a, b) => (b[1].w.length + b[1].a.length) - (a[1].w.length + a[1].a.length))
    .map(([pl, x]) => `<tr><td class="lbl">${esc(md({ pl }))}</td><td>${rec(x.w)}</td><td>${rec(x.a)}</td></tr>`).join("");
  const list = seen.slice(-30).reverse().map((e) => matchRow(e.m, { dated: true, tag: e.r[2] === 1 ? "avec" : e.r[2] === 0 ? "contre" : "" })).join("");

  return `<div class="sh-head"><div><div class="eyebrow">FICHE JOUEUR</div><h3>${platTag(p, "pf")}${esc(p.name)}</h3>
      <div class="muted">${plural(seen.length, "partie", "parties")} en commun · première le ${dayLabel(first.d, { day: "numeric", month: "long", year: "numeric" })} · dernière ${ago(last.at)}</div>
      ${p.names.length > 1 ? `<div class="faint">Aussi vu sous : ${p.names.filter((n) => n !== p.name).map(esc).join(", ")}</div>` : ""}</div></div>
    <div class="tiles">
      <div class="tile"><strong>${tw.n ? `${rate(tw) ?? "—"} %` : "—"}</strong><span>avec toi · ${plural(tw.n, "partie", "parties")}</span><small>${tw.n ? `${record(tw)} · ${vs(rate(tw))}` : "jamais dans ton équipe"}</small></div>
      <div class="tile"><strong>${ta.n ? `${rate(ta) ?? "—"} %` : "—"}</strong><span>contre toi · ${plural(ta.n, "partie", "parties")}</span><small>${ta.n ? `tu gagnes ${record(ta)}` : "jamais contre toi"}</small></div>
      <div class="tile"><strong>${duration(together)}</strong><span>temps de jeu en commun</span><small>${plural(new Set(seen.map((e) => e.m.d)).size, "jour", "jours")} différents</small></div>
      <div class="tile" data-match="${last.id}"><strong>${ago(last.at).replace(/^il y a /, "")}</strong><span>dernière rencontre</span><small>${dayLabel(last.d, { day: "numeric", month: "long" })} · ${esc(md(last))}${lastRes ? ` · ${lastRes}` : ""}</small></div>
    </div>
    ${known.length || seenMmr.length ? `<div class="sh-sec"><h4>MMR</h4>
      ${known.length ? `<div class="chips" style="margin-bottom:6px"><span class="chip faint">dernier relevé</span>${known.join("")}</div>` : ""}
      ${seenMmr.length ? `<div class="chips"><span class="chip faint">dans vos parties</span>${seenMmr.join("")}</div>` : ""}</div>` : ""}
    <div class="sh-sec"><h4>Moyennes par partie</h4><div class="board-wrap"><table class="board">
      <thead><tr><th></th><th>Ce joueur<br>avec toi</th><th>Ce joueur<br>contre toi</th><th>Toi<br>avec ce joueur</th><th>Toi<br>contre ce joueur</th><th>Toi<br>en général</th></tr></thead>
      <tbody>${table}</tbody></table></div></div>
    <div class="sh-sec"><h4>Par mode</h4><div class="board-wrap"><table class="board"><thead><tr><th></th><th>Avec toi</th><th>Contre toi</th></tr></thead><tbody>${byMode}</tbody></table></div></div>
    <div class="sh-sec"><h4>Parties en commun${seen.length > 30 ? ` · les 30 dernières sur ${seen.length}` : ""}</h4>${list}</div>`;
}

/* Tes moyennes par partie (score, buts…) sur une liste de parties ; null quand aucune n'a tes stats */
function myAvg(ms) {
  const with_ = ms.filter((m) => m.g != null);
  return Object.fromEntries(STAT_COLS.map(([k]) => [k, avgOf(with_.map((m) => m[k]))]));
}
/* Tes moyennes du jour de la partie et en général, dans le mode filtré (ou tous modes si la partie n'y est pas) */
function myRefs(m) {
  const scope = inMode(m) ? inMode : () => true, md = ui.mode != null && inMode(m) && modeById(ui.mode);
  const day = S.matches.filter((x) => x.d === m.d && scope(x));
  return { day: myAvg(day), dayN: day.length, gen: myAvg(S.matches.filter(scope)), genLbl: md ? md.name : "tous modes" };
}

/* Tableaux des deux équipes. Sous ton équipe : tes moyennes du jour et générales ; ta ligne est colorée
   selon ta moyenne générale. */
function matchBoards(m, refs = myRefs(m)) {
  const me = [null, S.account ? S.account.name : "Toi", 1, m.sc, m.g, m.as, m.sv, m.sh, m.dm, m.before, m.tc, m.dd, m.hm];
  const ps = m.ps || [], us = [me, ...ps.filter((r) => r[2] === 1)], them = ps.filter((r) => r[2] === 0), odd = ps.filter((r) => r[2] == null);
  const cols = colsFor([me, ...ps]);
  // MVP : meilleur score de l'équipe gagnante
  const winners = m.res === "W" ? us : m.res ? them : [];
  const mvp = winners.filter((r) => r[3] != null).reduce((a, r) => (!a || r[3] > a[3] ? r : a), null);
  const cell = (r, [k, i, , f, , low]) => {
    const ref = r === me && r[i] != null ? refs.gen[k] : null;
    const cls = ref == null || r[i] === ref ? "" : (r[i] > ref) !== !!low ? "up" : "down";
    return `<td class="${cls}">${r[i] == null ? "—" : f === fmt ? fmt(r[i]) : r[i]}</td>`;
  };
  const avgRow = (lbl, a) => `<tr class="avg"><td class="nm">${lbl}</td>${cols.map(([k, , , f]) => `<td>${f(a[k])}</td>`).join("")}<td></td></tr>`;
  const foot = m.g == null ? "" : avgRow(`ta moyenne du jour <span class="faint">· ${plural(refs.dayN, "partie", "parties")}</span>`, refs.day)
    + avgRow(`ta moyenne générale <span class="faint">· ${esc(refs.genLbl)}</span>`, refs.gen);
  const board = (title, rows, cls, extra = "") => rows.length ? `<div class="board-wrap"><table class="board"><thead><tr><th class="${cls}">${title}</th>
      ${cols.map(([, , lbl, , short]) => `<th title="${lbl}">${short}</th>`).join("")}<th>MMR</th></tr></thead>
    <tbody>${rows.map((r) => {
      const p = r[0] ? PEOPLE.get(r[0]) : null, n = p ? p.seen.length : 0;
      const name = r === me ? `${esc(r[1])} <span class="faint">(toi)</span>`
        : p ? `<button class="link" data-player="${esc(r[0])}">${platTag(p, "pf")}${esc(r[1])}</button>${n > 1 ? ` <span class="faint num" title="parties en commun">${n}×</span>` : ""}`
        : `${esc(r[1])} <span class="faint">bot</span>`;
      return `<tr class="${r === me ? "me" : ""}"><td class="nm">${name}${r === mvp ? '<span class="mvp">MVP</span>' : ""}</td>
        ${cols.map((c) => cell(r, c)).join("")}<td class="muted">${fmt(r[9])}</td></tr>`;
    }).join("")}${extra}</tbody></table></div>` : "";
  if (!ps.length && m.g == null) return `<div class="empty">Pas de feuille de match enregistrée pour cette partie.</div>`;
  return board(`Ton équipe · ${m.my ?? "?"}`, us, "us", foot) + board(`Adversaires · ${m.opp ?? "?"}`, them, "them") + board("Camp inconnu", odd, "");
}

function matchSheet(id) {
  const m = MATCHES.get(id);
  if (!m) return `<div class="empty">Partie introuvable.</div>`;
  const md = modeById(m.pl), D = Math.max(1, m.at - (m.start || m.at));

  let a = 0, b = 0;
  const gl = (m.gl || []).map((g) => { if (g[2] === 1) a++; else if (g[2] === 0) b++; return { g, score: g[2] == null ? "?" : `${a}–${b}` }; });
  const fastest = gl.filter((x) => x.g[3] != null).reduce((f, x) => (!f || x.g[3] > f.g[3] ? x : f), null);
  const side = (g) => g[2] === 1 ? "us" : g[2] === 0 ? "them" : "";
  const who = (g) => g[1] ? "toi" : g[2] === 1 ? "ton équipe" : g[2] === 0 ? "adversaires" : "";
  const goals = gl.length ? `<div class="sh-sec"><h4>Buts</h4>
    <div class="timeline">${gl.map(({ g, score }) => `<i class="${side(g)}${g[1] ? " mine" : ""}" style="left:${Math.min(100, g[0] / D * 100).toFixed(1)}%" title="${score} · ${who(g)}${g[3] != null ? ` · ${fmt(g[3])} km/h` : ""}"></i>`).join("")}</div>
    <div class="chips">${gl.map((x) => `<span class="chip ${side(x.g)}"><b>${x.score}</b> · ${who(x.g)}${x.g[3] != null ? ` · ${fmt(x.g[3])} km/h` : ""}${x === fastest ? " · le plus rapide" : ""}</span>`).join("")}</div></div>` : "";

  const dl = m.before != null && m.after != null ? m.after - m.before : null;
  const res = { W: "Victoire", L: "Défaite", A: "Abandon" }[m.res] || "Résultat inconnu";
  const shares = m.g != null && m.my ? `<span class="chip">tu as participé à <b>${Math.min(100, Math.round(((m.g || 0) + (m.as || 0)) / m.my * 100))} %</b> des buts de ton équipe</span>` : "";
  const gap = mmrGap(m);
  const sc = scenario(m), pk = partyKind(m);
  const byGoals = (n) => n === 1 ? "d'un but" : `de <b>${n}</b> buts`;
  const story = !sc ? "" : sc.comeback ? `remontée après avoir été mené ${byGoals(sc.maxDeficit)}` : sc.blown ? `perdue après avoir mené ${byGoals(sc.maxLead)}`
    : `${sc.first === "us" ? "premier but pour ton équipe" : "premier but encaissé"}`;
  const mus = musicOf(m);
  const extra = (story ? `<span class="chip">${story}</span>` : "")
    + (mus ? `<span class="chip">${mus.tracks.length ? `musique : <b>${esc(mus.tracks.slice(0, 3).join(" · "))}</b>` : "sans musique"}</span>` : "") + (pk ? `<span class="chip">${pk === "solo" ? "seul" : "en groupe"}</span>` : "")
    + (gap == null ? "" : `<span class="chip">adversaires <b>${sign(gap)}</b> MMR en moyenne face à ton équipe</span>`)
    + (m.hm != null ? `<span class="chip">ta frappe la plus forte <b>${fmt(m.hm)} km/h</b></span>` : "")
    + (m.lag == null ? "" : isLaggy(m) ? `<span class="chip">lag : <b>${esc(lagText(m))}</b></span>` : `<span class="chip">aucun lag mesuré</span>`);
  return `<div class="sh-head"><span class="res big ${m.res || ""}">${res}</span>
      <div><h3>${m.my ?? "—"} – ${m.opp ?? "—"}${m.ot ? ' <small class="muted">prol.</small>' : ""}</h3>
        <div class="muted">${esc(md ? md.name : "Mode inconnu")} · ${longDay(m.d)} · ${hhmm(m.start || m.at)} → ${hhmm(m.at)} (${duration(D)})</div></div>
      ${m.before != null ? `<div class="side"><div class="eyebrow">MMR</div><div class="num">${fmt(m.before)} → ${m.exact ? "" : "≈"}${fmt(m.after)}
        <b class="${dl > 0 ? "up" : dl < 0 ? "down" : ""}">${dl == null ? "" : (m.exact ? "" : "≈") + sign(dl)}</b></div></div>` : ""}</div>
    <div class="sh-sec"><h4>Feuille de match</h4>${matchBoards(m)}</div>
    ${goals}
    <div class="chips">${shares}${extra}${m.arena ? `<span class="chip">arène <b>${esc(m.arena)}</b></span>` : ""}<button class="chip" data-day="${m.d}">voir la journée ›</button></div>`;
}

/* --------------------------------------------------------------------------- détail d'un jour -- */
function renderDay() {
  const ms = S.matches.filter(inMode);
  if (!ui.day || !ms.some((m) => m.d === ui.day)) ui.day = ms.length ? ms[ms.length - 1].d : null;
  if (!ui.day) { $("day-title").textContent = "Journée"; $("day-sub").textContent = ""; $("day").innerHTML = `<div class="empty">Aucune partie enregistrée.</div>`; return; }
  const day = ms.filter((m) => m.d === ui.day);
  const w = day.filter((m) => m.res === "W").length, l = day.filter(isLoss).length;
  const dsum = day.reduce((t, m) => t + (m.ranked && m.before != null && m.after != null ? m.after - m.before : 0), 0);
  $("day-title").textContent = longDay(ui.day);
  const time = day.reduce((t, m) => t + Math.max(0, m.at - (m.start || m.at)), 0);
  $("day-sub").innerHTML = `${plural(day.length, "partie", "parties")} · <span class="w">${w}V</span> <span class="l">${l}D</span>${dsum ? ` · <span class="${dsum > 0 ? "up" : "down"}">${sign(dsum)} MMR classé</span>` : ""} · ${duration(time)} de jeu · clique une partie pour la feuille de match`;
  const refs = myRefs(day[0]);
  $("day-all").textContent = day.every((m) => ui.open.has(m.id)) ? "Tout replier" : "Tout déplier";
  $("day").innerHTML = dayCompare(day, ms, refs.genLbl) + day.slice().reverse().map((m) => {
    const open = ui.open.has(m.id);
    return `<div class="dm${open ? " open" : ""}">${matchRow(m, { expand: true })}${open ? `<div class="dm-body">${matchBoards(m, refs)}
      <div class="chips"><button class="chip" data-match="${m.id}">buts, arène et détail ›</button></div></div>` : ""}</div>`;
  }).join("");
}
/* Tes moyennes du jour face à tes moyennes générales (même filtre de mode) */
function dayCompare(day, gen, genLbl) {
  const A = myAvg(day), G = myAvg(gen), withStats = (ms) => ms.filter((m) => m.g != null);
  if (!withStats(day).length) return "";
  const conv = (ms) => { const g = ms.reduce((t, m) => t + (m.g || 0), 0), sh = ms.reduce((t, m) => t + (m.sh || 0), 0); return sh ? g / sh * 100 : null; };
  const pct = (n) => n == null ? "—" : `${Math.round(n)} %`;
  const gap = (a, b, f, unit = "", low = false) => {
    if (a == null || b == null) return "<td></td>";
    const d = a - b, r = Math.round(d * 10);  // arrondi au dixième avant le signe : pas de « −0,0 »
    const txt = f === one ? (r > 0 ? "+" : r < 0 ? "−" : "±") + one(Math.abs(d)) : sign(d);
    return `<td class="${Math.abs(d) <= 0.05 ? "muted" : (d > 0) !== low ? "up" : "down"}">${txt}${unit}</td>`;
  };
  const rows = [...STAT_COLS.filter(([k]) => A[k] != null || G[k] != null).map(([k, , lbl, f, , low]) => [lbl, A[k], G[k], f, "", low]),
    ["Tirs transformés", conv(withStats(day)), conv(withStats(gen)), pct, " pts"],
    ["Victoires", rate(tally(day)), rate(tally(gen)), pct, " pts"]];
  return `<div class="sh-sec day-cmp"><h4>Tes moyennes ce jour-là</h4><div class="board-wrap"><table class="board">
    <thead><tr><th></th><th>Ce jour · ${plural(day.length, "partie", "parties")}</th><th>En général · ${esc(genLbl)}</th><th>Écart</th></tr></thead>
    <tbody>${rows.map(([lbl, a, b, f, unit, low]) => `<tr><td class="lbl">${lbl}</td><td>${f(a)}</td><td class="muted">${f(b)}</td>${gap(a, b, f === pct ? Math.round : f, unit, low)}</tr>`).join("")}</tbody>
  </table></div></div>`;
}
$("day-all").onclick = () => {
  const day = S.matches.filter((m) => inMode(m) && m.d === ui.day);
  const all = day.every((m) => ui.open.has(m.id));
  day.forEach((m) => all ? ui.open.delete(m.id) : ui.open.add(m.id));
  renderDay();
};
