"""Carte de session en PNG, à partager (Discord, réseaux) : bilan, MMR, courbe et tes stats de la session.

Dessinée avec Qt (QPainter) à partir de l'historique local ; enregistrée dans Téléchargements et copiée dans
le presse-papiers. Ni identifiant ni adresse : seulement ton pseudo, celui que le jeu affiche.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen

from . import APP_NAME
from .ranks import RankTable, is_ranked, playlist_key, playlist_name
from .store import Store

W, H = 1200, 630  # format des aperçus de lien (Discord, réseaux)
BG, CARD, LINE = QColor("#0a0d17"), QColor("#151b2d"), QColor(255, 255, 255, 22)
TEXT, MUTED, FAINT = QColor("#eef2ff"), QColor("#94a0bf"), QColor("#5d6886")
WIN, LOSS, ACCENT, GOLD = QColor("#34d399"), QColor("#f87171"), QColor("#7c9cff"), QColor("#ffd166")
RANK_COLORS = {"unranked": "#8a93a8", "bronze": "#c27c45", "silver": "#c9d3de", "gold": "#f2c14e",
               "platinum": "#5fe0d0", "diamond": "#4f8dff", "champion": "#b06bff", "gc": "#ff4d5e", "ssl": "#ffffff"}
DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre")


def card_data(store: Store, ranks: RankTable, account: dict | None, since: float, playlist: int | None,
              include_casual: bool = True) -> dict | None:
    """Ce que montre la carte, ou None sans partie terminée dans la session."""
    if not account:
        return None
    matches = [m for m in store.recent_matches(account["id"], since=since, limit=500, include_casual=include_casual)
               if m["result"] in ("W", "L", "A")]
    if not matches:
        return None
    matches.reverse()  # de la plus ancienne à la plus récente
    wins = sum(m["result"] == "W" for m in matches)
    best = run = 0
    for m in matches:
        run = run + 1 if m["result"] == "W" else 0
        best = max(best, run)
    if playlist is None or not any(m["playlist"] == playlist for m in matches):
        playlist = matches[-1]["playlist"]
    same = [m for m in matches if m["playlist"] == playlist]
    hist = [h["mmr"] for h in store.mmr_history(account["id"], playlist, since=since)] if playlist is not None else []
    start = same[0]["mmr_before"] if same else None
    end = hist[-1] if hist else (same[-1]["mmr_after"] if same else None)
    curve = ([start] if start is not None else []) + hist
    mine = store.my_match_stats([m["id"] for m in matches])
    total = lambda k: sum(r[k] or 0 for r in mine)  # noqa: E731
    top = lambda k: max((r[k] for r in mine if r[k] is not None), default=None)  # noqa: E731
    key = playlist_key(playlist) if is_ranked(playlist) else None
    return {
        "name": account["name"], "playlist": playlist_name(playlist), "ranked": is_ranked(playlist),
        "started_at": matches[0]["started_at"], "ended_at": matches[-1]["ended_at"],
        "games": len(matches), "wins": wins, "losses": len(matches) - wins, "best_streak": best,
        "mmr_start": start, "mmr_end": end,
        "mmr_delta": round(end - start) if start is not None and end is not None else None,
        "rank": ranks.info(key, end) if key and end is not None else None,
        "rank_start": ranks.info(key, start) if key and start is not None else None,
        "curve": curve[-60:],
        "goals": total("goals"), "assists": total("assists"), "saves": total("saves"), "shots": total("shots"),
        "fastest_goal": top("fastest"), "hit_max": top("hit_max"),
    }


def _font(size: float, weight: QFont.Weight = QFont.Normal, family: str = "Segoe UI") -> QFont:
    f = QFont(family)
    f.setPixelSize(int(size))
    f.setWeight(weight)
    return f


def _num_font(size: float) -> QFont:
    return _font(size, QFont.Bold, "Bahnschrift")


def _signed(n: float | None) -> str:
    if n is None:
        return "—"
    r = round(n)
    return ("+" if r > 0 else "−" if r < 0 else "±") + f"{abs(r):,}".replace(",", " ")


def _int(n: float | None) -> str:
    return "—" if n is None else f"{round(n):,}".replace(",", " ")


def _date_line(start: float, end: float) -> str:
    d = datetime.fromtimestamp(start)
    mins = max(1, round((end - start) / 60))
    span = f"{mins} min" if mins < 60 else f"{mins // 60} h {mins % 60:02d}"
    return (f"{DAYS[d.weekday()].capitalize()} {d.day} {MONTHS[d.month - 1]} · "
            f"{d:%H:%M} → {datetime.fromtimestamp(end):%H:%M} · {span}")


def render(data: dict, rank_icon: Path | None = None) -> QImage:
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    rank = data.get("rank")
    tint = QColor(RANK_COLORS.get(rank["family"], "#7c9cff")) if rank else ACCENT

    # Fond : dégradé sombre, halo à la couleur du rang
    p.fillRect(0, 0, W, H, BG)
    glow = QLinearGradient(0, 0, W, H)
    c = QColor(tint)
    c.setAlpha(46)
    glow.setColorAt(0, c)
    glow.setColorAt(0.55, QColor(0, 0, 0, 0))
    p.fillRect(0, 0, W, H, glow)
    p.fillRect(0, 0, W, 6, tint)

    # En-tête
    p.setPen(MUTED)
    p.setFont(_font(15, QFont.Bold))
    p.drawText(QRectF(56, 38, 700, 22), Qt.AlignLeft, f"{APP_NAME.upper()} · SESSION · {data['playlist'].upper()}")
    p.setPen(TEXT)
    p.setFont(_font(34, QFont.Bold))
    p.drawText(QRectF(56, 62, 760, 46), Qt.AlignLeft, data["name"])
    p.setPen(MUTED)
    p.setFont(_font(17))
    p.drawText(QRectF(56, 110, 760, 26), Qt.AlignLeft, _date_line(data["started_at"], data["ended_at"]))

    # Rang et MMR, alignés à droite (logo de rang au bord s'il est fourni)
    right = W - 56
    icon = QImage(str(rank_icon)) if rank_icon and rank_icon.exists() else None
    if icon is not None and not icon.isNull():
        p.drawImage(QRectF(right - 116, 36, 116, 116), icon)
        right -= 132
    p.setPen(TEXT)
    p.setFont(_num_font(48))
    p.drawText(QRectF(right - 340, 40, 340, 58), Qt.AlignRight | Qt.AlignVCenter, _int(data["mmr_end"]))
    p.setPen(tint if rank else MUTED)
    p.setFont(_font(17, QFont.DemiBold))
    rank_txt = (f"{rank['name']}" + (f" · div {rank['division']}" if rank.get("division") else "")) if rank \
        else ("MMR casual" if not data["ranked"] else "")
    p.drawText(QRectF(right - 340, 98, 340, 26), Qt.AlignRight, rank_txt)
    start_rank = data.get("rank_start")
    if rank and start_rank and start_rank.get("name") != rank.get("name"):
        up = bool(data["mmr_delta"] and data["mmr_delta"] > 0)
        p.setPen(GOLD if up else MUTED)
        p.setFont(_font(14, QFont.DemiBold))
        p.drawText(QRectF(right - 340, 124, 340, 22), Qt.AlignRight,
                   ("Promu depuis " if up else "Depuis ") + start_rank["name"])

    # Bandeau de chiffres
    def block(x: float, w: float, value: str, caption: str, colour: QColor = TEXT) -> None:
        p.setBrush(CARD)
        p.setPen(QPen(LINE, 1))
        p.drawRoundedRect(QRectF(x, 178, w, 150), 14, 14)
        p.setPen(colour)
        p.setFont(_num_font(56))
        p.drawText(QRectF(x, 196, w, 76), Qt.AlignCenter, value)
        p.setPen(MUTED)
        p.setFont(_font(16))
        p.drawText(QRectF(x, 276, w, 30), Qt.AlignCenter, caption)

    rate = round(data["wins"] / data["games"] * 100) if data["games"] else 0
    delta = data["mmr_delta"]
    block(56, 250, f"{data['wins']}V · {data['losses']}D", f"{data['games']} parties · {rate} % de victoires")
    tone = WIN if delta and delta > 0 else LOSS if delta and delta < 0 else TEXT
    block(326, 250, _signed(delta), "MMR sur la session", tone)
    block(596, 250, str(data["best_streak"]), "victoires d'affilée au mieux")

    # Courbe de MMR de la session
    cx, cy, cw, ch = 866, 178, 278, 150
    p.setBrush(CARD)
    p.setPen(QPen(LINE, 1))
    p.drawRoundedRect(QRectF(cx, cy, cw, ch), 14, 14)
    p.setPen(FAINT)
    p.setFont(_font(13, QFont.DemiBold))
    p.drawText(QRectF(cx + 16, cy + 12, cw - 32, 18), Qt.AlignLeft, "COURBE DE MMR")
    pts = data["curve"]
    if len(pts) >= 2:
        lo, hi = min(pts), max(pts)
        pad = max(6.0, (hi - lo) * 0.15)
        lo, hi = lo - pad, hi + pad
        xs = [cx + 16 + i * (cw - 32) / (len(pts) - 1) for i in range(len(pts))]
        ys = [cy + 40 + (1 - (v - lo) / (hi - lo)) * (ch - 56) for v in pts]
        path = QPainterPath(QPointF(xs[0], ys[0]))
        for x, y in zip(xs[1:], ys[1:]):
            path.lineTo(x, y)
        area = QPainterPath(path)
        area.lineTo(xs[-1], cy + ch - 10)
        area.lineTo(xs[0], cy + ch - 10)
        fill = QLinearGradient(0, cy, 0, cy + ch)
        a = QColor(ACCENT)
        a.setAlpha(70)
        fill.setColorAt(0, a)
        fill.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillPath(area, fill)
        p.setPen(QPen(ACCENT, 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setBrush(ACCENT)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(xs[-1], ys[-1]), 5, 5)
    else:
        p.setPen(FAINT)
        p.setFont(_font(14))
        p.drawText(QRectF(cx, cy, cw, ch), Qt.AlignCenter, "Courbe de MMR\nindisponible")

    # Tes stats
    stats = [(str(data["goals"]), "buts"), (str(data["assists"]), "passes déc."), (str(data["saves"]), "arrêts"),
             (str(data["shots"]), "tirs"),
             (f"{_int(data['fastest_goal'])} km/h" if data["fastest_goal"] else "—", "but le plus rapide"),
             (f"{_int(data['hit_max'])} km/h" if data["hit_max"] else "—", "frappe la plus forte")]
    sw = (W - 112 - 5 * 14) / 6
    for i, (value, caption) in enumerate(stats):
        x = 56 + i * (sw + 14)
        p.setBrush(CARD)
        p.setPen(QPen(LINE, 1))
        p.drawRoundedRect(QRectF(x, 352, sw, 124), 14, 14)
        p.setPen(TEXT)
        p.setFont(_num_font(38 if "km/h" not in value else 30))
        p.drawText(QRectF(x, 370, sw, 58), Qt.AlignCenter, value)
        p.setPen(MUTED)
        p.setFont(_font(15))
        p.drawText(QRectF(x, 430, sw, 26), Qt.AlignCenter, caption)

    # Pied
    p.setPen(QPen(LINE, 1))
    p.drawLine(56, 524, W - 56, 524)
    p.setPen(FAINT)
    p.setFont(_font(14))
    p.drawText(QRectF(56, 542, W - 112, 24), Qt.AlignLeft,
               "Bilan tous modes" + (" ; MMR et rang du " + data["playlist"] if data["mmr_end"] is not None else ""))
    p.drawText(QRectF(56, 542, W - 112, 24), Qt.AlignRight, f"{APP_NAME} · overlay perso pour Rocket League")
    p.end()
    return img


def default_name(at: float | None = None) -> str:
    return f"RLOverlay-session-{datetime.fromtimestamp(at or time.time()):%Y-%m-%d-%H%M}.png"
