/* Mois par mois (lot T5) : sur les 12 derniers mois joués du mode choisi, parties, taux de victoires, MMR en fin
   de mois (dernier relevé du mois, mode classé) et son évolution. Indépendant du filtre de période. */
"use strict";

const MONTHS_SHOWN = 12;

function monthKey(sec) {
  const d = new Date(sec * 1000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

// ms : parties ; pts : relevés [instant, MMR, approx] du mode classé (peut être vide) ; plus récent d'abord.
function monthly(ms, pts = [], limit = MONTHS_SHOWN) {
  const rows = new Map();
  const row = (k) => rows.get(k) || rows.set(k, { month: k, games: 0, wins: 0, losses: 0, mmr: null }).get(k);
  for (const m of ms) {
    const r = row(monthKey(m.at));
    r.games++;
    if (m.res === "W") r.wins++;
    else if (m.res === "L" || m.res === "A") r.losses++;
  }
  for (const p of pts.slice().sort((a, b) => a[0] - b[0])) {
    const k = monthKey(p[0]);
    if (rows.has(k) || ms.length === 0) row(k).mmr = p[1];  // dernier relevé du mois
  }
  const sorted = [...rows.values()].sort((a, b) => (a.month < b.month ? -1 : 1));
  let previous = null;
  for (const r of sorted) {
    r.rate = r.wins + r.losses ? Math.round(r.wins / (r.wins + r.losses) * 100) : null;
    r.delta = r.mmr != null && previous != null ? r.mmr - previous : null;
    if (r.mmr != null) previous = r.mmr;
  }
  return sorted.reverse().slice(0, limit);
}

if (typeof module !== "undefined") module.exports = { monthly, monthKey };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Mois par mois</h2><span class="sub" id="months-sub"></span></header><div id="months-body"></div>`;
  document.getElementById("mode-rows").closest("section").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const mm = mmrMode(), body = document.getElementById("months-body");
    const ms = S.matches.filter((m) => inMode(m) && (!ui.clean || !isLaggy(m)));
    const pts = mm && mm.thresholds ? (S.points[mm.id] || []) : [];
    const rows = monthly(ms, pts);
    document.getElementById("months-sub").textContent = rows.length
      ? `${ui.mode == null ? "tous modes" : esc(mm ? mm.name : "")}${pts.length && mm ? ` · MMR ${mm.name}` : ""}` : "";
    if (!rows.length) { body.innerHTML = `<div class="empty">Aucune partie enregistrée.</div>`; return; }
    const label = (k) => new Date(`${k}-01T12:00:00`).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
    body.innerHTML = `<table class="board"><thead><tr><th>Mois</th><th class="num">Parties</th><th class="num">Victoires</th><th class="num">MMR fin de mois</th><th class="num">Évolution</th></tr></thead><tbody>${
      rows.map((r) => `<tr><td class="nm">${label(r.month)}</td><td class="num">${fmt(r.games)}</td>
        <td class="num">${r.rate == null ? "—" : `${r.rate} %`}</td><td class="num">${r.mmr == null ? "—" : fmt(r.mmr)}</td>
        <td class="num ${r.delta > 0 ? "up" : r.delta < 0 ? "down" : ""}">${r.delta == null ? "—" : sign(r.delta)}</td></tr>`).join("")}</tbody></table>`;
  });
}
