// Cette semaine et la précédente (web/extras/semaine.js) : node --test tests/semaine.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { weekCompare } = require(path.join(__dirname, "..", "web", "extras", "semaine.js"));

const DAY = 86400, NOW = 1_800_000_000;
const m = (daysAgo, o = {}) => ({ at: NOW - daysAgo * DAY, start: NOW - daysAgo * DAY - 300, res: "W", ranked: true,
                                 before: 1000, after: 1010, g: 1, ...o });

test("semaine : 7 derniers jours contre les 7 d'avant, le reste ignoré", () => {
  const { current: c, previous: p } = weekCompare([
    m(1), m(2, { res: "L", before: 1010, after: 1000, g: 3 }), m(6.9, { res: "A", ranked: false }),
    m(8), m(13), m(20)], NOW);
  assert.deepEqual([c.games, c.wins, c.losses, c.rate, c.mmr, c.seconds], [3, 1, 2, 33, 0, 900]);
  assert.equal(c.goals, 5 / 3);
  assert.deepEqual([p.games, p.rate, p.mmr], [2, 100, 20]);
});

test("semaine : semaine vide sans taux ni moyenne", () => {
  const { current } = weekCompare([m(30)], NOW);
  assert.deepEqual([current.games, current.rate, current.goals, current.mmr], [0, null, null, 0]);
});
