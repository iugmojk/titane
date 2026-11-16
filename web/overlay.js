"use strict";

function streakChip(s) {
  if (!s || !s.type || !s.count) return `<span class="chip">Série <b>—</b></span>`;
  const w = s.type === "W";
  const icon = s.count >= 3 ? (w ? `<span class="fire">🔥</span>` : "🧊") : "";
  return `<span class="chip">${icon}Série <b class="${w ? "w" : "l"}">${s.count}${w ? "V" : "D"}</b></span>`;
}
function sessionChip(se) {
  if (!se || !se.count) return `<span class="chip">Session <b>0V · 0D</b></span>`;
  return `<span class="chip">Session <b><span class="w">${se.wins}V</span> · <span class="l">${se.losses}D</span></b></span>`;
}
function deltaChip(d, label = "MMR session") {
  if (d == null) return "";
  return `<span class="chip">${label} <b class="${d > 0 ? "up" : d < 0 ? "down" : ""}">${sign(d)}</b></span>`;
}
function progress(rank) {
  if (!rank || rank.progress == null) return "";
  const ticks = [0.16, 0.43, 0.72].map((t) => `<span style="left:${t * 100}%"></span>`).join("");
  return `<div class="bar" style="--rc:${FAMILY_COLOR(rank.family)}"><i style="width:${rank.progress * 100}%"></i><div class="ticks">${ticks}</div></div>`;
}

/* Vitesse du but qui vient d'être marqué (quelques secondes), en or si c'est ton record */
function goalChip(g, compact) {
  if (!g || g.kmh == null) return "";
  const who = g.mine ? (g.record ? "record !" : "ton but") : "";
  if (compact) return `<span class="sep"></span><span class="cx-pill pop ${g.record ? "rec" : ""}">⚡${fmt(g.kmh)} km/h${g.record ? " · record" : ""}</span>`;
  return `<span class="chip pop ${g.record ? "rec" : ""}">⚡ <b>${fmt(g.kmh)}</b> km/h${who ? ` · ${who}` : g.scorer ? ` · ${esc(g.scorer)}` : ""}</span>`;
}
/* Tes stats de la partie */
const MY_STATS = [["goals", "but", "buts"], ["assists", "passe", "passes"], ["saves", "arrêt", "arrêts"],
                  ["shots", "tir", "tirs"], ["demos", "démo", "démos"]];
function myStats(p, compact) {
  const me = p.me, fast = p.fastest_goal;
  if (!me) return "";
  const n = (k) => Number(me[k]) || 0;
  const speed = fast != null ? (compact
    ? `<span class="cx-sub">⚡<b>${fmt(fast)}</b> km/h${p.goal_record ? " · record" : ""}</span>`
    : `<span class="chip ${p.goal_record ? "rec" : ""}">⚡ But à <b>${fmt(fast)}</b> km/h${p.goal_record ? " · record !" : ""}</span>`) : "";
  if (compact) {
    // Bandeau : buts et passes fusionnés en G/A, puis les arrêts
    const ga = n("goals") + n("assists"), sv = n("saves");
    const parts = [ga && `<b>${ga}</b> G/A`, sv && `<b>${sv}</b> ${sv > 1 ? "arrêts" : "arrêt"}`].filter(Boolean);
    return parts.length || speed ? `<span class="sep"></span>${parts.length ? `<span class="cx-sub">${parts.join(" · ")}</span>` : ""}${speed}` : "";
  }
  const chips = MY_STATS.filter(([k]) => k !== "demos" || n(k))
    .map(([k, one, many]) => `<span class="chip"><b>${n(k)}</b> ${n(k) > 1 ? many : one}</span>`);
  if (me.score != null) chips.push(`<span class="chip">Score <b>${fmt(me.score)}</b></span>`);
  return `<div class="mystats">${chips.join("")}${speed}</div>`;
}
/* Pause conseillée (Paramètres → Avancé) */
function tiltText(t) {
  if (!t) return "";
  const why = t.reason === "streak" ? `<b>${t.losses} défaites d'affilée</b>` : `<b>${sign(t.mmr_delta)} MMR</b> sur la session`;
  return `☕ ${why} · une petite pause ?`;
}

/* Objectif de session (Paramètres → Avancé) : texte et jauge. compact : version d'une ligne des styles Compact/Minimal */
function goalText(g) {
  const unit = g.kind === "wins" ? (g.target > 1 ? "victoires" : "victoire") : "MMR";
  const val = g.value == null ? "—" : g.kind === "wins" ? fmt(g.value) : sign(g.value);
  const goal = g.kind === "wins" ? fmt(g.target) : sign(g.target);
  return g.done ? `Objectif atteint · <b>${val}</b> ${unit}` : `Objectif <b>${val}</b> / ${goal} ${unit}`;
}
function goalHtml(g, compact = false) {
  if (!g) return "";
  const ratio = g.value == null ? 0 : Math.max(0, Math.min(1, g.value / g.target));
  const text = goalText(g);
  const bar = `<span class="goal-bar"><i style="width:${Math.round(ratio * 100)}%"></i></span>`;
  return compact ? `<div class="cx cx-goal${g.done ? " done" : ""}"><span class="cx-sub">${text}</span>${bar}</div>`
    : `<div class="goal${g.done ? " done" : ""}"><span>${text}</span>${bar}</div>`;
}

