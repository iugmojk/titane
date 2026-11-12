// Records (web/extras/records.js) : node --test tests/records.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { records } = require(path.join(__dirname, "..", "web", "extras", "records.js"));

test("records : meilleure partie par stat, la plus récente en cas d'égalité", () => {
  const ms = [
    { id: 1, at: 10, d: "2026-11-01", g: 3, as: 1, sv: 2, sh: 5, dm: 0, sc: 400, ranked: true, before: 1000, after: 1012 },
    { id: 2, at: 20, d: "2026-11-02", g: 3, as: 4, sv: null, sh: 2, dm: 2, sc: 380, ranked: true, before: 1012, after: 1004 },
    { id: 3, at: 30, d: "2026-11-02", g: 1, as: 0, sv: 6, sh: 1, dm: 1, sc: 500, ranked: false, before: null, after: null },
  ];
  const r = records(ms);
  assert.equal(r.g.match.id, 2);  // 3 buts deux fois : la plus récente
  assert.equal(r.as.value, 4);
  assert.equal(r.sv.match.id, 3);
  assert.equal(r.sc.value, 500);
  assert.deepEqual([r.mmr.value, r.mmr.match.id], [12, 1]);  // classées seulement
  assert.deepEqual(r.day, { day: "2026-11-02", games: 2 });
});

test("records : rien de mesuré, rien d'inventé", () => {
  const r = records([{ id: 1, at: 1, d: "2026-11-01", g: null, ranked: false }]);
  assert.equal(r.g, null);
  assert.equal(r.mmr, null);
  assert.deepEqual(r.day, { day: "2026-11-01", games: 1 });
  assert.equal(records([]).day, null);
});
