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
        self.freeplay_visible = True
        self._touchpad_was_down = False

    def set(self, action: str, on: bool) -> None:
        """Forcer un état (ex. « Masquer les overlays » coché dans le menu)."""
        self.state[action] = on

    def update(self, bindings: dict, key_down: Callable[[int], bool], pressed: set,
               enabled: bool = True, freeplay: bool = False) -> dict[str, bool]:
        touchpad_down = ("button", 14) in pressed
        if enabled and freeplay and touchpad_down and not self._touchpad_was_down:
            self.freeplay_visible = not self.freeplay_visible
        # Suit l'appui même hors freeplay : entrer en freeplay en maintenant le pavé ne bascule rien.
        self._touchpad_was_down = touchpad_down
        ordinary_pressed = pressed - {("button", 14)}
        for action in ACTIONS:
            b = bindings.get(action) or {}
            down = enabled and (
                (bool(b.get("key")) and key_down(int(b["key"]))) or binding_down(b.get("pad"), ordinary_pressed)
            )
            if b.get("mode", "hold") == "toggle":
                if down and not self._was_down[action]:
                    self.state[action] = not self.state[action]
            else:
                self.state[action] = down
            self._was_down[action] = down
        return dict(self.state)
