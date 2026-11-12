// Matchs serrés ou larges (web/extras/ecarts.js) : node --test tests/ecarts.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { marginStats } = require(path.join(__dirname, "..", "web", "extras", "ecarts.js"));

test("écarts : un, deux, trois buts ou plus ; prolongations comptées ; score inconnu ignoré", () => {
  const rows = marginStats([
    { my: 2, opp: 1, res: "W", ot: true }, { my: 1, opp: 2, res: "L" }, { my: 3, opp: 1, res: "W" },
    { my: 0, opp: 5, res: "A" }, { my: 6, opp: 2, res: "W" }, { my: null, opp: 1, res: "W" }, { my: 1, opp: 1, res: null },
  ]);
  assert.deepEqual(rows.map((r) => [r.key, r.games, r.wins, r.ot, r.rate]),
    [["1", 2, 1, 1, 50], ["2", 1, 1, 0, 100], ["3+", 2, 1, 0, 50]]);
  assert.equal(marginStats([])[0].rate, null);
});
