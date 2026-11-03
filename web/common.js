"use strict";
/* Commun à overlay.html et stats.html : petites aides d'affichage et badge de rang. */
const $ = (id) => document.getElementById(id);
const fmt = (n) => n == null ? "—" : Math.round(n).toLocaleString("fr-FR");
// Arrondi d'abord : −0,3 s'écrit ±0, pas −0
const sign = (n) => { if (n == null) return ""; const r = Math.round(n); return (r > 0 ? "+" : r < 0 ? "−" : "±") + Math.abs(r); };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PLATFORMS = { epic: "Epic", steam: "Steam", psn: "PS", xbox: "Xbox", switch: "Switch" };
const platTag = (r, cls) => PLATFORMS[r.platform] ? `<span class="${cls}">${PLATFORMS[r.platform]}</span>` : "";
const FAMILY_COLOR = (f) => `var(--r-${f || "unranked"})`;
const ROMAN = { I: 1, II: 2, III: 3 };

/* Badge de rang dessiné à la main (pas d'images du jeu) : écusson + chevrons selon le tier. */
let RANK_ICONS = {};
function badge(rank, size = 46) {
  const icon = RANK_ICONS[String(rank ? rank.tier : 0)];
  if (icon) return `<span class="badge" style="width:${size}px;height:${size}px"><img src="${esc(icon)}" alt="" style="width:100%;height:100%;object-fit:contain"></span>`;
  const fam = rank ? rank.family : "unranked";
  const c = FAMILY_COLOR(fam);
  const lvl = rank ? (ROMAN[rank.name.split(" ").pop()] || 0) : 0;
  const ssl = fam === "ssl";
  let chev = "";
  for (let i = 0; i < lvl; i++) {
    const y = 39 - i * 7;
    chev += `<path d="M16 ${y} L24 ${y - 5} L32 ${y}" fill="none" stroke="${c}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`;
  }
  const gem = {
    unranked: `<circle cx="24" cy="21" r="5" fill="none" stroke="${c}" stroke-width="2"/>`,
    bronze: `<rect x="19" y="15" width="10" height="10" rx="2" transform="rotate(45 24 20)" fill="${c}"/>`,
    silver: `<rect x="18.5" y="14.5" width="11" height="11" rx="1.5" transform="rotate(45 24 20)" fill="${c}"/>`,
    gold: `<path d="M24 11 L30 20 L24 29 L18 20 Z" fill="${c}"/>`,
    platinum: `<path d="M24 10 L31 16 L28.5 27 L19.5 27 L17 16 Z" fill="${c}"/>`,
    diamond: `<path d="M17 16 L21 11 L27 11 L31 16 L24 29 Z" fill="${c}"/><path d="M17 16 H31 M21 11 L24 16 L27 11 M24 16 V29" stroke="rgba(10,13,24,.55)" stroke-width="1" fill="none"/>`,
    champion: `<path d="M16 25 L17 13 L21 18 L24 10 L27 18 L31 13 L32 25 Z" fill="${c}"/>`,
    gc: `<path d="M24 8 L27 16 L35 17 L29 22 L31 30 L24 26 L17 30 L19 22 L13 17 L21 16 Z" fill="${c}"/>`,
    ssl: `<path d="M24 7 L27.5 16 L37 17 L30 23 L32 32 L24 27 L16 32 L18 23 L11 17 L20.5 16 Z" fill="#fff"/>`,
  }[fam];
  return `<span class="badge" style="width:${size}px;height:${size * 56 / 48}px;--glow:${ssl || fam === "gc" || fam === "champion" ? c : "transparent"}">
    <svg viewBox="0 0 48 56" aria-hidden="true">
      <defs><linearGradient id="g${fam}${lvl}" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="${ssl ? "#c9b6ff" : c}" stop-opacity=".38"/><stop offset="1" stop-color="${ssl ? "#5bd6ff" : c}" stop-opacity=".08"/>
      </linearGradient></defs>
      <path d="M24 2 L44 10 V30 C44 42 35 50 24 54 C13 50 4 42 4 30 V10 Z" fill="url(#g${fam}${lvl})" stroke="${c}" stroke-width="2"/>
      ${gem}${ssl ? "" : chev}
    </svg></span>`;
}
