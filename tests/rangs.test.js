// Parties par rang (web/extras/rangs.js) : node --test tests/rangs.test.js
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { rankShare, rankOfMmr } = require(path.join(__dirname, "..", "web", "extras", "rangs.js"));

const TH = [{ name: "Diamond I", family: "diamond", mmr: 900 }, { name: "Diamond II", family: "diamond", mmr: 980 },
            { name: "Champion I", family: "champion", mmr: 1060 }];

test("rangs : rang du MMR d'avant, sous le premier seuil = rang le plus bas", () => {
  assert.equal(rankOfMmr(979, TH).name, "Diamond I");
  assert.equal(rankOfMmr(980, TH).name, "Diamond II");
  assert.equal(rankOfMmr(500, TH).name, "Diamond I");
  assert.equal(rankOfMmr(1500, TH).name, "Champion I");
});

test("rangs : parties et victoires par rang, du plus bas au plus haut, sans MMR ignorées", () => {
  const rows = rankShare([
    { before: 950, res: "W" }, { before: 960, res: "L" }, { before: 990, res: "W" }, { before: 1000, res: "A" },
    { before: 1001, res: null }, { before: null, after: 1070, res: "W" }, { before: null, after: null, res: "W" },
  ], TH);
  assert.deepEqual(rows.map((r) => [r.name, r.games, r.rate]),
    [["Diamond I", 2, 50], ["Diamond II", 3, 50], ["Champion I", 1, 100]]);
  assert.deepEqual(rankShare([{ before: 950, res: "W" }], null), []);
});
