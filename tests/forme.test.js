// Forme récente (web/extras/forme.js) : node --test tests/forme.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { recentForm } = require(path.join(__dirname, "..", "web", "extras", "forme.js"));

const games = (s) => [...s].map((r, i) => ({ res: r === "?" ? null : r, at: i }));

test("forme : les n dernières parties, abandon compté en défaite, sans résultat ignorée", () => {
  const f = recentForm(games("WWLA?W"), 4);
  assert.deepEqual(f.results, ["W", "L", "L", "W"]);
  assert.equal(f.wins, 2);
  assert.equal(f.losses, 2);
  assert.equal(f.rate, 50);
});

test("forme : écart avec la période seulement s'il y a plus de parties que la fenêtre", () => {
  assert.equal(recentForm(games("LLLLWWWW"), 4).delta, 100 - 50);
  assert.equal(recentForm(games("WL"), 4).delta, null);
  assert.equal(recentForm([], 4).rate, null);
});
