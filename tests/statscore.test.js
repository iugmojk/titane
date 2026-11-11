// Tests des calculs du panneau de statistiques (web/statscore.js). Lancés par tests/test_statscore.py,
// ou directement : node --test tests/statscore.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const core = require(path.join(__dirname, "..", "web", "statscore.js"));

const DAY = 86400;
// Lundi 2 novembre 2026, 20 h (heure locale)
const T = new Date(2026, 10, 2, 20, 0, 0).getTime() / 1000;
const match = (o = {}) => ({ res: "W", ranked: true, at: T, start: T - 300, before: 1000, after: 1009, ps: [], gl: [], ...o });

test("bilan : les abandons comptent en défaite", () => {
  const t = core.tally([match(), match({ res: "L" }), match({ res: "A" }), match({ res: null })]);
  assert.deepEqual(t, { n: 4, w: 1, l: 2 });
  assert.equal(core.rate(t), 33);
  assert.equal(core.rate({ w: 0, l: 0 }), null);
});

test("sessions : rang de chaque partie, nouvelle session après 45 min", () => {
  const ms = [match({ start: T, at: T + 300 }), match({ start: T + 400, at: T + 700 }),
    match({ start: T + 700 + 45 * 60, at: T + 3800 }), match({ start: T + 3900 + 46 * 60, at: T + 7000 })];
  core.markSessions(ms);
  assert.deepEqual(ms.map((m) => m.si), [1, 2, 3, 1]);
});

test("fatigue : la coupure la plus nette, seulement avec assez de parties", () => {
  const ms = [];
  for (let s = 0; s < 4; s++) for (let i = 1; i <= 6; i++) ms.push(match({ si: i, res: i <= 3 ? "W" : "L" }));
  const b = core.fatigueBreak(ms);
  assert.deepEqual([b.k, b.a, b.b], [3, 100, 0]);
  assert.equal(core.fatigueBreak(ms.slice(0, 6)), null);
});

test("écart de MMR : adversaires moins ton équipe, toi compris", () => {
  const m = match({ before: 1000, ps: [["a", "Pote", 1, 0, 0, 0, 0, 0, 0, 1100], ["b", "X", 0, 0, 0, 0, 0, 0, 0, 1080],
    ["c", "Y", 0, 0, 0, 0, 0, 0, 0, 1120], [null, "Bot", 0, 0, 0, 0, 0, 0, 0, null]] });
  assert.equal(core.mmrGap(m), 50);
  assert.equal(core.mmrGap({ ...m, ranked: false }), null);
  assert.equal(core.mmrGap({ ...m, ps: [["a", "Pote", 1, 0, 0, 0, 0, 0, 0, null], ...m.ps.slice(1)] }), null);  // coéquipier inconnu
});

test("scénario : remontée, avance perdue, premier but", () => {
  // 0-1, 0-2, 1-2, 2-2, 3-2 : mené de 2, remontée
  const gl = [[10, 0, 0], [50, 0, 0], [90, 1, 1], [120, 0, 1], [200, 0, 1]].map((g) => [...g, 90]);
  const s = core.scenario(match({ my: 3, opp: 2, gl }));
  assert.deepEqual([s.first, s.maxDeficit, s.maxLead, s.comeback, s.blown, s.decider], ["them", 2, 1, true, false, "us"]);
  const lost = core.scenario(match({ res: "L", my: 1, opp: 2, gl: [[5, 1, 1, null], [60, 0, 0, null], [99, 0, 0, null]] }));
  assert.deepEqual([lost.first, lost.blown, lost.comeback], ["us", true, false]);
  assert.ok(core.SCENARIOS.find(([l]) => l === "Mené de 2 buts ou plus")[1](s));
});

test("scénario écarté quand les buts ne font pas le score", () => {
  assert.equal(core.scenario(match({ my: 2, opp: 0, gl: [[10, 1, 1, 90]] })), null);           // un but manque
  assert.equal(core.scenario(match({ my: 1, opp: 0, gl: [[10, 1, null, 90]] })), null);        // camp inconnu
  assert.equal(core.scenario(match({ my: 0, opp: 0, gl: [] })), null);                         // 0-0 : rien à raconter
});

test("tranche horaire et jour : la nuit compte pour la veille", () => {
  assert.equal(core.HOUR_BANDS[core.hourBand(match())][2], "18 h – 21 h");
  assert.equal(core.WEEKDAYS[core.weekday(match())], "Lundi");
  const late = match({ start: T + 5 * 3600 });  // mardi 1 h
  assert.equal(core.HOUR_BANDS[core.hourBand(late)][3], "la nuit");
  assert.equal(core.WEEKDAYS[core.weekday(late)], "Lundi");
  assert.equal(core.WEEKDAYS[core.weekday(match({ start: T + DAY + 15 * 3600 }))], "Mercredi");
});

test("groupe : seul, en groupe, partenaires reconnaissables", () => {
  const mate = (id) => [id, id, 1, 0, 0, 0, 0, 0, 0, null];
  assert.equal(core.partyKind(match({ pt: null })), null);
  assert.equal(core.partyKind(match({ pt: 1 })), "solo");
  assert.equal(core.partyKind(match({ pt: 0 })), "group");
  assert.deepEqual(core.partyMates(match({ pt: 2, ps: [mate("a")] })), ["a"]);
  assert.deepEqual(core.partyMates(match({ pt: 0, ps: [mate("a")] })), ["a"]);            // 2v2, taille inconnue
  assert.deepEqual(core.partyMates(match({ pt: 2, ps: [mate("a"), mate("b")] })), []);    // 3v3 : lequel ?
  assert.deepEqual(core.partyMates(match({ pt: 3, ps: [mate("a"), mate("b")] })), ["a", "b"]);
  assert.deepEqual(core.partyMates(match({ pt: 1, ps: [mate("a")] })), []);
});

