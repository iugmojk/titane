"use strict";
/* Calculs du panneau de statistiques, sans affichage : testés à part (tests/statscore.test.js, avec Node).
   Une partie est un élément de S.matches (voir rloverlay/stats.py) : res, ranked, before, after, ps, gl, lag…
   Les heures sont celles du fuseau du navigateur (celui du PC). */

const isLoss = (m) => m.res === "L" || m.res === "A";
const avgOf = (xs) => { const v = xs.filter((x) => x != null); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
const tally = (ms) => ({ n: ms.length, w: ms.filter((m) => m.res === "W").length, l: ms.filter(isLoss).length });
const rate = (t) => t.w + t.l ? Math.round(t.w / (t.w + t.l) * 100) : null;
/* Partie perturbée par le lag (voir lag_reasons côté Python) ; une partie non mesurée ne l'est pas */
const isLaggy = (m) => !!(m.lag && m.lag.length);
/* Variation moyenne de MMR par partie classée */
const avgDelta = (ms) => avgOf(ms.map((m) => m.ranked && m.before != null && m.after != null ? m.after - m.before : null));
/* Regroupe des parties par clé (les clés null sont écartées), dans l'ordre de première apparition */
function groupBy(ms, key) {
  const out = new Map();
  for (const m of ms) { const k = key(m); if (k == null) continue; if (!out.has(k)) out.set(k, []); out.get(k).push(m); }
  return out;
}

/* ------------------------------------------------------------------------------ sessions -- */
const SESSION_GAP = 45 * 60;  // deux parties plus espacées que ça : nouvelle session
/* Rang de chaque partie dans sa session (m.si, 1 = première), sur des parties triées par date */
function markSessions(matches) {
  let prev = null;
  for (const m of matches) { m.si = prev && (m.start || m.at) - prev.at <= SESSION_GAP ? prev.si + 1 : 1; prev = m; }
}
const FATIGUE_BANDS = [[1, 1], [2, 2], [3, 3], [4, 4], [5, 5], [6, 7], [8, 10], [11, Infinity]];
/* Coupure la plus nette : la k-ième partie après laquelle le taux de victoires baisse le plus, avec au moins
   `min` parties de chaque côté. null sans assez de parties. */
function fatigueBreak(ms, min = 8) {
  let best = null;
  for (let k = 2; k <= 12; k++) {
    const a = ms.filter((m) => m.si <= k), b = ms.filter((m) => m.si > k);
    if (a.length < min || b.length < min) continue;
    const ra = rate(tally(a)), rb = rate(tally(b));
    if (ra == null || rb == null) continue;
    if (!best || ra - rb > best.drop) best = { k, drop: ra - rb, a: ra, b: rb, n: b.length };
  }
  return best;
}

/* -------------------------------------------------------------------------- écart de MMR -- */
/* MMR moyen des adversaires moins celui de ton équipe (toi compris). Parties classées seulement : le MMR des
   autres joueurs est celui du mode joué, comparable au tien. null si un coéquipier ou tous les adversaires
   sont inconnus. */
function mmrGap(m) {
  if (!m.ranked || m.before == null || !m.ps) return null;
  const mates = m.ps.filter((r) => r[2] === 1), opp = m.ps.filter((r) => r[2] === 0 && r[9] != null).map((r) => r[9]);
  if (!opp.length || mates.some((r) => r[9] == null)) return null;
  return avgOf(opp) - avgOf([m.before, ...mates.map((r) => r[9])]);
}
const GAP_BANDS = [[50, Infinity, "Bien plus forts"], [15, 50, "Plus forts"], [-15, 15, "À ta hauteur"],
  [-50, -15, "Plus faibles"], [-Infinity, -50, "Bien plus faibles"]];

/* ------------------------------------------------------------------- scénario de la partie -- */
/* Déroulé du score d'après les buts (m.gl : [secondes, par toi, ton équipe 1 / adversaires 0, km/h]).
   null si un but n'a pas de camp ou si les buts enregistrés ne font pas le score final (partie rejointe en
   cours, but manqué) : mieux vaut écarter la partie que raconter un faux scénario. */
function scenario(m) {
  const gl = m.gl || [];
  if (!gl.length || gl.some((g) => g[2] == null)) return null;
  const us = gl.filter((g) => g[2] === 1).length, them = gl.length - us;
  if (m.my == null || us !== m.my || them !== m.opp) return null;
  let a = 0, b = 0, lead = 0, deficit = 0, ties = 0;
  for (const g of gl) {
    if (g[2] === 1) a++; else b++;
    lead = Math.max(lead, a - b); deficit = Math.max(deficit, b - a);
    if (a === b) ties++;
  }
  return {
    first: gl[0][2] === 1 ? "us" : "them", maxLead: lead, maxDeficit: deficit, ties,
    comeback: m.res === "W" && deficit >= 1,          // gagnée après avoir été mené
    blown: isLoss(m) && lead >= 1,                    // perdue après avoir mené
    decider: gl[gl.length - 1][2] === 1 ? "us" : "them",  // dernier but de la partie
  };
}
/* [libellé, condition sur le scénario] : chaque ligne de la carte « Scénario des parties » */
const SCENARIOS = [
  ["Tu marques le premier", (s) => s.first === "us"],
  ["Tu encaisses le premier", (s) => s.first === "them"],
  ["Mené d'un but au moins", (s) => s.maxDeficit >= 1],
  ["Mené de 2 buts ou plus", (s) => s.maxDeficit >= 2],
  ["Devant d'un but au moins", (s) => s.maxLead >= 1],
  ["Devant de 2 buts ou plus", (s) => s.maxLead >= 2],
];

/* ------------------------------------------------------------------- moments de la semaine -- */
// [de, à, libellé de la ligne, nom dans une phrase]
const HOUR_BANDS = [[6, 12, "6 h – 12 h", "le matin"], [12, 18, "12 h – 18 h", "l'après-midi"],
  [18, 21, "18 h – 21 h", "en début de soirée"], [21, 24, "21 h – minuit", "en soirée"], [0, 6, "minuit – 6 h", "la nuit"]];
const WEEKDAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"];
/* Tranche horaire du début de la partie (index dans HOUR_BANDS) */
function hourBand(m) {
  const h = new Date((m.start || m.at) * 1000).getHours();
  return HOUR_BANDS.findIndex(([lo, hi]) => h >= lo && h < hi);
}
/* Jour de la semaine du début de la partie, lundi = 0. Après minuit et avant 6 h, la soirée de la veille. */
function weekday(m) {
  const d = new Date((m.start || m.at) * 1000);
  if (d.getHours() < 6) d.setDate(d.getDate() - 1);
  return (d.getDay() + 6) % 7;
}

/* ------------------------------------------------------------------------- seul / groupe -- */
/* "solo", "group" ou null (inconnu : partie d'avant la mesure, partie privée) */
const partyKind = (m) => m.pt == null ? null : m.pt === 1 ? "solo" : "group";
/* Coéquipiers du groupe, quand on peut les reconnaître : toute l'équipe (groupe de la taille de l'équipe, ou
   taille inconnue en 2v2). Sinon (groupe de 2 en 3v3…) on ne sait pas lequel : liste vide. */
function partyMates(m) {
  if (partyKind(m) !== "group") return [];
  const mates = (m.ps || []).filter((r) => r[2] === 1 && r[0]);
  const team = mates.length + 1;
  return m.pt === team || (m.pt === 0 && team === 2) ? mates.map((r) => r[0]) : [];
}

/* ------------------------------------------------------------------------------- musique -- */
/* Musique d'une partie (m.mu : [artiste, titre, secondes], artiste et titre null = sans musique).
   null si elle n'a pas été relevée. kind : "music" quand la musique couvre au moins la moitié du temps relevé ;
   artist : l'artiste le plus écouté de la partie ; tracks : morceaux écoutés au moins MIN_TRACK_SEC. */
const MIN_TRACK_SEC = 60;
function musicOf(m) {
  if (!m.mu || !m.mu.length) return null;
  const total = m.mu.reduce((t, x) => t + x[2], 0), heard = m.mu.filter((x) => x[0] != null || x[1] != null);
  const played = heard.reduce((t, x) => t + x[2], 0);
  const byArtist = new Map();
  for (const [a, , s] of heard) if (a) byArtist.set(a, (byArtist.get(a) || 0) + s);
  const artist = [...byArtist].sort((x, y) => y[1] - x[1])[0];
  return {
    kind: total && played * 2 >= total ? "music" : "silence",
    artist: artist ? artist[0] : null,
    tracks: heard.filter((x) => x[2] >= MIN_TRACK_SEC).map(([a, t]) => `${a || "?"} – ${t || "?"}`),
  };
}

/* Boost, vitesse et placement sur les parties qui ont un replay (m.rp : durées en secondes, boost sur 100,
   distance en mètres). Les durées sont additionnées avant de calculer les parts : une longue partie pèse
   plus qu'une courte. null sans aucun replay. */
function replaySummary(ms) {
  const rs = ms.map((m) => m.rp).filter(Boolean);
  if (!rs.length) return null;
  const sum = (k) => rs.reduce((t, r) => t + (r[k] || 0), 0);
  const pct = (a, b) => b ? Math.round(a / b * 100) : null;
  const per = (a, b) => b ? a / b : null;
  const bt = sum("bt"), mt = sum("mt"), thirds = sum("d3") + sum("n3") + sum("o3"), ball = sum("bb") + sum("fb") + sum("lb");
  const ground = sum("gr"), air = sum("la") + sum("ha");
  return {
    n: rs.length,
    bpm: per(sum("bc"), bt / 60), used: per(sum("bu"), bt / 60), avg: per(sum("bi"), bt),
    empty: pct(sum("b0"), bt), full: pct(sum("b100"), bt), wasted: pct(sum("over"), sum("bc")),
    big: sum("big") / rs.length, small: sum("small") / rs.length, stolen: sum("stolen") / rs.length,
    speed: mt ? sum("dist") / mt * 3.6 : null, supersonic: pct(sum("ss"), mt), air: pct(air, ground + air),
    def: pct(sum("d3"), thirds), mid: pct(sum("n3"), thirds), off: pct(sum("o3"), thirds),
    behind: pct(sum("bb"), ball), back: pct(sum("back"), sum("pt")),
  };
}

/* Prévision du prochain rang d'un mode classé, au rythme récent. pts : relevés [instant (s), MMR, approx]
   triés ; thresholds : bas de chaque rang (estimations communautaires, comme le reste de l'app).
   Rythme = MMR gagné par partie et parties par jour sur les FORECAST_DAYS derniers jours ; pas de date
   si la tendance ne monte pas ou s'il y a trop peu de parties pour dire quoi que ce soit. */
const FORECAST_DAYS = 30, FORECAST_MIN_GAMES = 10, FORECAST_MIN_GAIN = 0.5, FORECAST_MAX_DAYS = 365;
function rankForecast(pts, thresholds, now) {
  if (!pts || !pts.length || !thresholds || !thresholds.length) return null;
  const current = pts[pts.length - 1][1];
  const next = thresholds.filter((t) => t.mmr > current).sort((a, b) => a.mmr - b.mmr)[0];
  if (!next) return { top: true };
  const out = { next: next.name, family: next.family, nextMmr: next.mmr, gap: Math.ceil(next.mmr - current) };
  const t0 = now - FORECAST_DAYS * 86400;
  const recent = pts.filter((p) => p[0] >= t0);
  const before = pts.filter((p) => p[0] < t0);
  const base = before.length ? before[before.length - 1] : recent[0];
  out.games = recent.length;
  if (recent.length < FORECAST_MIN_GAMES) return { ...out, reason: "peu" };
  const span = Math.max(1, Math.min(FORECAST_DAYS, (now - (before.length ? t0 : recent[0][0])) / 86400));
  // Sans relevé avant la fenêtre, le premier relevé récent sert de départ : une partie de moins compte.
  out.perGame = (current - base[1]) / (recent.length - (before.length ? 0 : 1));
  out.perDay = recent.length / span;
  if (out.perGame < FORECAST_MIN_GAIN) return { ...out, reason: out.perGame <= -FORECAST_MIN_GAIN ? "baisse" : "stable" };
  out.gamesLeft = Math.ceil(out.gap / out.perGame);
  const days = out.gamesLeft / out.perDay;
  if (days > FORECAST_MAX_DAYS) return { ...out, reason: "loin" };
  out.eta = now + days * 86400;
  return out;
}

if (typeof module !== "undefined") {
  module.exports = { isLoss, avgOf, tally, rate, isLaggy, avgDelta, groupBy, SESSION_GAP, markSessions, FATIGUE_BANDS,
    fatigueBreak, mmrGap, GAP_BANDS, scenario, SCENARIOS, HOUR_BANDS, WEEKDAYS, hourBand, weekday, partyKind, partyMates,
    MIN_TRACK_SEC, musicOf, replaySummary, FORECAST_DAYS, rankForecast };
}
