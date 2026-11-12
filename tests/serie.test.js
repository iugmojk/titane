// Après une série de défaites (web/extras/serie.js) : node --test tests/serie.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { afterLosses } = require(path.join(__dirname, "..", "web", "extras", "serie.js"));

const seq = (s, gapAt = -1) => [...s].map((r, i) => {
  const at = i * 600 + (gapAt >= 0 && i >= gapAt ? 3 * 3600 : 0);
  return { res: r, at, start: at - 300 };
});

test("série : partie suivant 2, 3 ou 4 défaites, abandon = défaite", () => {
  const r = afterLosses(seq("LLWLAL" + "LW"));
  // L L W L A L L W : après 2 défaites ou plus, parties 2 (W), 5 (L), 6 (L) et 7 (W) ; après 3 : 6 et 7 ; après 4 : 7
  assert.deepEqual(r.rows.map((x) => [x.streak, x.games, x.wins]), [[2, 4, 2], [3, 2, 1], [4, 1, 1]]);
  assert.equal(r.overall, 25);
});

test("série : une coupure de plus de 45 min remet le compte à zéro", () => {
  const r = afterLosses(seq("LLW", 2));
  assert.equal(r.rows[0].games, 0);
  assert.equal(afterLosses([]).overall, null);
});