test("regroupement : clés null écartées, ordre conservé", () => {
  const g = core.groupBy([match({ ab: "Mannfield" }), match({ ab: null }), match({ ab: "Neo Tokyo" }), match({ ab: "Mannfield" })], (m) => m.ab);
  assert.deepEqual([...g.keys()], ["Mannfield", "Neo Tokyo"]);
  assert.equal(g.get("Mannfield").length, 2);
});

test("musique : avec ou sans, artiste le plus écouté, morceaux entendus", () => {
  const m = match({ mu: [["Kavinsky", "Nightcall", 150], ["Justice", "Genesis", 90], ["Kavinsky", "Odd Look", 30], [null, null, 60]] });
  const x = core.musicOf(m);
  assert.deepEqual([x.kind, x.artist], ["music", "Kavinsky"]);
  assert.deepEqual(x.tracks, ["Kavinsky – Nightcall", "Justice – Genesis"]);  // moins d'une minute : écarté
  assert.equal(core.musicOf(match({ mu: [[null, null, 300], ["A", "B", 100]] })).kind, "silence");
  assert.equal(core.musicOf(match({ mu: null })), null);
  assert.equal(core.musicOf(match({ mu: [] })), null);
});

test("replays : les durées s'additionnent avant le calcul des parts", () => {
  const rp = (o = {}) => ({ bt: 300, bc: 1000, bu: 900, bi: 15000, b0: 30, b100: 15, big: 12, small: 40, stolen: 3, over: 100,
    mt: 300, dist: 4500, ss: 45, gr: 180, la: 100, ha: 20, d3: 100, n3: 120, o3: 80, bb: 200, fb: 60, lb: 40, back: 100, pt: 300, ...o });
  assert.equal(core.replaySummary([match(), match({ rp: null })]), null);
  const s = core.replaySummary([match({ rp: rp() }), match(), match({ rp: rp({ bt: 100, bc: 600, b0: 50 }) })]);
  assert.equal(s.n, 2);
  assert.equal(s.bpm, 240);          // 1 600 de boost en 400 s
  assert.equal(s.empty, 20);         // 80 s à sec sur 400
  assert.equal(s.avg, 75);
  assert.equal(s.speed, 54);         // 9 000 m en 600 s
  assert.equal(s.supersonic, 15);
  assert.equal(s.air, 40);
  assert.deepEqual([s.def, s.mid, s.off], [33, 40, 27]);
  assert.equal(s.behind, 67);
  assert.equal(s.big, 12);
});

test("prévision de rang : date au rythme des 30 derniers jours", () => {
  const th = [{ name: "Diamond II", family: "diamond", mmr: 1000 }, { name: "Diamond III", family: "diamond", mmr: 1060 },
    { name: "Champion I", family: "champion", mmr: 1140 }];
  // Un relevé avant la fenêtre (980), puis 20 parties en 20 jours : +2 MMR par partie, une partie par jour
  const pts = [[T - 40 * DAY, 980, 0], ...Array.from({ length: 20 }, (_, i) => [T - (19 - i) * DAY, 982 + 2 * i, 0])];
  const f = core.rankForecast(pts, th, T);
  assert.equal(f.next, "Diamond III");
  assert.equal(f.gap, 40);                 // 1020 → 1060
  assert.equal(f.games, 20);
  assert.equal(f.perGame, 2);
  assert.equal(f.gamesLeft, 20);
  assert.ok(Math.abs(f.perDay - 20 / 30) < 1e-9);
  assert.equal(Math.round((f.eta - T) / DAY), 30);
});

test("prévision de rang : pas de date sans tendance ni assez de parties", () => {
  const th = [{ name: "Diamond III", family: "diamond", mmr: 1060 }];
  const flat = Array.from({ length: 12 }, (_, i) => [T - i * DAY, i % 2 ? 1001 : 999, 0]).reverse();
  assert.equal(core.rankForecast(flat, th, T).reason, "stable");
  const down = Array.from({ length: 12 }, (_, i) => [T - (11 - i) * DAY, 1040 - 3 * i, 0]);
  assert.equal(core.rankForecast(down, th, T).reason, "baisse");
  const few = Array.from({ length: 5 }, (_, i) => [T - (4 - i) * DAY, 1000 + 5 * i, 0]);
  const r = core.rankForecast(few, th, T);
  assert.equal(r.reason, "peu");
  assert.equal(r.gap, 40);
  const slow = Array.from({ length: 12 }, (_, i) => [T - (11 - i) * 2.5 * DAY, 1000 + 0.6 * i, 0]);
  assert.equal(core.rankForecast(slow, [{ name: "Champion I", family: "champion", mmr: 1400 }], T).reason, "loin");
});

test("prévision de rang : sommet atteint ou données absentes", () => {
  assert.deepEqual(core.rankForecast([[T, 2000, 0]], [{ name: "Grand Champion III", mmr: 1900 }], T), { top: true });
  assert.equal(core.rankForecast([], [{ mmr: 1 }], T), null);
  assert.equal(core.rankForecast([[T, 1000, 0]], null, T), null);
});
