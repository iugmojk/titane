/* Avant / après (lot T10) : tes résultats avant et après une date (changement de réglages, de manette, de config…).
   Le jour pivot compte dans « après ». Respecte le mode choisi et le filtre « Sans lag ». */
"use strict";

const AP_DEFAULT_DAYS_AGO = 14;

function apLocalKey(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
const apDayKey = (m) => typeof m.d === "string" ? m.d : apLocalKey(new Date((m.at || 0) * 1000));
// Numéro de jour d'une clé "AAAA-MM-JJ" (NaN si la clé est invalide) ; en UTC, donc sans effet d'heure d'été.
function apDayNum(key) {
  const p = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(key));
  return p ? Math.floor(Date.UTC(+p[1], +p[2] - 1, +p[3]) / 86400000) : NaN;
}
const apAvg = (ms, f) => {
  const v = ms.map(f).filter((x) => x != null);
  return v.length ? v.reduce((t, x) => t + x, 0) / v.length : null;
};

function sideStats(ms, isLagged) {
  const wins = ms.filter((m) => m.res === "W").length;
  const losses = ms.filter((m) => m.res === "L" || m.res === "A").length;
  const ranked = ms.filter((m) => m.ranked && m.before != null && m.after != null);
  return {
    games: ms.length, wins, losses, rate: wins + losses ? Math.round(wins / (wins + losses) * 100) : null,
    rankedGames: ranked.length, mmr: ranked.length ? ranked.reduce((t, m) => t + (m.after - m.before), 0) : null,
    goals: apAvg(ms, (m) => m.g), saves: apAvg(ms, (m) => m.sv), shots: apAvg(ms, (m) => m.sh),
    lagShare: isLagged && ms.length ? Math.round(ms.filter((m) => isLagged(m)).length / ms.length * 100) : null,
  };
}

// pivotKey : "AAAA-MM-JJ" ; days : jours de chaque côté (0 = tout l'historique de chaque côté) ;
// isLagged : prédicat optionnel (sans lui, lagShare reste null).
function compareAround(matches, pivotKey, days = 0, isLagged = null) {
  const pivot = apDayNum(pivotKey), span = days > 0 ? days : Infinity;
  const before = [], after = [];
  if (!Number.isNaN(pivot)) {
    for (const m of matches) {
      const n = apDayNum(apDayKey(m));
      if (n >= pivot && n < pivot + span) after.push(m);
      else if (n < pivot && n >= pivot - span) before.push(m);
    }
  }
  return { before: sideStats(before, isLagged), after: sideStats(after, isLagged) };
}

if (typeof module !== "undefined") module.exports = { compareAround, sideStats };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const state = { date: null, days: 30 };  // gardé tant que la page reste ouverte
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Avant / après</h2><span class="sub" id="ap-sub"></span></header>
    <div class="chips" style="align-items:center"><label class="chip">Date <input type="date" id="ap-date"></label>
      <span id="ap-days" class="chips"></span></div><div id="ap-body"></div>`;
  const week = document.getElementById("week-body");
  (week ? week.closest("section") : document.getElementById("heat").closest("section"))
    .insertAdjacentElement("afterend", card);
  const dateInput = card.querySelector("#ap-date");
  let redraw = () => {};
  dateInput.addEventListener("change", () => { state.date = dateInput.value || null; redraw(); });
  card.querySelector("#ap-days").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-days]");
    if (b) { state.days = +b.dataset.days; redraw(); }
  });
  rlExtra(() => {
    redraw = () => {
      if (!state.date) state.date = apLocalKey(new Date(Date.now() - AP_DEFAULT_DAYS_AGO * 86400000));
      dateInput.value = state.date;
      const ms = S.matches.filter((m) => inMode(m) && (!ui.clean || !isLaggy(m)));
      const { before: b, after: a } = compareAround(ms, state.date, state.days, isLaggy);
      document.getElementById("ap-days").innerHTML = [[7, "7 j"], [30, "30 j"], [0, "Tout"]].map(([d, l]) =>
        `<button class="chip" data-days="${d}"${d === state.days ? ' style="color:var(--text);border-color:var(--win)"' : ""}>${l}</button>`).join("");
      document.getElementById("ap-sub").textContent =
        `${state.days ? `${state.days} jours` : "tout l'historique"} de chaque côté${ui.mode == null ? ", tous modes" : ""}`;
      // lowerIsBetter : une hausse est une mauvaise nouvelle (lag) et s'affiche comme une baisse
      const diff = (x, y, unit = "", digits = 0, lowerIsBetter = false) => {
        if (x == null || y == null) return "";
        const d = +(x - y).toFixed(digits);
        return d === 0 ? "pareil" : `<span class="${(d > 0) !== lowerIsBetter ? "up" : "down"}">${d > 0 ? "+" : "−"}${Math.abs(d).toLocaleString("fr-FR")}${unit}</span>`;
      };
      const num = (v) => v == null ? "—" : v.toLocaleString("fr-FR", { maximumFractionDigits: 1 });
      const pct = (v) => v == null ? "—" : `${v} %`;
      const tile = (val, lbl, prev, delta) =>
        `<div class="tile"><strong>${val}</strong><span>${lbl}</span><small>avant : ${prev}${delta ? ` · ${delta}` : ""}</small></div>`;
      const body = document.getElementById("ap-body");
      if (!a.games && !b.games) {
        body.innerHTML = `<p class="faint" style="margin:10px 0 0">Aucune partie autour de cette date.</p>`;
        return;
      }
      body.innerHTML = `<div class="tiles">${
        tile(fmt(a.games), "parties après", fmt(b.games), diff(a.games, b.games))}${
        tile(pct(a.rate), "de victoires", pct(b.rate), diff(a.rate, b.rate, " pts"))}${
        tile(a.mmr == null ? "—" : sign(a.mmr), "MMR en classé", b.mmr == null ? "—" : sign(b.mmr), diff(a.mmr, b.mmr))}${
        tile(num(a.goals), "buts par partie", num(b.goals), diff(a.goals, b.goals, "", 1))}${
        tile(num(a.saves), "arrêts par partie", num(b.saves), diff(a.saves, b.saves, "", 1))}${
        tile(num(a.shots), "tirs par partie", num(b.shots), diff(a.shots, b.shots, "", 1))}${
        tile(pct(a.lagShare), "parties avec du lag", pct(b.lagShare), diff(a.lagShare, b.lagShare, " pts", 0, true))}</div>`;
    };
    redraw();
  });
}
