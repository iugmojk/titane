// Quand tu marques (web/extras/minutes.js) : node --test tests/minutes.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { goalTiming } = require(path.join(__dirname, "..", "web", "extras", "minutes.js"));

test("minutes : buts par minute, les tiens à part, prolongation après 300 s, camp inconnu ignoré", () => {
  const r = goalTiming([
    { gl: [[30, 1, 1, 90], [65, 0, 1, 80], [70, 0, 0, 70], [299, 1, 1, 100], [320, 0, 0, 60], [100, 0, null, 50]] },
    { gl: [[-1, 0, 1, 0]] }, {},
  ]);
  assert.equal(r.goals, 5);
  assert.deepEqual(r.rows.map((x) => [x.band, x.team, x.mine, x.against]), [
    ["0-1", 1, 1, 0], ["1-2", 1, 0, 1], ["2-3", 0, 0, 0], ["3-4", 0, 0, 0], ["4-5", 1, 1, 0], ["prolongation", 0, 0, 1]]);
});
