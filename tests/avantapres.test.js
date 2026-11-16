// Avant / après (web/extras/avantapres.js) : node --test tests/avantapres.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { compareAround } = require(path.join(__dirname, "..", "web", "extras", "avantapres.js"));

// Les parties portent leur jour local `d` (comme rloverlay/stats.py), ce qui rend les tests indépendants du fuseau.
const m = (d, o = {}) => ({ d, at: Date.parse(`${d}T12:00:00`) / 1000, res: "W", ranked: true, before: 1000, after: 1010,
                            g: 1, sv: 2, sh: 3, lag: [], ...o });
const PIVOT = "2026-11-10";

test("avant/après : le jour pivot compte dans après, la veille dans avant", () => {
  const { before, after } = compareAround([m("2026-11-09"), m("2026-11-10"), m("2026-11-11")], PIVOT, 7);
  assert.deepEqual([before.games, after.games], [1, 2]);
});

test("avant/après : bornes de la durée de chaque côté", () => {
  const ms = [m("2026-11-03"), m("2026-11-02"), m("2026-11-16"), m("2026-11-17")];
  const { before, after } = compareAround(ms, PIVOT, 7);
  assert.deepEqual([before.games, after.games], [1, 1]);  // du 3 au 9 avant, du 10 au 16 après
});

test("avant/après : durée 0 = tout l'historique de chaque côté", () => {
  const ms = [m("2020-01-01"), m("2026-11-09"), m("2026-11-10"), m("2030-01-01")];
  const { before, after } = compareAround(ms, PIVOT, 0);
  assert.deepEqual([before.games, after.games], [2, 2]);
});

test("avant/après : côté vide sans taux ni moyenne (pas de NaN)", () => {
  const { before, after } = compareAround([m("2026-11-11")], PIVOT, 30, () => false);
  assert.deepEqual([before.games, before.rate, before.goals, before.saves, before.shots, before.mmr, before.lagShare],
                   [0, null, null, null, null, null, null]);
  assert.equal(after.lagShare, 0);
  assert.equal(compareAround([m("2026-11-11")], "pas une date", 7).after.games, 0);
});

test("avant/après : un abandon compte en défaite", () => {
  const ms = [m("2026-11-10"), m("2026-11-11", { res: "A" }), m("2026-11-12", { res: "L" })];
  const { after } = compareAround(ms, PIVOT, 7);
  assert.deepEqual([after.wins, after.losses, after.rate], [1, 2, 33]);
});

test("avant/après : MMR seulement en classé et avec before/after", () => {
  const { after } = compareAround([m("2026-11-10"), m("2026-11-11", { before: 1010, after: 1000 }),
    m("2026-11-12", { ranked: false, after: 1500 }), m("2026-11-13", { before: null })], PIVOT, 7);
  assert.deepEqual([after.mmr, after.rankedGames], [0, 2]);
  assert.equal(compareAround([m("2026-11-12", { ranked: false })], PIVOT, 7).after.mmr, null);
});

test("avant/après : moyennes des champs présents, part de lag par prédicat", () => {
  const ms = [m("2026-11-10", { g: 3, lag: ["x"] }), m("2026-11-11", { g: 0, sv: null }), m("2026-11-12", { g: undefined })];
  const { after } = compareAround(ms, PIVOT, 7, (x) => !!(x.lag && x.lag.length));
  assert.deepEqual([after.goals, after.saves, after.shots, after.lagShare], [1.5, 2, 3, 33]);
  assert.equal(compareAround(ms, PIVOT, 7).after.lagShare, null);  // sans prédicat
});
