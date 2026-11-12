/* Après une série de défaites (lot T6) : le taux de victoires de la partie qui suit 2, 3 ou 4 défaites d'affilée
   (dans la même session, 45 min d'écart au plus), comparé au taux habituel. Aide à savoir quand faire une pause. */
"use strict";

const STREAK_GAP_SEC = 45 * 60;

// ms triées par date croissante ; abandon = défaite ; une coupure de plus de 45 min remet la série à zéro.
function afterLosses(ms, lengths = [2, 3, 4]) {
  const decided = ms.filter((m) => m.res === "W" || m.res === "L" || m.res === "A");
  const rows = lengths.map((n) => ({ streak: n, games: 0, wins: 0 }));
  let run = 0, last = null;
  for (const m of decided) {
    if (last && (m.start || m.at) - last.at > STREAK_GAP_SEC) run = 0;
    for (const row of rows) if (run >= row.streak) { row.games++; if (m.res === "W") row.wins++; }
    run = m.res === "W" ? 0 : run + 1;
    last = m;
  }
  const all = decided.length, wins = decided.filter((m) => m.res === "W").length;
  return { overall: all ? Math.round(wins / all * 100) : null,
           rows: rows.map((r) => ({ ...r, rate: r.games ? Math.round(r.wins / r.games * 100) : null })) };
}

if (typeof module !== "undefined") module.exports = { afterLosses, STREAK_GAP_SEC };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Après une série de défaites</h2><span class="sub" id="streakloss-sub"></span></header><div id="streakloss-body"></div>`;
  document.getElementById("fatigue").closest("section").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const F = filtered().slice().sort((a, b) => a.at - b.at), r = afterLosses(F), body = document.getElementById("streakloss-body");
    document.getElementById("streakloss-sub").textContent = r.overall == null ? "" : `${r.overall} % de victoires d'habitude sur la période`;
    if (!r.rows[0].games) { body.innerHTML = `<div class="empty">Pas encore de série de deux défaites sur cette période.</div>`; return; }
    body.innerHTML = `<table class="board"><thead><tr><th>Partie suivante, après</th><th class="num">Parties</th><th class="num">Victoires</th><th class="num">Écart</th></tr></thead><tbody>${
      r.rows.filter((x) => x.games).map((x) => {
        const d = x.rate - r.overall;
        return `<tr><td class="nm">${x.streak} défaites d'affilée</td><td class="num">${fmt(x.games)}</td><td class="num">${x.rate} %</td>
          <td class="num ${d > 0 ? "up" : d < 0 ? "down" : ""}">${d > 0 ? "+" : d < 0 ? "−" : "±"}${Math.abs(d)} pts</td></tr>`;
      }).join("")}</tbody></table>
      <div class="note">Une série s'arrête après une victoire ou une coupure de plus de 45 min. Avec peu de parties, l'écart ne veut encore rien dire.</div>`;
  });
}
