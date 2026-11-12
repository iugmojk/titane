/* Parties par rang (lot T3) : pour le mode classé affiché, combien de parties jouées à chaque rang et le taux de
   victoires à ce rang. Le rang d'une partie est celui du MMR d'avant la partie (seuils communautaires estimés). */
"use strict";

function rankOfMmr(mmr, thresholds) {
  let hit = null;
  for (const t of thresholds) if (mmr >= t.mmr && (!hit || t.mmr >= hit.mmr)) hit = t;
  return hit || thresholds.reduce((a, t) => (!a || t.mmr < a.mmr ? t : a), null);
}

// ms : parties d'un seul mode ; thresholds : [{tier, name, family, mmr}] ; résultat du rang le plus bas au plus haut.
function rankShare(ms, thresholds) {
  if (!thresholds || !thresholds.length) return [];
  const rows = new Map();
  for (const m of ms) {
    const mmr = m.before != null ? m.before : m.after;
    if (mmr == null) continue;
    const t = rankOfMmr(mmr, thresholds);
    const row = rows.get(t.name) || { name: t.name, family: t.family, mmr: t.mmr, games: 0, wins: 0, losses: 0 };
    row.games++;
    if (m.res === "W") row.wins++;
    else if (m.res === "L" || m.res === "A") row.losses++;
    rows.set(t.name, row);
  }
  return [...rows.values()].sort((a, b) => a.mmr - b.mmr)
    .map((r) => ({ ...r, rate: r.wins + r.losses ? Math.round(r.wins / (r.wins + r.losses) * 100) : null }));
}

if (typeof module !== "undefined") module.exports = { rankShare, rankOfMmr };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2 id="ranks-title">Parties par rang</h2><span class="sub" id="ranks-sub"></span></header><div id="ranks-body"></div>`;
  document.getElementById("curve").closest("section").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const mm = mmrMode(), body = document.getElementById("ranks-body");
    const rows = mm && mm.thresholds ? rankShare(filtered().filter((m) => m.pl === mm.id), mm.thresholds) : [];
    document.getElementById("ranks-title").textContent = mm ? `Parties par rang · ${mm.name}` : "Parties par rang";
    document.getElementById("ranks-sub").textContent = rows.length ? "rang d'après le MMR d'avant chaque partie" : "";
    if (!rows.length) { body.innerHTML = `<div class="empty">Aucune partie classée avec un MMR connu sur cette période.</div>`; return; }
    const most = Math.max(...rows.map((r) => r.games));
    body.innerHTML = `<table class="board"><thead><tr><th>Rang</th><th></th><th class="num">Parties</th><th class="num">Victoires</th></tr></thead><tbody>${
      rows.slice().reverse().map((r) => `<tr><td class="nm" style="color:${FAMILY_COLOR(r.family)}">${esc(r.name)}</td>
        <td style="width:45%"><div style="height:8px;border-radius:4px;background:${FAMILY_COLOR(r.family)};opacity:.7;width:${Math.max(3, Math.round(r.games / most * 100))}%"></div></td>
        <td class="num">${fmt(r.games)}</td><td class="num">${r.rate == null ? "—" : `${r.rate} %`}</td></tr>`).join("")}</tbody></table>
      <div class="note">Seuils de rang communautaires, approximatifs près d'une frontière.</div>`;
  });
}
