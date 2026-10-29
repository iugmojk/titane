"""Emballe le logo PNG en ICO multirésolution, avec le Qt déjà fourni par l'app."""

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage


def main() -> None:
    assets = Path(__file__).resolve().parent.parent / "rloverlay" / "assets"
    image = QImage(str(assets / "rloverlay.png"))
    if image.isNull():
        raise SystemExit("Logo PNG introuvable ou illisible")
    sizes = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)  # 20/40 : affichage à 125 %, 96 : grandes icônes
    entries, payloads = [], []
    offset = 6 + 16 * len(sizes)
    for size in sizes:
        scaled = image.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        if not scaled.save(buffer, "PNG"):
            raise SystemExit("Encodage PNG impossible")
        data = bytes(buffer.data())
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
        payloads.append(data)
        offset += len(data)
    (assets / "rloverlay.ico").write_bytes(
        struct.pack("<HHH", 0, 1, len(sizes)) + b"".join(entries) + b"".join(payloads)
    )


if __name__ == "__main__":
    main()
