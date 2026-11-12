/* Records (lot T4) : ta meilleure partie pour chaque stat (buts, passes, arrêts, tirs, démolitions, score), le plus
   gros gain de MMR en une partie et la journée la plus chargée, sur la période et le mode affichés. */
"use strict";

const RECORD_STATS = [["g", "buts"], ["as", "passes décisives"], ["sv", "arrêts"], ["sh", "tirs"], ["dm", "démolitions"],
                      ["sc", "points de score"]];

function bestBy(ms, value) {
  let best = null;
  for (const m of ms) {
    const v = value(m);
    if (v == null || !Number.isFinite(v)) continue;
    if (!best || v > best.value || (v === best.value && m.at > best.match.at)) best = { value: v, match: m };
  }
  return best;
}

function records(ms) {
  const out = {};
  for (const [k] of RECORD_STATS) out[k] = bestBy(ms, (m) => (m[k] == null ? null : m[k]));
  out.mmr = bestBy(ms, (m) => (m.ranked && m.before != null && m.after != null ? m.after - m.before : null));
  const days = new Map();
  for (const m of ms) if (m.d) days.set(m.d, (days.get(m.d) || 0) + 1);
  let busiest = null;
  for (const [d, n] of days) if (!busiest || n > busiest.games || (n === busiest.games && d > busiest.day)) busiest = { day: d, games: n };
  out.day = busiest;
  return out;
}

if (typeof module !== "undefined") module.exports = { records, RECORD_STATS };

if (typeof document !== "undefined" && typeof rlExtra === "function") {
  const card = document.createElement("section");
  card.className = "card";
  card.innerHTML = `<header><h2>Records</h2><span class="sub" id="rec-sub"></span></header><div class="tiles" id="rec-body" style="margin-top:0"></div>`;
  document.getElementById("perf").closest("section").insertAdjacentElement("afterend", card);
  rlExtra(() => {
    const F = filtered(), r = records(F), body = document.getElementById("rec-body");
    document.getElementById("rec-sub").textContent = F.length ? `meilleure partie${ui.period ? ` des ${ui.period} derniers jours` : ""}` : "";
    if (!F.length) { body.innerHTML = `<div class="empty">Aucune partie sur cette période.</div>`; return; }
    const when = (m) => dayLabel(m.d, { day: "numeric", month: "long" });
    const tile = (best, label, show = fmt) => best
      ? `<div class="tile" data-match="${best.match.id}" title="Voir la partie"><strong>${show(best.value)}</strong><span>${label}</span><small>${when(best.match)}</small></div>`
      : `<div class="tile"><strong>—</strong><span>${label}</span><small>pas encore mesuré</small></div>`;
    body.innerHTML = RECORD_STATS.map(([k, label]) => tile(r[k], label)).join("")
      + tile(r.mmr, "MMR gagnés en une partie", sign)
      + (r.day ? `<div class="tile" data-day="${r.day.day}"><strong>${plural(r.day.games, "partie", "parties")}</strong><span>journée la plus chargée</span><small>${dayLabel(r.day.day, { day: "numeric", month: "long" })}</small></div>` : "");
  });
}
