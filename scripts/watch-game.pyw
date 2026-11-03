"""Veilleur de RLOverlay : ouvre l'app quand Rocket League démarre (voir rloverlay/autostart.py).

Inscrit au démarrage de Windows par l'option « Ouvrir RLOverlay quand Rocket League démarre ».
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rloverlay.autostart import main  # noqa: E402

sys.exit(main())