/* Changement de rang ou de division : animé une seule fois par fin de partie */
const DIV_ORDER = ["I", "II", "III", "IV"];
let celebrated = "";
function rankChange(p) {
  const ra = p.rank_after, rb = p.rank_before;
  if (!ra || !rb) return null;
  let kind = null;
  if (ra.tier !== rb.tier) kind = ra.tier > rb.tier ? "up" : "down";
  else if (ra.division !== rb.division && DIV_ORDER.indexOf(ra.division) > DIV_ORDER.indexOf(rb.division)) kind = "div";
  if (!kind) return null;
  const key = JSON.stringify([p.result, p.score_my, p.score_opp, rb.tier, rb.division, ra.tier, ra.division]);
  const fresh = key !== celebrated;
  celebrated = key;
  const cc = kind === "down" ? "var(--loss)" : FAMILY_COLOR(ra.family);
  return { kind, fresh, cc, burst: fresh ? `<i class="burst ${kind}"></i>` : "",
           badgeClass: fresh ? (kind === "down" ? "rank-down" : "rank-in") : "" };
}
function withClass(html, cls) { return cls ? html.replace('class="badge"', `class="badge ${cls}"`) : html; }

/* Animation du MMR qui défile vers sa nouvelle valeur */
const counters = new Map();
function animateNumber(el, to) {
  if (!el || to == null) return;
  const from = counters.has(el.id) ? counters.get(el.id) : to;
  counters.set(el.id, to);
  if (from === to) { el.textContent = fmt(to); return; }
  const t0 = performance.now(), dur = 900;
  const step = (t) => {
    const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    el.textContent = fmt(from + (to - from) * e);
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function renderIngame(s) {
  if (styleOf(s, "ingame").startsWith("studio-")) return renderStudio(s, "ingame");
  if (baseOf(s, "ingame") !== "card") return renderIngameCompact(s);
  const r = s.rank, pl = (s.ingame && s.ingame.playlist) || s.playlist;
  const name = r ? `${r.name}${r.division ? `<small>Div ${r.division}</small>` : ""}` : (pl.ranked ? "Rang inconnu" : "MMR caché");
  const next = r && r.next_rank
    ? `<span>Div suivante <b class="num">${r.next_division_in ?? "—"}</b></span><span>${esc(r.next_rank)} <b class="num">+${r.next_rank_in}</b></span>`
    : (r ? `<span>Rang maximum atteint 👑</span>` : "");
  $("ingame").style.setProperty("--rc", r ? FAMILY_COLOR(r.family) : "var(--accent)");
  $("ingame").innerHTML = `
    <span class="chip pl">${esc(pl.name)}</span>
    <div class="head">${badge(r, 48)}
      <div class="who"><div class="rankname">${name}</div>
        <div class="mmr num"><span id="ig-mmr">${fmt(s.mmr)}</span><small>MMR</small></div></div>
    </div>
    ${r ? `<div class="prog">${progress(r)}<div class="proglbl">${next}</div></div>` : ""}
    <div class="stats">${goalChip(s.ingame && s.ingame.goal, false)}${sessionChip(s.session)}${streakChip(s.streak)}${deltaChip(s.session && s.session.mmr_delta)}</div>`;
  animateNumber($("ig-mmr"), s.mmr);
}

function renderPostgame(s) {
  if (baseOf(s, "postgame") !== "card") return renderPostgameCompact(s);
  const p = s.postgame; if (!p) return;
  const V = { W: ["VICTOIRE", "w"], L: ["DÉFAITE", "l"], A: ["ABANDON", "a"] }[p.result] || ["FIN DE PARTIE", ""];
  const ra = p.rank_after, rb = p.rank_before, rc = rankChange(p);
  const changed = rc && rc.kind !== "div";
  const promo = !rc ? "" : rc.kind === "up" ? `<div class="promo big pop">Promotion !</div>`
    : rc.kind === "down" ? `<div class="promo l pop">Rétrogradation</div>`
    : `<div class="promo pop" style="color:var(--cc)">Division ${esc(ra.division)} !</div>`;
  $("postgame").style.setProperty("--cc", rc ? rc.cc : "");
  const mmrBlock = p.mmr_before != null && p.mmr_after != null ? `
    <div class="mmrline">
      <span class="from">${fmt(p.mmr_before)}</span><span class="arrow">➜</span>
      <span class="to" id="pg-mmr">${fmt(p.mmr_after)}</span>
      <span class="delta ${p.delta > 0 ? "up" : p.delta < 0 ? "down" : ""}">${p.exact ? "" : "≈ "}${sign(p.delta)}</span>
    </div>
    <div class="note">${p.exact ? "MMR confirmé" : "Estimation · confirmée à ta prochaine recherche de partie"}</div>` :
    `<div class="note" style="margin-top:14px">${p.result == null ? "Résultat non confirmé · aucune défaite ajoutée" : p.playlist.ranked ? "MMR inconnu pour ce mode (lance une recherche pour l'obtenir)" : esc(p.playlist.name)}</div>`;
  $("postgame").style.setProperty("--rc", V[1] === "w" ? "var(--win)" : V[1] === "l" ? "var(--loss)" : V[1] === "a" ? "var(--abandon)" : "var(--accent)");
  $("postgame").innerHTML = `${rc ? rc.burst : ""}
    <div class="verdict ${V[1]}">${V[0]}</div>
    ${p.score_my != null ? `<div class="score"><b>${p.score_my}</b> – ${p.score_opp}${p.overtime ? " · prolongation" : ""} · ${esc(p.playlist.name)}</div>` : ""}
    ${myStats(p, false)}
    ${mmrBlock}
    ${ra ? `<div class="ranks">${changed ? badge(rb, 34) + `<span class="arrow">➜</span>` : ""}${withClass(badge(ra, 40), rc && rc.badgeClass)}
      <div style="text-align:left"><div class="rn">${esc(ra.name)}${ra.division ? ` · Div ${ra.division}` : ""}</div>
      <div style="font-size:12px;color:var(--muted)">${ra.next_rank ? `${esc(ra.next_rank)} dans <b class="num" style="color:var(--text)">${ra.next_rank_in}</b>` : "Rang maximum"}</div></div></div>${promo}
      <div class="prog">${progress(ra)}</div>` : ""}
    <div class="stats">${sessionChip(s.session)}${streakChip(s.streak)}${deltaChip(s.session && s.session.mmr_delta)}</div>
    ${goalHtml(s.goal)}
    ${s.tilt && p.result !== "W" ? `<div class="tilt">${tiltText(s.tilt)}</div>` : ""}
    <div class="timer" id="pg-timer"></div>`;
  startTimer(p);
}

function encounterText(e) {
  if (!e || !e.count) return "Jamais croisé";
  const parts = [];
  if (e.against) parts.push(`contre ×${e.against} <span class="w">${e.against_wins}V</span>-<span class="l">${e.against - e.against_wins}D</span>`);
  if (e.with) parts.push(`avec ×${e.with} <span class="w">${e.with_wins}V</span>-<span class="l">${e.with - e.with_wins}D</span>`);
  return "Déjà croisé : " + parts.join(" · ");
}

function renderPlayers(s) {
  if (baseOf(s, "players") !== "card") return renderPlayersCompact(s);
  const P = s.players; if (!P) return;
  const teams = [0, 1].map((t) => P.rows.filter((r) => r.team === t));
  const order = P.my_team === 1 ? [1, 0] : [0, 1];
  const block = (t) => {
    const rows = teams[t]; if (!rows.length) return "";
    const lbl = P.my_team == null ? (t === 0 ? "Bleus" : "Orange") : (t === P.my_team ? "Ton équipe" : "Adversaires");
    return `<div class="team" style="--tc:${t === 0 ? "var(--blue)" : "var(--orange)"}"><div class="label">${lbl}</div>
      ${rows.map((r) => {
        const other = Object.entries(r.other_modes || {}).map(([k, v]) => `${k} ${fmt(v)}`).join(" · ");
        const sub = r.is_me ? "C'est toi" : r.bot ? "Bot" : encounterText(r.encounters);
        return `<div class="row ${r.is_me ? "me" : ""}">
          ${badge(r.rank, 30)}
          <div style="min-width:0"><div class="name">${platTag(r, "plat")}${esc(r.name)}</div>
            <div class="sub">${sub}${other ? ` · ${other}` : ""}</div></div>
          <div class="val"><div class="num">${fmt(r.mmr)}</div><div class="rk">${r.rank_mode ? esc(r.rank_mode) + " · " : ""}${r.rank ? `${esc(r.rank.name)}${r.rank.division ? " · " + r.rank.division : ""}` : (r.mmr == null ? "MMR inconnu" : "")}</div></div>
        </div>`;
      }).join("")}</div>`;
  };
  const foot = s.remote.enabled
    ? (s.remote.error ? "⚠ Serveur MMR indisponible · historique affiché" : "MMR des autres : serveur externe")
    : "MMR des autres joueurs désactivé · historique local";
  $("players").innerHTML = `<div class="title"><span class="label">Joueurs</span><span class="chip">${esc(P.playlist.name)}</span></div>
    ${order.map(block).join("")}<div class="foot">${foot}</div>`;
}

function sparkline(vals, labels = true) {
  if (!vals || vals.length < 2) return `<div class="empty">La courbe de MMR apparaîtra après quelques parties</div>`;
  const W = 300, H = 70, min = Math.min(...vals), max = Math.max(...vals), span = Math.max(10, max - min);
  const pts = vals.map((v, i) => [i / (vals.length - 1) * W, H - 6 - (v - min) / span * (H - 14)]);
  const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
  const up = vals[vals.length - 1] >= vals[0];
  const col = up ? "var(--win)" : "var(--loss)";
  const last = pts[pts.length - 1];
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="sg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${up ? "#34d399" : "#f87171"}" stop-opacity=".28"/><stop offset="1" stop-color="${up ? "#34d399" : "#f87171"}" stop-opacity="0"/></linearGradient></defs>
    <path d="${d} L ${W} ${H} L 0 ${H} Z" fill="url(#sg)"/>
    <path d="${d}" fill="none" stroke="${col}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
    <circle cx="${last[0]}" cy="${last[1]}" r="3.5" fill="${col}"/>
    ${labels ? `<text x="0" y="10" fill="var(--faint)" font-size="10" font-family="Bahnschrift, sans-serif">${fmt(max)}</text>
    <text x="0" y="${H}" fill="var(--faint)" font-size="10" font-family="Bahnschrift, sans-serif">${fmt(min)}</text>` : ""}
  </svg>`;
}

function ago(ts) {
  const m = Math.round((Date.now() / 1000 - ts) / 60);
  return m < 1 ? "à l'instant" : m < 60 ? `il y a ${m} min` : `il y a ${Math.round(m / 60)} h`;
}

function renderSession(s) {
  if (styleOf(s, "session").startsWith("studio-")) return renderStudio(s, "session");
  if (baseOf(s, "session") !== "card") return renderSessionCompact(s);
  const r = s.rank, sv = s.session_view || { history: [], matches: [] }, se = s.session || {};
  const total = (se.wins || 0) + (se.losses || 0);
  const wr = total ? Math.round(se.wins / total * 100) + " %" : "—";
  $("session").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:12px">
      <span class="label">${esc(s.account ? s.account.name : "Compte non détecté")}</span><span class="chip">${esc(s.playlist.name)}</span></div>
    <div class="top">${badge(r, 52)}
      <div><div class="mmr"><span id="se-mmr">${fmt(s.mmr)}</span> <small class="label">MMR</small></div>
        <div class="rankname">${r ? `${esc(r.name)} <small>· Div ${r.division || "—"}</small>` : (s.playlist.ranked ? "Rang inconnu" : "Mode non classé")}</div>
        ${r && r.next_rank ? `<div style="font-size:12px;color:var(--muted);margin-top:2px">${esc(r.next_rank)} dans <b class="num" style="color:var(--text)">${r.next_rank_in}</b> · div dans <b class="num" style="color:var(--text)">${r.next_division_in}</b></div>` : ""}
      </div></div>
    <div class="spark">${sparkline(sv.history)}</div>
    <div class="grid">
      <div class="cell"><div class="label">Session</div><span class="num"><span class="w">${se.wins || 0}</span>-<span class="l">${se.losses || 0}</span></span></div>
      <div class="cell"><div class="label">Victoires</div><span class="num">${wr}</span></div>
      <div class="cell"><div class="label">MMR</div><span class="num ${se.mmr_delta > 0 ? "up" : se.mmr_delta < 0 ? "down" : ""}">${se.mmr_delta == null ? "—" : sign(se.mmr_delta)}</span></div>
    </div>
    <div style="margin-top:10px">${streakChip(s.streak)}</div>
    <div class="list">${sv.matches.length ? sv.matches.map((m) => `
      <div class="m"><span class="res ${(m.result || "").toLowerCase()}">${m.result === "W" ? "V" : m.result === "L" ? "D" : "A"}</span>
        <span>${m.score_my ?? "?"} – ${m.score_opp ?? "?"} <span class="when">· ${esc(m.playlist)} · ${ago(m.at)}</span></span>
        <span></span>
        <span class="num ${m.delta > 0 ? "up" : m.delta < 0 ? "down" : ""}">${m.delta == null ? "" : (m.exact ? "" : "≈") + sign(m.delta)}</span></div>`).join("")
      : `<div class="m" style="grid-template-columns:1fr;color:var(--faint)">Aucune partie cette session</div>`}</div>
    ${goalHtml(s.goal)}
    ${s.tilt ? `<div class="tilt">${tiltText(s.tilt)}</div>` : ""}
    <div class="hint">Maintiens <kbd>${esc(s.hotkeys.players)}</kbd> en partie pour voir les joueurs · <kbd>${esc(s.hotkeys.toggle)}</kbd> masque tout</div>`;
  animateNumber($("se-mmr"), s.mmr);
}


/* --- styles : un seul pour tous les overlays (config « overlay_style », recopié dans chaque entrée de layout) --- */
const ALL_STYLES = ["compact", "minimal", "card", "esport", "neon", "light", "outline", "arcade", "icon",
                    "card-neon", "card-light", "rank", "team", "stream", "ticker", "contrast", "pills",
                    "esport-team", "esport-rank", "esport-light", "esport-duo", "card-esport",
                    "esport-neon", "esport-gold", "esport-carbon", "esport-speed", "esport-synth",
                    "esport-outline", "studio-banner", "studio-horizontal", "studio-vertical", "studio-tower"];
const STYLE_BASE = { card: "card", "card-neon": "card", "card-light": "card", "card-esport": "card" };
// Variantes : la classe du style parent s'ajoute à la leur
const STYLE_PARENT = { "esport-team": "esport", "esport-rank": "esport", "esport-light": "esport", "esport-duo": "esport",
                       "card-esport": "esport", "esport-neon": "esport", "esport-gold": "esport",
                       "esport-carbon": "esport", "esport-speed": "esport", "esport-synth": "esport",
                       "esport-outline": "esport" };
const styleOf = (s, k) => {
  const st = (((s.layout || {})[k] || {}).style) || DEFAULT_LAYOUT[k].style;
  return ALL_STYLES.includes(st) ? st : "compact";
};
const baseOf = (s, k) => STYLE_BASE[styleOf(s, k)] || "compact";
const shortRank = (n) => String(n || "").replace("Grand Champion", "GC").replace("Supersonic Legend", "SSL")
  .replace("Champion", "Champ").replace("Platine", "Plat").replace("Diamant", "Diam");
function streakMini(st) {
  if (!st || !st.type || !st.count) return "";
  const w = st.type === "W";
  const icon = st.count >= 3 ? (w ? `<span class="fire">🔥</span>` : "🧊") : "";
  return `<span class="cx-sub">${icon}<b class="${w ? "w" : "l"}">${st.count}${w ? "V" : "D"}</b></span>`;
}
function rankLine(r, pl) {
  if (r) return `${esc(r.name)}${r.division ? ` · ${r.division}` : ""}`;
  return pl && pl.ranked ? "Rang inconnu" : esc(pl ? pl.name : "");
}
function thinBar(r) {
  if (!r || r.progress == null) return "";
  return `<div class="bar cx-thin" style="--rc:${FAMILY_COLOR(r.family)}"><i style="width:${r.progress * 100}%"></i></div>`;
}
function startTimer(p) {
  const t = $("pg-timer");
  if (t && p.seconds_left != null) {
    t.style.transition = "none"; t.style.transform = "scaleX(1)";
    requestAnimationFrame(() => { t.style.transition = `transform ${p.seconds_left}s linear`; t.style.transform = "scaleX(0)"; });
  }
}

function renderStudio(s, panel) {
  const r = s.rank, se = s.session || {}, st = s.streak || {};
  const pl = (panel === "ingame" && s.ingame && s.ingame.playlist) || s.playlist;
  const tower = styleOf(s, panel) === "studio-tower", id = panel === "ingame" ? "ig-mmr" : "se-mmr";
  const streak = st.type && st.count ? `${st.count}${st.type === "W" ? "V" : "D"}` : "—";
  const stat = (label, value, cls = "", extra = "") => `<div class="sx-stat ${extra}"><span class="sx-label">${label}</span><span class="sx-value ${cls}">${value}</span></div>`;
  const rating = `<span id="${id}">${fmt(s.mmr)}</span>`;
  const progressValue = r && Number.isFinite(r.progress) ? Math.max(0, Math.min(1, r.progress)) : 0;
  const divisionTarget = r && r.next_division_in != null ? `Div suivante +${fmt(r.next_division_in)}` : "";
  const next = r && r.next_rank && r.next_rank_in != null ? `${esc(shortRank(r.next_rank))} +${fmt(r.next_rank_in)}` : "";
  const g = panel === "ingame" && s.ingame && s.ingame.goal;
  const delta = (se.mmr_delta == null ? "" : `<span class="${se.mmr_delta > 0 ? "up" : se.mmr_delta < 0 ? "down" : ""}">${sign(se.mmr_delta)} MMR session</span>`) +
    (g && g.kmh != null ? `<span class="pop" style="${g.record ? "color:#ffd166" : ""}">⚡ ${fmt(g.kmh)} km/h${g.record ? " · record" : ""}</span>` : "") +
    (panel === "session" && s.tilt ? `<span>${tiltText(s.tilt)}</span>` : "") +
    (panel === "session" && s.goal ? `<span class="${s.goal.done ? "up" : ""}">${goalText(s.goal)}</span>` : "");
  $(panel).style.setProperty("--rc", r ? FAMILY_COLOR(r.family) : "var(--accent)");
  const stats = stat("Victoires", se.wins || 0, "w") + stat("Défaites", se.losses || 0, "l") +
    (tower ? "" : stat("MMR", `<span class="sx-rank">${badge(r, 28)}${rating}</span>`, "", "sx-rating")) +
    stat("Série", streak, st.type === "W" ? "w" : st.type === "L" ? "l" : "");
  $(panel).innerHTML = tower ? `
    <div class="sx-mode">${esc(pl ? pl.name : "Session")}</div>
    <div class="sx-ring" style="--sx-progress:${progressValue * 100}%" title="Progression dans la division">
      <div class="sx-ring-inner">${badge(r, 82)}</div></div>
    ${divisionTarget || next ? `<div class="sx-next">${divisionTarget || next}</div>` : ""}
    <div class="sx-rankname">${esc(r ? r.name : "Rang inconnu")}</div>
    <div class="sx-division">${r && r.division ? `Division ${esc(r.division)}` : "—"}</div>
    <div class="sx-mmr">${rating} <small>MMR</small></div>
    <div class="sx-stats">${stats}</div><div class="sx-foot">${delta}</div>` : `
    <div class="sx-stats">${stats}</div><div class="sx-foot">
      <span><span class="sx-mode">${esc(pl ? pl.name : "Session")}</span> · ${rankLine(r, pl)}</span>
      <span>${[divisionTarget, next].filter(Boolean).join(" · ")}</span>${delta}</div>${thinBar(r)}`;
  if (panel === "session") {
    const hist = (s.session_view || {}).history || [];
    $(panel).innerHTML += `<div class="cx-spark">${hist.length > 1 ? sparkline(hist, false) : `<span class="empty">Courbe après quelques parties</span>`}</div>`;
  }
  animateNumber($(id), s.mmr);
}

function renderIngameCompact(s) {
  const r = s.rank, pl = (s.ingame && s.ingame.playlist) || s.playlist, se = s.session || {};
  const next = r && r.next_rank
    ? `<span class="sep"></span><span class="cx-sub">div <b class="num">+${r.next_division_in ?? "—"}</b> · ${esc(shortRank(r.next_rank))} <b class="num">+${r.next_rank_in ?? "—"}</b></span>` : "";
  const d = se.mmr_delta;
  $("ingame").style.setProperty("--rc", r ? FAMILY_COLOR(r.family) : "var(--accent)");
  $("ingame").innerHTML = `<div class="cx">${badge(r, 30)}
      <div class="cx-main"><div class="cx-mmr num"><span id="ig-mmr">${fmt(s.mmr)}</span></div><div class="cx-sub">${rankLine(r, pl)}</div></div>
      ${next}<span class="sep"></span>
      <span class="cx-sub"><b class="w">${se.wins || 0}V</b> <b class="l">${se.losses || 0}D</b></span>
      ${streakMini(s.streak)}
      ${d != null ? `<span class="cx-sub"><b class="${d > 0 ? "w" : d < 0 ? "l" : ""}">${sign(d)}</b></span>` : ""}
      ${goalChip(s.ingame && s.ingame.goal, true)}
    </div>${thinBar(r)}`;
  animateNumber($("ig-mmr"), s.mmr);
}

function renderPostgameCompact(s) {
  const p = s.postgame; if (!p) return;
  const V = { W: ["VICTOIRE", "w"], L: ["DÉFAITE", "l"], A: ["ABANDON", "a"] }[p.result] || ["FIN", ""];
  const ra = p.rank_after, rc = rankChange(p);
  $("postgame").style.setProperty("--rc", V[1] === "w" ? "var(--win)" : V[1] === "l" ? "var(--loss)" : V[1] === "a" ? "var(--abandon)" : "var(--accent)");
  $("postgame").style.setProperty("--cc", rc ? rc.cc : "");
  const pill = !rc ? "" : `<span class="cx-pill cx-keep ${rc.kind === "down" ? "down" : "up"} pop">${
    rc.kind === "up" ? "Promotion !" : rc.kind === "down" ? "Rétrogradation" : `Div ${esc(ra.division)} !`}</span>`;
  $("postgame").innerHTML = `${rc ? rc.burst : ""}<div class="cx">
      <span class="cx-verdict cx-keep ${V[1]}">${V[0]}</span>
      ${p.score_my != null ? `<span class="cx-sub num"><b>${p.score_my}</b> – ${p.score_opp}${p.overtime ? " · prol." : ""}</span>` : ""}
      ${myStats(p, true)}
      ${p.mmr_before != null ? `<span class="sep"></span><span class="cx-sub num">${fmt(p.mmr_before)} → <b>${fmt(p.mmr_after)}</b></span>
        <span class="cx-pill cx-keep ${p.delta > 0 ? "up" : p.delta < 0 ? "down" : ""}" title="${p.exact ? "MMR confirmé" : "Estimation"}">${p.exact ? "" : "≈"}${sign(p.delta)}</span>` : ""}
      ${ra ? `<span class="sep"></span>${withClass(badge(ra, 24), rc && rc.badgeClass)}<span class="cx-sub"><b>${esc(shortRank(ra.name))}${ra.division ? " · " + ra.division : ""}</b></span>` : ""}
      ${pill}
      ${streakMini(s.streak)}
    </div>${goalHtml(s.goal, true)}${s.tilt && p.result !== "W" ? `<div class="cx cx-tilt"><span class="cx-sub">${tiltText(s.tilt)}</span></div>` : ""}<div class="timer" id="pg-timer"></div>`;
  startTimer(p);
}

function renderPlayersCompact(s) {
  const P = s.players; if (!P) return;
  const order = P.my_team === 1 ? [1, 0] : [0, 1];
  const enc = (r) => {
    if (r.is_me) return "toi";
    if (r.bot) return "bot";
    const e = r.encounters;
    if (!e || !e.count) return "";
    const w = (e.with_wins || 0) + (e.against_wins || 0);
    return `${e.count}× · ${w}V-${e.count - w}D`;
  };
  const html = order.map((t) => {
    const rows = P.rows.filter((r) => r.team === t);
    if (!rows.length) return "";
    return `<div class="cx-team" style="--tc:${t === 0 ? "var(--blue)" : "var(--orange)"}">${rows.map((r) => `
      <div class="cx-prow ${r.is_me ? "me" : ""}">${badge(r.rank, 22)}<span class="nm">${platTag(r, "pf")}${esc(r.name)}</span>
        <span class="mm">${fmt(r.mmr)}</span><span class="en">${r.rank_mode ? esc(r.rank_mode) + " · " : ""}${r.rank ? esc(shortRank(r.rank.name)) + (r.rank.division ? " · " + r.rank.division : "") : (r.rank_mode ? "MMR inconnu" : "")}${enc(r) ? ` · ${enc(r)}` : ""}</span></div>`).join("")}</div>`;
  }).join("");
  const warn = s.remote.enabled && s.remote.error ? `<div class="cx-sub" style="margin-top:6px">⚠ serveur MMR indisponible</div>` : "";
  $("players").innerHTML = html + warn;
}

function renderSessionCompact(s) {
  const r = s.rank, sv = s.session_view || { history: [] }, se = s.session || {}, d = se.mmr_delta;
  const hist = sv.history || [];
  $("session").style.setProperty("--rc", r ? FAMILY_COLOR(r.family) : "var(--accent)");
  $("session").innerHTML = `<div class="cx">${badge(r, 30)}
      <div class="cx-main"><div class="cx-mmr num"><span id="se-mmr">${fmt(s.mmr)}</span></div><div class="cx-sub">${rankLine(r, s.playlist)}</div></div></div>
    <div class="cx-spark">${hist.length > 1 ? sparkline(hist, false) : `<span class="empty">Courbe après quelques parties</span>`}</div>
    <div class="cx"><span class="cx-sub">Session <b class="w">${se.wins || 0}V</b> <b class="l">${se.losses || 0}D</b></span>
      ${d != null ? `<span class="sep"></span><span class="cx-sub"><b class="${d > 0 ? "w" : d < 0 ? "l" : ""}">${sign(d)}</b> MMR</span>` : ""}
      ${s.streak && s.streak.count ? `<span class="sep"></span>${streakMini(s.streak)}` : ""}</div>
    ${goalHtml(s.goal, true)}
    ${s.tilt ? `<div class="cx cx-tilt"><span class="cx-sub">${tiltText(s.tilt)}</span></div>` : ""}`;
  animateNumber($("se-mmr"), s.mmr);
}

let lastKey = {}, lastTeam = null;
/* Position de chaque overlay : ancre (9 positions), décalage en px, taille. */
const DEFAULT_LAYOUT = {
  ingame: { anchor: "bottom-left", x: 24, y: 24, scale: 1, style: "compact", opacity: 1 },
  postgame: { anchor: "top-center", x: 0, y: 130, scale: 1, style: "compact", opacity: 1 },
  players: { anchor: "middle-right", x: 24, y: 0, scale: 1, style: "compact", opacity: 1 },
  session: { anchor: "middle-left", x: 24, y: 0, scale: 1, style: "compact", opacity: 1 },
};
let lastLayout = "";
function applyLayout(layout) {
  const key = JSON.stringify(layout || {});
  if (key === lastLayout) return;
  lastLayout = key;
  for (const id of Object.keys(DEFAULT_LAYOUT)) {
    const L = { ...DEFAULT_LAYOUT[id], ...((layout || {})[id] || {}) };
    const el = $(id), z = Math.max(0.5, Math.min(2, Number(L.scale) || 1));
    const [v, h] = L.anchor === "center" ? ["middle", "center"] : String(L.anchor).split("-");
    // zoom agrandit aussi top/left : on divise les décalages pour qu'ils restent en pixels écran
    const x = (Number(L.x) || 0) / z, y = (Number(L.y) || 0) / z;
    Object.assign(el.style, { top: "", bottom: "", left: "", right: "", zoom: z });
    if (v === "top") el.style.top = `${y}px`;
    else if (v === "bottom") el.style.bottom = `${y}px`;
    else el.style.top = `calc(50% + ${y}px)`;
    if (h === "left") el.style.left = `${x}px`;
    else if (h === "right") el.style.right = `${x}px`;
    else el.style.left = `calc(50% + ${x}px)`;
    el.style.setProperty("--tx", h === "center" ? "-50%" : "0px");
    el.style.setProperty("--ty", v === "middle" ? "-50%" : "0px");
    el.style.transformOrigin = `${v === "bottom" ? "bottom" : "top"} ${h === "center" ? "center" : h}`;
    const st = ALL_STYLES.includes(L.style) ? L.style : "compact";
    [...el.classList].filter((c) => c.startsWith("st-") || c.startsWith("base-")).forEach((c) => el.classList.remove(c));
    el.classList.add(`st-${st}`, `base-${STYLE_BASE[st] || "compact"}`);
    el.classList.toggle("studio-layout", st.startsWith("studio-"));
    if (STYLE_PARENT[st]) el.classList.add(`st-${STYLE_PARENT[st]}`);
    el.style.setProperty("--op", String(Math.max(0.15, Math.min(1, Number(L.opacity) || 1))));
  }
}

window.rlUpdate = function (s) {
  if (s.demo && DEMO[s.demo]) {
    // Aperçu demandé par les paramètres : fausses données, vraie position
    s = { ...DEMO[s.demo], layout: s.layout, rank_icons: s.rank_icons, hotkeys: s.hotkeys || DEMO[s.demo].hotkeys };
  }
  applyLayout(s.layout);
  // Style « Équipe » : couleur de ton camp, gardée jusqu'à la fin de partie ; « Rang » : ton rang aussi sur les joueurs
  const team = [s.ingame, s.players].map((x) => x && x.my_team).find((t) => t === 0 || t === 1);
  if (team != null) lastTeam = team;
  else if (s.phase === "idle") lastTeam = null;
  for (const k of Object.keys(DEFAULT_LAYOUT)) {
    $(k).style.setProperty("--tm", lastTeam === 0 ? "var(--blue)" : lastTeam === 1 ? "var(--orange)" : "");
  }
  $("players").style.setProperty("--myrc", s.rank ? FAMILY_COLOR(s.rank.family) : "");
  const vis = s.visible || {};
  if (s.rank_icons && JSON.stringify(s.rank_icons) !== JSON.stringify(RANK_ICONS)) { RANK_ICONS = s.rank_icons; lastKey = {}; }
  // On ne reconstruit un panneau que si ses données ont changé (évite de casser les animations)
  const parts = {
    ingame: [styleOf(s, "ingame"), s.mmr, s.rank, s.session, s.streak, s.playlist, s.ingame && s.ingame.playlist,
             s.ingame && s.ingame.goal],
    postgame: [styleOf(s, "postgame"), s.postgame && { ...s.postgame, seconds_left: 0 }, s.session, s.streak, s.tilt, s.goal],
    players: [styleOf(s, "players"), s.players, s.remote],
    session: [styleOf(s, "session"), s.mmr, s.rank, s.session, s.session_view, s.streak, s.playlist, s.account, s.tilt, s.goal],
  };
  const render = { ingame: renderIngame, postgame: renderPostgame, players: renderPlayers, session: renderSession };
  for (const k of Object.keys(render)) {
    const key = JSON.stringify(parts[k]);
    const becameVisible = vis[k] && !$(k).classList.contains("show");
    if (vis[k] && (key !== lastKey[k] || (k === "postgame" && becameVisible))) {
      try { render[k](s); } catch (e) { console.error(k, e); }
      lastKey[k] = key;
    }
    $(k).classList.toggle("show", !!vis[k]);
  }
  const st = $("status");
  const showStatus = !s.connected && (s.phase === "idle") && s.show_status;
  st.textContent = "En attente de Rocket League… (API de stats non joignable)";
  st.classList.toggle("show", !!showStatus);
};
