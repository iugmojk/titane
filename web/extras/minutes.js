/* Quand tu marques (lot T7) : tes buts et ceux encaissés par ton équipe, minute par minute du match (5 minutes de
   temps réglementaire, puis la prolongation), d'après les buts horodatés des parties récentes. */
"use strict";

const MINUTE_BANDS = ["0-1", "1-2", "2-3", "3-4", "4-5", "prolongation"];

// gl : [secondes depuis le début, par toi, ton équipe (1/0/null), km/h]. Le chrono d'un match dure 300 s.
function goalTiming(ms) {
  const rows = MINUTE_BANDS.map((band) => ({ band, mine: 0, team: 0, against: 0 }));
  let goals = 0;
  for (const m of ms) {
    for (const g of m.gl || []) {
      const t = g[0];
      if (t == null || t < 0) continue;
      const row = rows[t >= 300 ? 5 : Math.min(4, Math.floor(t / 60))];
      if (g[2] === 1) { row.team++; if (g[1] === 1) row.mine++; }
      else if (g[2] === 0) row.against++;
      else continue;
      goals++;
    }
  }
  return { goals, rows };
}

if (typeof module !== "undefined") module.exports = { goalTiming, MINUTE_BANDS };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Quand tu marques</h2><span class="sub" id="minutes-sub"></span></header><div id="minutes-body"></div>`;
  document.getElementById("scen").closest("section").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const r = goalTiming(filtered()), body = document.getElementById("minutes-body");
    document.getElementById("minutes-sub").textContent = r.goals ? `${plural(r.goals, "but horodaté", "buts horodatés")}` : "";
    if (!r.goals) { body.innerHTML = `<div class="empty">Pas encore de but horodaté sur cette période.</div>`; return; }
    const most = Math.max(1, ...r.rows.map((x) => Math.max(x.team, x.against)));
    const bar = (n, color) => `<div style="height:7px;border-radius:4px;margin:2px 0;background:${color};width:${n ? Math.max(3, Math.round(n / most * 100)) : 0}%"></div>`;
    body.innerHTML = `<table class="board"><thead><tr><th>Minute</th><th></th><th class="num">Marqués</th><th class="num">dont toi</th><th class="num">Encaissés</th></tr></thead><tbody>${
      r.rows.map((x) => `<tr><td class="nm">${x.band === "prolongation" ? "Prolongation" : `${x.band.replace("-", " à ")} min`}</td>
        <td style="width:40%">${bar(x.team, "var(--win)")}${bar(x.against, "rgba(248,113,113,.7)")}</td>
        <td class="num">${x.team}</td><td class="num">${x.mine}</td><td class="num">${x.against}</td></tr>`).join("")}</tbody></table>
      <div class="note">Chrono du match : la minute 4 à 5 est la dernière du temps réglementaire. Seuls les buts dont le camp est connu comptent.</div>`;
  });
}
