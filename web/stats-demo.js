"use strict";
/* Démarrage du panneau : données de démo (?demo), ou lues sur RLOverlay dans un navigateur. */
/* ------------------------------------------------------------------------------------- démo -- */
/* stats.html?demo dans un navigateur : données inventées pour régler le design sans le jeu. */
function demoData() {
  let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const T2 = [0, 175, 235, 295, 355, 415, 475, 535, 595, 655, 715, 775, 835, 915, 995, 1075, 1195, 1315, 1435, 1575, 1715, 1863];
  const NAMES = ["Bronze I", "Bronze II", "Bronze III", "Argent I", "Argent II", "Argent III", "Or I", "Or II", "Or III", "Platine I", "Platine II", "Platine III",
    "Diamant I", "Diamant II", "Diamant III", "Champion I", "Champion II", "Champion III", "Grand Champion I", "Grand Champion II", "Grand Champion III", "Supersonic Legend"];
  const FAM = ["bronze", "silver", "gold", "platinum", "diamond", "champion", "gc"];
  const fam = (t) => t === 22 ? "ssl" : FAM[Math.floor((t - 1) / 3)];
  const rankOf = (v) => {
    let t = 1; T2.forEach((m, i) => { if (v >= m) t = i + 1; });
    const lo = T2[t - 1], hi = T2[t], div = hi ? DIVISION_STARTS.filter((f) => v >= lo + f * (hi - lo)).length - 1 : 0;
    return { tier: t, name: NAMES[t - 1], family: fam(t), division: hi ? DIVISIONS[div] : null };
  };
  const MODES = { 11: ["2v2 classé", true, 1010], 2: ["2v2 casual", false, 1290], 10: ["1v1 classé", true, 760], 13: ["3v3 classé", true, 880], 28: ["Rumble classé", true, 700] };
  const pick = () => { const r = rnd(); return r < .5 ? 11 : r < .7 ? 2 : r < .82 ? 13 : r < .92 ? 10 : 28; };
  const mmr = Object.fromEntries(Object.entries(MODES).map(([k, v]) => [k, v[2]]));
  const matches = [], points = {};
  // Trois habitués en coéquipiers, quelques adversaires récurrents, et des inconnus croisés une fois
  const POOL = [["psn:soo", "DemoRival2"], ["xbox:speed", "DemoMate"], ["epic:kaiju", "DemoPlayer3"], ["steam:blue", "DemoRival1"],
    ["epic:mistral", "DemoPlayer4"], ["epic:nova", "DemoPlayer5"], ["steam:orage", "DemoPlayer6"], ["switch:pika", "DemoPlayer7"]];
  const SIZE = { 11: 2, 2: 2, 10: 1, 13: 3, 28: 3 };
  const MUSIC = [["Daft Punk", "One More Time", "Aerodynamic"], ["Justice", "Genesis", "D.A.N.C.E."], ["Kavinsky", "Nightcall", "Odd Look"],
    ["Rocket League", "Flight", "Firestarter"], ["Stromae", "Alors on danse", "Papaoutai"]];
  let mid = 0;
  for (let i = 160; i >= 0; i--) {
    if (rnd() < (i > 60 ? .6 : .35)) continue;
    const day = new Date(); day.setHours(0, 0, 0, 0); day.setDate(day.getDate() - i); day.setHours(18 + Math.floor(rnd() * 4), Math.floor(rnd() * 60));
    let t = day.getTime() / 1000, pos = 0;
    for (let n = 1 + Math.floor(rnd() * 8); n > 0; n--) {
      const pl = pick(), ranked = MODES[pl][1], start = t; t += 300 + rnd() * 240;
      if (t > Date.now() / 1000) break;
      const win = rnd() < (pl === 11 ? .56 : .5) - (++pos > 5 ? .12 : 0), d = Math.round(ranked ? 8 + rnd() * 4 : 5 + rnd() * 6);
      const before = mmr[pl], after = before + (win ? d : -d), ot = rnd() < .12;
      const my = win ? 2 + Math.floor(rnd() * 4) : Math.floor(rnd() * 3), opp = win ? Math.floor(rnd() * my) : my + 1 + Math.floor(rnd() * 2);
      mmr[pl] = after;
      const at = Math.round(t), exact = rnd() > .08;
      const g = Math.min(my, Math.floor(rnd() * (my + 1))), sh = g + Math.floor(rnd() * 4);
      const fg = g ? Math.round(60 + rnd() * 60) : null;
      const used = new Set(), ps = [], gl = [];
      const person = (mate, k) => {
        if (rnd() < (mate ? .3 : .6)) return [`epic:x${mid}-${k}`, `Inconnu${100 + Math.floor(rnd() * 900)}`];
        let i; do { i = mate && rnd() < .8 ? Math.floor(rnd() * 3) : 3 + Math.floor(rnd() * (POOL.length - 3)); } while (used.has(i));
        used.add(i); return POOL[i];
      };
      const line = (mate, k) => { const pg = Math.floor(rnd() * 3), psh = pg + Math.floor(rnd() * 3);
        return [...person(mate, k), mate, 100 * pg + 50 * psh + Math.round(rnd() * 250), pg, Math.floor(rnd() * 2), Math.floor(rnd() * 3), psh, Math.floor(rnd() * 2),
          ranked ? Math.round(before + (mate ? 0 : win ? -20 : 20) + (rnd() - .5) * 90) : null,
          mid > 120 ? 6 + Math.floor(rnd() * 22) : null, mid > 120 ? Math.floor(rnd() * 3) : null, mid > 120 ? Math.round(70 + rnd() * 70) : null]; };
      for (let k = 1; k < SIZE[pl]; k++) ps.push(line(1, k));
      for (let k = 0; k < SIZE[pl]; k++) ps.push(line(0, k + 10));
      for (let k = 0; k < my; k++) gl.push([Math.round(rnd() * (t - start)), k < g ? 1 : 0, 1, Math.round(70 + rnd() * 50)]);
      for (let k = 0; k < opp; k++) gl.push([Math.round(rnd() * (t - start)), 0, 0, Math.round(60 + rnd() * 60)]);
      gl.sort((x, y) => x[0] - y[0]);
      matches.push({ id: ++mid, at, d: keyOf(new Date(at * 1000)), start: Math.round(start), pl, ranked, res: rnd() < .02 ? "A" : win ? "W" : "L", my, opp, ot, before, after, exact,
        g, as: Math.floor(rnd() * 2), sv: Math.floor(rnd() * 4), sh, dm: Math.floor(rnd() * 2), sc: 100 * g + 50 * sh + Math.round(rnd() * 200), fg,
        ...(([a, b]) => ({ arena: a, ab: b }))([["DFH Stadium", "DFH Stadium"], ["Mannfield (nuit)", "Mannfield"], ["Mannfield", "Mannfield"],
          ["Champions Field (jour)", "Champions Field"], ["Utopia Coliseum", "Utopia Coliseum"], ["Neo Tokyo (arcade)", "Neo Tokyo"],
          ["Urban Central (aube)", "Urban Central"]][Math.floor(rnd() * 7)]), ps, gl,
        pt: mid < 80 ? null : pl === 10 ? 1 : rnd() < .35 ? SIZE[pl] : 1,
        mu: mid < 150 ? null : rnd() < .2 ? [[null, null, Math.round(t - start)]]
          : [0, 1].map(() => { const a = MUSIC[Math.floor(rnd() * MUSIC.length)]; return [a[0], a[1 + Math.floor(rnd() * 2)], Math.round((t - start) / 2)]; }),
        rp: mid > 150 && rnd() < .3 ? ((d) => ({ bt: d, bc: d * (5 + rnd() * 3), bu: d * (5 + rnd() * 3), bi: d * (35 + rnd() * 20), b0: d * (.1 + rnd() * .15), b100: d * .1,
          big: 12 + Math.floor(rnd() * 10), small: 30 + Math.floor(rnd() * 30), stolen: Math.floor(rnd() * 6), over: d * .5, mt: d, dist: d * (14 + rnd() * 3), ss: d * (.08 + rnd() * .1),
          gr: d * .6, la: d * .35, ha: d * .05, d3: d * (win ? .3 : .42), n3: d * .35, o3: d * (win ? .35 : .23), bb: d * (.55 + rnd() * .2), fb: d * .25, lb: d * .1, back: d * .4, fwd: d * .4, pt: d }))(t - start) : null,
        tc: mid > 120 ? 8 + Math.floor(rnd() * 25) : null, dd: mid > 120 ? Math.floor(rnd() * 3) : null, hm: mid > 120 ? Math.round(80 + rnd() * 75) : null,
        lag: mid < 60 ? null : rnd() < (win ? .1 : .3) ? [["figeages"], ["reseau"], ["coupure"], ["ping"], ["figeages", "reseau"]][Math.floor(rnd() * 5)] : [] });
      (points[pl] = points[pl] || []).push([at + 40, after, exact ? 0 : 1]);
      t += 40 + rnd() * 140;
    }
  }
  const modes = Object.entries(MODES).map(([id, [name, ranked]]) => {
    id = Number(id); const ms = matches.filter((m) => m.pl === id), pts = points[id] || [];
    const last = pts[pts.length - 1], top = pts.reduce((a, p) => (!a || p[1] > a[1] ? p : a), null);
    const r = (p) => p && id === 11 ? rankOf(p[1]) : null;
    return { id, name, ranked, games: ms.length, wins: ms.filter((m) => m.res === "W").length, losses: ms.filter(isLoss).length,
      current: last ? { mmr: last[1], at: last[0], approx: !!last[2] } : null, peak: top ? { mmr: top[1], at: top[0], approx: !!top[2] } : null,
      rank: r(last), peak_rank: r(top),
      thresholds: id === 11 ? T2.map((v, i) => ({ tier: i + 1, name: NAMES[i], family: fam(i + 1), mmr: v })) : null };
  }).filter((m) => m.games).sort((a, b) => b.games - a.games);
  return { account: { id: "epic:demo", name: "DemoPlayer" }, generated_at: Date.now() / 1000, today: keyOf(new Date()), modes, matches, points,
    player_mmr: { "psn:soo": { "2v2": { mmr: 1068, tier: "Diamond III", division: "II", at: Date.now() / 1000 - 3 * DAY }, "3v3": { mmr: 940, at: Date.now() / 1000 - 3 * DAY } },
      "steam:blue": { "2v2": { mmr: 1121, tier: "Champion I", division: "IV", at: Date.now() / 1000 - 40 * DAY } } } };
}
const params = new URLSearchParams(location.search);
if (params.has("demo")) {
  const d = demoData();
  if (params.has("icons")) { d.rank_icons = {}; for (let t = 0; t <= 22; t++) d.rank_icons[String(t)] = `../ranks/${t}.webp`; }
  window.rlStats(d);
} else if (location.protocol.startsWith("http")) {
  // Ouvert dans un navigateur : RLOverlay sert les données, relues quand on revient sur l'onglet
  const load = () => fetch("/api/stats", { cache: "no-store" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(window.rlStats)
    .catch(() => { $("who").textContent = "RLOverlay ne répond pas : lance l'app, puis recharge la page."; });
  load();
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") load(); });
}
