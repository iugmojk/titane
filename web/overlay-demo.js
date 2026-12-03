"use strict";
/* ---------------------------------------------------------------------------------------------
   Mode démo : ouvre overlay.html?demo dans un navigateur pour voir et régler le design
   sans lancer le jeu.
--------------------------------------------------------------------------------------------- */
var DEMO = (() => {
  const rank = (name, family, tier, div, prog, nd, nr, nextName) =>
    ({ name, family, tier, division: div, progress: prog, next_division_in: nd, next_rank_in: nr, next_rank: nextName });
  const C1 = rank("Champion I", "champion", 16, "II", 0.23, 24, 92, "Champion II");
  const C1b = rank("Champion I", "champion", 16, "II", 0.31, 15, 83, "Champion II");
  const ME = { score: 512, goals: 2, assists: 1, saves: 3, shots: 4, demos: 1 };  // tes stats en fin de partie
  const base = {
    account: { id: "epic:demo", name: "DemoPlayer" }, connected: true, mmr: 1103, mmr_source: "log", rank: C1,
    playlist: { id: 11, name: "2v2 classé", ranked: true }, streak: { type: "W", count: 3 },
    session: { wins: 5, losses: 3, mmr_delta: 27, count: 8 }, goal: { kind: "mmr", target: 50, value: 27, done: false },
    remote: { enabled: true, error: null }, hotkeys: { players: "Tab", toggle: "F8" },
    ingame: { score: [2, 1], my_team: 0, playlist: { id: 11, name: "2v2 classé", ranked: true } },
    session_view: {
      history: [1076, 1085, 1094, 1103, 1093, 1103, 1093, 1103, 1094, 1102, 1112, 1121, 1130, 1121, 1103],
      matches: [
        { result: "W", score_my: 3, score_opp: 1, playlist: "2v2 classé", delta: 9, exact: true, at: Date.now() / 1000 - 300 },
        { result: "W", score_my: 2, score_opp: 1, playlist: "2v2 classé", delta: 10, exact: true, at: Date.now() / 1000 - 900 },
        { result: "W", score_my: 4, score_opp: 2, playlist: "2v2 classé", delta: 9, exact: true, at: Date.now() / 1000 - 1500 },
        { result: "L", score_my: 1, score_opp: 2, playlist: "2v2 classé", delta: -10, exact: true, at: Date.now() / 1000 - 2200 },
        { result: "A", score_my: 0, score_opp: 3, playlist: "2v2 classé", delta: -11, exact: true, at: Date.now() / 1000 - 2900 },
      ],
    },
    players: {
      my_team: 0, playlist: { id: 11, name: "2v2 classé" }, rows: [
        { name: "DemoPlayer", team: 0, is_me: true, bot: false, mate: true, platform: "epic", mmr: 1103, rank: C1, rank_mode: "2v2", other_modes: {}, encounters: null },
        { name: "DemoMate", team: 0, is_me: false, bot: false, mate: true, platform: "xbox", mmr: 1088, rank_mode: "2v2",
          rank: rank("Champion I", "champion", 16, "I", 0.1, 7, 107, "Champion II"), other_modes: { "1v1": 802, "3v3": 1011 },
          encounters: { count: 2, with: 2, with_wins: 2, against: 0, against_wins: 0 } },
        { name: "DemoRival1", team: 1, is_me: false, bot: false, mate: false, platform: "steam", mmr: 1141, rank_mode: "2v2",
          rank: rank("Champion I", "champion", 16, "III", 0.55, 21, 54, "Champion II"), other_modes: { "1v1": 930 },
          encounters: { count: 3, with: 0, with_wins: 0, against: 3, against_wins: 1 } },
        { name: "DemoRival2", team: 1, is_me: false, bot: false, mate: false, platform: "psn", mmr: 1062, rank_mode: "2v2",
          rank: rank("Diamant III", "diamond", 15, "IV", 0.84, 13, 13, "Champion I"), other_modes: {}, encounters: null },
      ],
    },
  };
  return {
    "En jeu": { ...base, phase: "match", visible: { ingame: true } },
    "But": { ...base, phase: "match", visible: { ingame: true },
      ingame: { ...base.ingame, score: [3, 1], goal: { kmh: 118.4, mine: true, record: true, team: 0, scorer: "DemoPlayer" } } },
    "Joueurs (Tab)": { ...base, phase: "match", visible: { ingame: true, players: true } },
    "Fin de partie": { ...base, phase: "postgame", streak: { type: "W", count: 4 },
      postgame: { result: "W", score_my: 3, score_opp: 2, overtime: true, playlist: base.playlist, mmr_before: 1103, mmr_after: 1112,
                  exact: false, delta: 9, rank_before: C1, rank_after: C1b, seconds_left: 25, me: ME, fastest_goal: 104.2 },
      visible: { postgame: true } },
    "Division": { ...base, phase: "postgame",
      postgame: { result: "W", score_my: 2, score_opp: 0, overtime: false, playlist: base.playlist, mmr_before: 1117, mmr_after: 1126,
                  exact: true, delta: 9, rank_before: C1b, rank_after: rank("Champion I", "champion", 16, "III", 0.45, 21, 69, "Champion II"),
                  seconds_left: 25, me: { ...ME, goals: 1, saves: 1 }, fastest_goal: 87.3 }, visible: { postgame: true } },
    "Promotion": { ...base, phase: "postgame", mmr: 1197, goal: { kind: "wins", target: 6, value: 6, done: true },
      postgame: { result: "W", score_my: 4, score_opp: 0, overtime: false, playlist: base.playlist, mmr_before: 1188, mmr_after: 1197,
                  exact: true, delta: 9, rank_before: rank("Champion I", "champion", 16, "IV", 0.94, 7, 7, "Champion II"),
                  rank_after: rank("Champion II", "champion", 17, "I", 0.02, 18, 118, "Champion III"), seconds_left: 25,
                  me: { ...ME, goals: 3, shots: 5 }, fastest_goal: 121.6, goal_record: true }, visible: { postgame: true } },
    "Rétrogradation": { ...base, phase: "postgame", mmr: 1074, streak: { type: "L", count: 4 }, session: { ...base.session, mmr_delta: -38 },
      tilt: { reason: "streak", losses: 4, mmr_delta: -38 },
      postgame: { result: "L", score_my: 0, score_opp: 2, overtime: false, playlist: base.playlist, mmr_before: 1084, mmr_after: 1074,
                  exact: true, delta: -10, rank_before: rank("Champion I", "champion", 16, "I", 0.02, 34, 132, "Champion II"),
                  rank_after: rank("Diamant III", "diamond", 15, "IV", 0.93, 6, 6, "Champion I"), seconds_left: 25,
                  me: { score: 186, goals: 0, assists: 0, saves: 2, shots: 1, demos: 0 } }, visible: { postgame: true } },
    "Défaite": { ...base, phase: "postgame", streak: { type: "L", count: 3 }, tilt: { reason: "streak", losses: 3, mmr_delta: 17 },
      postgame: { result: "L", score_my: 1, score_opp: 2, overtime: false, playlist: base.playlist, mmr_before: 1103, mmr_after: 1093,
                  exact: true, delta: -10, rank_before: C1, rank_after: rank("Champion I", "champion", 16, "I", 0.15, 2, 102, "Champion II"), seconds_left: 25,
                  me: { score: 298, goals: 1, assists: 0, saves: 1, shots: 3, demos: 0 }, fastest_goal: 96.1 },
      visible: { postgame: true } },
    "Freeplay": { ...base, phase: "freeplay", visible: { session: true } },
    "Tout": { ...base, phase: "match", visible: { ingame: true, players: true, session: true } },
    "Galerie": { ...base, phase: "postgame", mmr: 1197,
      postgame: { result: "W", score_my: 4, score_opp: 0, overtime: false, playlist: base.playlist, mmr_before: 1188, mmr_after: 1197,
                  exact: true, delta: 9, rank_before: rank("Champion I", "champion", 16, "IV", 0.94, 7, 7, "Champion II"),
                  rank_after: rank("Champion II", "champion", 17, "I", 0.02, 18, 118, "Champion III"), seconds_left: 25 },
      visible: { ingame: true, postgame: true, players: true, session: true } },
  };
})();

