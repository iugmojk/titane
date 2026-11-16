"""Carillon de l'app : un petit son de cloche synthétisé ici (aucun fichier ni son système de Windows).

Deux notes douces (mi puis si, une quinte au-dessus) avec une attaque courte et une décroissance
exponentielle, en mono 16 bits. Le volume se règle à la lecture (Paramètres → Avancé, 25 % par défaut).
La lecture passe par QtMultimedia (`Chime`), importé seulement quand on joue : ce module reste testable sans Qt.
"""

from __future__ import annotations

import io
import math
import struct
import wave
from pathlib import Path

RATE = 44_100
DURATION_SEC = 1.1
PEAK = 0.45          # crête du signal avant volume : le son reste doux même à 100 %
# (fréquence en Hz, départ en s, amplitude relative) : mi6 puis si6, avec un harmonique léger chacune
NOTES = ((1318.5, 0.0, 1.0), (2637.0, 0.0, 0.18), (1975.5, 0.16, 0.85), (3951.1, 0.16, 0.12))
DECAY = 4.2           # constante de décroissance (1/s)
ATTACK_SEC = 0.006    # attaque : évite le clic au début de chaque note


def samples(rate: int = RATE, duration: float = DURATION_SEC) -> list[float]:
    """Signal entre -PEAK et +PEAK, qui finit à zéro (fondu final de 50 ms)."""
    n = int(rate * duration)
    out = [0.0] * n
    for freq, start, amp in NOTES:
        first = int(start * rate)
        for i in range(first, n):
            t = (i - first) / rate
            env = min(1.0, t / ATTACK_SEC) * math.exp(-DECAY * t)
            out[i] += amp * env * math.sin(2 * math.pi * freq * t)
    top = max(abs(v) for v in out) or 1.0
    fade = int(0.05 * rate)
    for i in range(n - fade, n):
        out[i] *= (n - i) / fade
    return [v / top * PEAK for v in out]


def wav_bytes(rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", round(v * 32767)) for v in samples(rate)))
    return buf.getvalue()


def write_wav(path: Path) -> Path:
    """Écrit le carillon (seulement s'il manque ou a changé) et renvoie son chemin."""
    data = wav_bytes()
    try:
        if path.read_bytes() == data:
            return path
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class Chime:
    """Lecteur Qt du carillon. `play(volume)` : volume en % (0 = rien)."""

    def __init__(self, path: Path):
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QSoundEffect

        self.effect = QSoundEffect()
        self.effect.setSource(QUrl.fromLocalFile(str(write_wav(path))))

    def play(self, volume: float) -> None:
        v = max(0.0, min(100.0, float(volume))) / 100
        if v <= 0:
            return
        self.effect.setVolume(v)
        self.effect.play()
