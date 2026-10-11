"""Actions déclenchées par une touche clavier et / ou un bouton de manette.

Chaque action a un mode :
- "hold"   : actif tant que la touche / le bouton est maintenu (comme le tableau des scores du jeu) ;
- "toggle" : chaque appui inverse l'état.
"""

from __future__ import annotations

from typing import Callable

from .gamepad import binding_down

ACTIONS = ("players", "session", "hide_all")


class BindingTracker:
    def __init__(self) -> None:
        self.state = {a: False for a in ACTIONS}
        self._was_down = {a: False for a in ACTIONS}

    def set(self, action: str, on: bool) -> None:
        """Forcer un état (ex. « Masquer les overlays » coché dans le menu)."""
        self.state[action] = on

    def update(self, bindings: dict, key_down: Callable[[int], bool], pressed: set,
               enabled: bool = True) -> dict[str, bool]:
        for action in ACTIONS:
            b = bindings.get(action) or {}
            down = enabled and (
                (bool(b.get("key")) and key_down(int(b["key"]))) or binding_down(b.get("pad"), pressed)
            )
            if b.get("mode", "hold") == "toggle":
                if down and not self._was_down[action]:
                    self.state[action] = not self.state[action]
            else:
                self.state[action] = down
            self._was_down[action] = down
        return dict(self.state)
