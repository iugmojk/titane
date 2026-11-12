/* Cette semaine et la précédente (lot T2) : les 7 derniers jours comparés aux 7 d'avant, pour le mode choisi
   (indépendant du filtre de période, qui ne servirait pas ici). */
"use strict";

const WEEK_SEC = 7 * 86400;

function weekStats(ms) {
  const wins = ms.filter((m) => m.res === "W").length;
  const losses = ms.filter((m) => m.res === "L" || m.res === "A").length;
  const mmr = ms.filter((m) => m.ranked && m.before != null && m.after != null).reduce((t, m) => t + (m.after - m.before), 0);
  const seconds = ms.reduce((t, m) => t + Math.max(0, (m.at || 0) - (m.start || m.at || 0)), 0);
  const goals = ms.filter((m) => m.g != null);
  return { games: ms.length, wins, losses, rate: wins + losses ? Math.round(wins / (wins + losses) * 100) : null,
           mmr, seconds, goals: goals.length ? goals.reduce((t, m) => t + m.g, 0) / goals.length : null };
}

function weekCompare(ms, now) {
  return { current: weekStats(ms.filter((m) => m.at > now - WEEK_SEC && m.at <= now)),
           previous: weekStats(ms.filter((m) => m.at > now - 2 * WEEK_SEC && m.at <= now - WEEK_SEC)) };
}

if (typeof module !== "undefined") module.exports = { weekCompare, weekStats };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Cette semaine et la précédente</h2><span class="sub" id="week-sub"></span></header><div id="week-body"></div>`;
  document.getElementById("heat").closest("section").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const ms = S.matches.filter((m) => inMode(m) && (!ui.clean || !isLaggy(m)));
    const { current: c, previous: p } = weekCompare(ms, Date.now() / 1000);
    document.getElementById("week-sub").textContent = `7 derniers jours contre les 7 d'avant${ui.mode == null ? ", tous modes" : ""}`;
    const diff = (a, b, unit = "", digits = 0) => {
      if (a == null || b == null) return "";
      const d = +(a - b).toFixed(digits);
      return d === 0 ? "comme avant" : `<span class="${d > 0 ? "up" : "down"}">${d > 0 ? "+" : "−"}${Math.abs(d).toLocaleString("fr-FR")}${unit}</span> par rapport à avant`;
    };
    const tile = (val, lbl, sub) => `<div class="tile"><strong>${val}</strong><span>${lbl}</span><small>${sub || "&nbsp;"}</small></div>`;
    document.getElementById("week-body").innerHTML = `<div class="tiles" style="margin-top:0">${
      tile(fmt(c.games), "parties", diff(c.games, p.games))}${
      tile(c.rate == null ? "—" : `${c.rate} %`, "de victoires", diff(c.rate, p.rate, " pts"))}${
      tile(sign(c.mmr), "MMR en classé", p.games ? `${sign(p.mmr)} la semaine d'avant` : "")}${
      tile(c.seconds ? duration(c.seconds) : "—", "en partie", p.seconds ? `${duration(p.seconds)} la semaine d'avant` : "")}</div>`;
  });
}
