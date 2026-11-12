// Mois par mois (web/extras/mois.js) : node --test tests/mois.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { monthly, monthKey } = require(path.join(__dirname, "..", "web", "extras", "mois.js"));

const at = (y, mo, d) => new Date(y, mo - 1, d, 20).getTime() / 1000;

test("mois : parties, taux, MMR de fin de mois et évolution, plus récent d'abord", () => {
  const ms = [{ at: at(2026, 9, 3), res: "W" }, { at: at(2026, 9, 20), res: "L" },
              { at: at(2026, 10, 5), res: "W" }, { at: at(2026, 11, 2), res: "A" }];
  const pts = [[at(2026, 9, 3), 1000, 0], [at(2026, 9, 20), 990, 0], [at(2026, 10, 5), 1015, 0], [at(2026, 11, 2), 1007, 0]];
  const rows = monthly(ms, pts);
  assert.deepEqual(rows.map((r) => [r.month, r.games, r.rate, r.mmr, r.delta]),
    [["2026-11", 1, 0, 1007, -8], ["2026-10", 1, 100, 1015, 25], ["2026-09", 2, 50, 990, null]]);
});

test("mois : sans relevé de MMR, pas d'évolution inventée ; limite de mois", () => {
  const ms = Array.from({ length: 14 }, (_, i) => ({ at: at(2025, 1 + i % 12, 1) + Math.floor(i / 12) * 366 * 86400, res: "W" }));
  const rows = monthly(ms, [], 12);
  assert.equal(rows.length, 12);
  assert.ok(rows.every((r) => r.mmr === null && r.delta === null));
  assert.equal(monthKey(at(2026, 1, 31)), "2026-01");
});