if (new URLSearchParams(location.search).has("demo")) {
  document.body.classList.add("demo");
  document.body.classList.toggle("capture", new URLSearchParams(location.search).has("capture"));
  // ?demo&icons : utilise les logos du dossier ranks/ du projet (servir le projet entier, pas seulement web/)
  if (new URLSearchParams(location.search).has("icons")) {
    for (let t = 0; t <= 22; t++) RANK_ICONS[String(t)] = `../ranks/${t}.webp`;
  }
  const bar = $("demobar");
  let demoStyle = new URLSearchParams(location.search).get("style") || "compact", current = "Tout";
  const show = (k) => {
    current = k;
    [...bar.children].forEach((b) => b.classList.toggle("on", b.textContent === k || b.textContent === `Style : ${demoStyle}`));
    lastKey = {}; celebrated = "";
    const layout = Object.fromEntries(Object.keys(DEFAULT_LAYOUT).map((id) => [id, { ...DEFAULT_LAYOUT[id], style: demoStyle }]));
    window.rlUpdate({ ...DEMO[k], layout });
  };
  const sel = document.createElement("select");
  sel.style.cssText = "font:600 12px var(--ui);color:#eef2ff;background:rgba(0,0,0,.6);border:1px solid rgba(255,255,255,.2);border-radius:8px;padding:6px;pointer-events:auto";
  ALL_STYLES.forEach((st) => { const o = document.createElement("option"); o.value = o.textContent = st; sel.appendChild(o); });
  sel.value = demoStyle;
  sel.onchange = () => { demoStyle = sel.value; show(current); };
  bar.appendChild(sel);
  Object.keys(DEMO).forEach((k) => {
    const b = document.createElement("button");
    b.textContent = k; b.onclick = () => show(k); bar.appendChild(b);
  });
  show(new URLSearchParams(location.search).get("scene") || "Tout");
}
