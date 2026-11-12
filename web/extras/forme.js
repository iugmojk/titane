/* Forme récente (lot T1) : les 20 dernières parties du mode choisi, de la plus ancienne à la plus récente,
   et le taux de victoires sur ces parties comparé à celui de la période affichée. */
"use strict";

const FORM_GAMES = 20;

// ms triées par date croissante ; abandon = défaite, partie sans résultat ignorée.
function recentForm(ms, n = FORM_GAMES) {
  const decided = ms.filter((m) => m.res === "W" || m.res === "L" || m.res === "A");
  const last = decided.slice(-n);
  const wins = last.filter((m) => m.res === "W").length;
  const all = decided.filter((m) => m.res === "W").length;
  const rate = last.length ? Math.round(wins / last.length * 100) : null;
  const overall = decided.length ? Math.round(all / decided.length * 100) : null;
  return { results: last.map((m) => (m.res === "W" ? "W" : "L")), wins, losses: last.length - wins, rate, overall,
           delta: rate != null && overall != null && decided.length > last.length ? rate - overall : null };
}

if (typeof module !== "undefined") module.exports = { recentForm, FORM_GAMES };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Forme récente</h2><span class="sub" id="form-sub"></span></header><div id="form-body"></div>`;
  document.getElementById("kpis").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const F = filtered().slice().sort((a, b) => a.at - b.at);
    const f = recentForm(F);
    document.getElementById("form-sub").textContent = f.results.length
      ? `${plural(f.results.length, "dernière partie", "dernières parties")}${ui.mode == null ? ", tous modes" : ""}` : "";
    const body = document.getElementById("form-body");
    if (!f.results.length) { body.innerHTML = `<div class="empty">Aucune partie sur cette période.</div>`; return; }
    const dots = f.results.map((r) => `<i title="${r === "W" ? "Victoire" : "Défaite"}" style="display:inline-block;width:14px;height:14px;border-radius:50%;margin:0 3px 3px 0;background:${r === "W" ? "var(--win)" : "rgba(248,113,113,.75)"}"></i>`).join("");
    const trend = f.delta == null ? "" : f.delta > 0 ? ` <span class="up">+${f.delta} pts</span> par rapport à la période`
      : f.delta < 0 ? ` <span class="down">−${-f.delta} pts</span> par rapport à la période` : " comme sur la période";
    body.innerHTML = `<div style="margin:2px 0 8px">${dots}</div>
      <div class="note" style="margin-top:4px"><b>${f.wins}V · ${f.losses}D</b>, ${f.rate} % de victoires${trend}. La plus récente est à droite.</div>`;
  });
}
