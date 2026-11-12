/* Matchs serrés ou larges (lot T8) : taux de victoires selon l'écart final (1 but, 2 buts, 3 buts ou plus), et part
   des prolongations dans les matchs à un but. Seulement les parties au score connu. */
"use strict";

function marginStats(ms) {
  const bands = [{ key: "1", label: "à un but d'écart", games: 0, wins: 0, ot: 0 },
                 { key: "2", label: "à deux buts d'écart", games: 0, wins: 0, ot: 0 },
                 { key: "3+", label: "à trois buts ou plus", games: 0, wins: 0, ot: 0 }];
  for (const m of ms) {
    if (m.my == null || m.opp == null || m.my === m.opp || (m.res !== "W" && m.res !== "L" && m.res !== "A")) continue;
    const b = bands[Math.min(3, Math.abs(m.my - m.opp)) - 1];
    b.games++;
    if (m.res === "W") b.wins++;
    if (m.ot) b.ot++;
  }
  return bands.map((b) => ({ ...b, rate: b.games ? Math.round(b.wins / b.games * 100) : null }));
}

if (typeof module !== "undefined") module.exports = { marginStats };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Matchs serrés ou larges</h2><span class="sub" id="margin-sub"></span></header><div class="tiles" id="margin-body" style="margin-top:0;grid-template-columns:repeat(3,minmax(0,1fr))"></div>`;
  document.getElementById("gap").closest("section").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const rows = marginStats(filtered()), total = rows.reduce((t, r) => t + r.games, 0), body = document.getElementById("margin-body");
    document.getElementById("margin-sub").textContent = total ? `${plural(total, "partie", "parties")} au score connu` : "";
    if (!total) { body.innerHTML = `<div class="empty">Aucune partie au score connu sur cette période.</div>`; return; }
    body.innerHTML = rows.map((r) => `<div class="tile"><strong>${r.rate == null ? "—" : `${r.rate} %`}</strong><span>de victoires ${r.label}</span>
      <small>${plural(r.games, "partie", "parties")}${r.key === "1" && r.ot ? ` · ${r.ot} en prolongation` : ""}</small></div>`).join("");
  });
}
