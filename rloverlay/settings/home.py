"""Page d'accueil : rang et MMR en direct, session, dernières parties et actions rapides."""

from __future__ import annotations

import time
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .theme import RANK_COLORS, RESULT_MARKS, glyph_icon
from .widgets import ResponsiveGrid, ResponsiveRow, card, label, scroll_page


class HomePage:
    """Partie de SettingsWindow : l'accueil (voir window.SettingsWindow pour l'état partagé)."""

    def _page_home(self) -> QWidget:
        # Rang et MMR du mode suivi
        self.home_icon = QLabel()
        self.home_icon.setFixedSize(84, 84)
        self.home_icon.setAlignment(Qt.AlignCenter)
        self.home_mode = label("", "kicker")
        self.home_mmr = label("—", "heroMmr")
        self.home_rank = label("", "heroRank")
        self.home_rank.setTextFormat(Qt.RichText)
        self.home_next = label("", "hint")
        self.home_phase = QLabel("")
        self.home_phase.setObjectName("pill")
        ident = QVBoxLayout()
        ident.setSpacing(2)
        ident.addWidget(self.home_mode)
        ident.addWidget(self.home_mmr)
        ident.addWidget(self.home_rank)
        ident.addWidget(self.home_next)
        hero = QFrame()
        hero.setObjectName("hero")
        hero_row = QHBoxLayout(hero)
        hero_row.setContentsMargins(20, 18, 20, 18)
        hero_row.setSpacing(18)
        hero_row.addWidget(self.home_icon, 0, Qt.AlignTop)
        hero_row.addLayout(ident, 1)
        hero_row.addWidget(self.home_phase, 0, Qt.AlignTop)

        # Dernières parties de la session
        self.home_matches = QVBoxLayout()
        self.home_matches.setSpacing(0)
        matches = card(label("Dernières parties", "h2"), self.home_matches)

        # Actions immédiates, sans passer par « Enregistrer »
        self.reset_stats = QPushButton("Nouvelle session")
        self.reset_stats.setObjectName("quick")
        self.reset_stats.setToolTip("Remet victoires, défaites, série et progression à zéro, tout de suite. "
                                    "Tes rangs et ton historique sont conservés ; une partie en cours comptera "
                                    "dans la nouvelle session.")
        self.reset_stats.setEnabled(self.on_reset_session is not None)
        self.reset_stats.clicked.connect(self._reset_session)
        self.session_card = QPushButton("Carte de session")
        self.session_card.setObjectName("quick")
        self.session_card.setToolTip("Une image de ta session (bilan, MMR, courbe, tes stats) à partager : "
                                     "copiée dans le presse-papiers et enregistrée dans Téléchargements.")
        self.session_card.setEnabled(self.on_session_card is not None)
        self.session_card.clicked.connect(self._session_card)
        self.session_feedback = label("", "ok")
        self.session_feedback.setWordWrap(True)
        self.session_feedback.hide()
        actions = [label("Actions rapides", "h2")]
        for action in self.toggles:
            btn = QPushButton(action.text().split(" (")[0])  # « Toujours afficher (même hors du jeu) » : trop long
            btn.setToolTip(action.text())
            btn.setObjectName("quick")
            btn.setCheckable(True)
            btn.setChecked(action.isChecked())
            btn.toggled.connect(action.setChecked)
            action.toggled.connect(btn.setChecked)  # F8 ou le menu de l'icône restent synchronisés
            actions.append(btn)
        actions += [self.session_card, self.reset_stats, self.session_feedback]
        quick = card(*actions)
        # Actions à droite des parties, ou dessous quand la fenêtre est étroite
        lower_row = ResponsiveRow(640, (matches, 1), (quick, 0), side_width=260)

        self.session_metrics = {}
        metric_cards = []
        for key, title in (("wins", "Victoires"), ("losses", "Défaites"), ("mmr_delta", "MMR de la session"),
                           ("streak", "Série en cours")):
            value = label("—", "metric")
            self.session_metrics[key] = value
            metric_cards.append(card(label(title.upper(), "kicker"), value))
        metric_row = ResponsiveGrid(metric_cards, 150, columns=(1, 2, 4), spacing=8)
        self.session_info = label("", "hint")
        return scroll_page(hero, metric_row, self.session_info, lower_row)

    def _refresh_home(self) -> None:
        """Rang, phase et dernières parties, depuis le dernier état envoyé à l'overlay."""
        view = self.dashboard() if self.dashboard else None
        if not view:
            key = None
        else:
            post = view.get("postgame") or {}
            key = (view.get("connected"), view.get("phase"), view.get("mmr"), view.get("playlist", {}).get("id"),
                   str(view.get("rank")), str((view.get("ingame") or {}).get("score")), post.get("delta"),
                   str((view.get("session") or {}).get("matches")))
        if key == self._home_key and self._home_key is not None:
            return
        self._home_key = key
        if not view:
            self.home_mode.setText("EN ATTENTE")
            self.home_mmr.setText("—")
            self.home_rank.setText("Lance Rocket League : ton rang s'affichera ici.")
            self.home_next.setText("")
            self.home_phase.hide()
            self.home_icon.clear()
            self._fill_matches([])
            return

        acc = view.get("account") or {}
        mode = (view.get("playlist") or {}).get("name") or ""
        self.home_mode.setText(" · ".join(p for p in (acc.get("name"), mode) if p).upper())
        mmr = view.get("mmr")
        self.home_mmr.setText("—" if mmr is None else f"{round(mmr):,}".replace(",", " "))
        rank = view.get("rank")
        if rank:
            color = RANK_COLORS.get(rank.get("family"), "#F4F4F6")
            div = f" · Div {rank['division']}" if rank.get("division") else ""
            self.home_rank.setText(f'<span style="color:{color}">{rank["name"]}</span>{div}')
            steps = []
            if rank.get("next_division_in") is not None:
                steps.append(f"+{rank['next_division_in']} pour la division suivante")
            if rank.get("next_rank_in") is not None:
                steps.append(f"+{rank['next_rank_in']} pour {rank['next_rank']}")
            self.home_next.setText(" · ".join(steps))
        else:
            self.home_rank.setText("Mode non classé" if mmr is not None or mode else "MMR pas encore connu")
            self.home_next.setText("")
        icon = self.rank_icons.get(str(rank["tier"])) if rank else None
        if icon:
            self.home_icon.setPixmap(QIcon(str(icon)).pixmap(QSize(84, 84)))
        else:
            self.home_icon.setPixmap(glyph_icon("").pixmap(QSize(40, 40)))  # étoile, sans logo officiel

        phase, ingame = view.get("phase"), view.get("ingame") or {}
        if not view.get("connected"):
            text = "○ Jeu non connecté"
        elif phase == "match":
            score = ingame.get("score") or []
            my = ingame.get("my_team")
            if len(score) == 2 and my in (0, 1):
                text = f"● En partie · {score[my]} – {score[1 - my]}"
            else:
                text = "● En partie"
        elif phase == "postgame":
            text = "● Fin de partie"
        elif phase == "freeplay":
            text = "● Freeplay"
        else:
            text = "● Au menu"
        self.home_phase.setText(text)
        self.home_phase.setProperty("tone", "ok" if view.get("connected") else "")
        self.home_phase.style().unpolish(self.home_phase)
        self.home_phase.style().polish(self.home_phase)
        self.home_phase.show()
        self._fill_matches((view.get("session") or {}).get("matches") or [])

    def _fill_matches(self, matches: list[dict]) -> None:
        while self.home_matches.count():
            w = self.home_matches.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        if not matches:
            self.home_matches.addWidget(label("Aucune partie dans cette session pour l'instant.", "hint"))
            return
        for m in matches:
            mark, color = RESULT_MARKS.get(m.get("result"), ("·", "#8E8E9A"))
            score = f"{m['score_my']} – {m['score_opp']}" if m.get("score_my") is not None else ""
            d = m.get("delta")
            color = "#4ADE80" if d is not None and d > 0 else "#F87171" if d is not None and d < 0 else "#8E8E9A"
            delta = "" if d is None else (f'<span style="color:{color}">'
                                          f'{d:+d}{"" if m.get("exact") else " ≈"}</span>')
            at = time.strftime("%H:%M", time.localtime(m["at"])) if m.get("at") else ""
            row = QLabel(f'<table width="100%"><tr><td width="28"><b style="color:{color}">{mark}</b></td>'
                         f'<td>{m.get("playlist") or ""}</td><td width="70">{score}</td>'
                         f'<td width="60" align="right">{delta}</td>'
                         f'<td width="56" align="right" style="color:#8E8E9A">{at}</td></tr></table>')
            row.setObjectName("matchRow")
            self.home_matches.addWidget(row)

    def _refresh_session(self) -> None:
        self._refresh_home()
        if not self.session:
            self.session_info.setText("Les statistiques apparaîtront avec l'application en cours d'exécution.")
            self.game_status.hide()
            return
        state = self.session()
        for key in ("wins", "losses"):
            value = state.get(key)
            self.session_metrics[key].setText("—" if value is None else str(value))
        d = state.get("mmr_delta")
        self._metric("mmr_delta", "—" if d is None else f"{d:+d}",
                     "up" if d and d > 0 else "down" if d and d < 0 else "")
        st = state.get("streak") or {}
        if st.get("count"):
            win = st.get("type") == "W"
            self._metric("streak", f"{st['count']} {'V' if win else 'D'}", "up" if win else "down")
        else:
            self._metric("streak", "—", "")
        self.session_info.setText(f"Mode suivi : {state.get('playlist') or 'inconnu'}")
        connected = bool(state.get("connected"))
        self.game_status.setText("● Jeu connecté" if connected else "○ En attente du jeu")
        if self.game_status.property("tone") != ("ok" if connected else ""):
            self.game_status.setProperty("tone", "ok" if connected else "")
            self.game_status.style().unpolish(self.game_status)
            self.game_status.style().polish(self.game_status)

    def _metric(self, key: str, text: str, tone: str) -> None:
        w = self.session_metrics[key]
        w.setText(text)
        if w.property("tone") != tone:
            w.setProperty("tone", tone)
            w.style().unpolish(w)
            w.style().polish(w)

    def _session_card(self) -> None:
        path = self.on_session_card() if self.on_session_card else None
        self.session_feedback.setText(f"✓ Image copiée · {path.name} dans {path.parent.name}" if path
                                      else "Aucune partie terminée dans cette session")
        self.session_feedback.show()

    def _reset_session(self) -> None:
        if self.on_reset_session:
            self.on_reset_session()
            self._refresh_session()
            self.session_feedback.setText("✓ Nouvelle session démarrée · historique conservé")
            self.session_feedback.show()
