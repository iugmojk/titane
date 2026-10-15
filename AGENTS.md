# RLOverlay — consignes des agents

Carbone : Titane (Ti, Z=22). RLOverlay reste le nom de l'application, de
`APP_NAME` et du dossier `%APPDATA%\RLOverlay`. Règles communes et registre
(`registry/projects.yaml`) à la racine de `C:\dev`.

Overlay Rocket League en Python 3.13 (paquet `rloverlay/`, interface `web/`).

- Lancer : `run.bat` (crée `.venv` au besoin), `run.bat --settings` pour les
  paramètres. Le lancer soi-même : depuis l'app Claude Desktop, `%APPDATA%`
  est virtualisé.
- Tester : `.venv\Scripts\python -m unittest discover -s tests -t .`
- Aperçu sans jeu : `.venv\Scripts\python -m http.server 8790 --bind 127.0.0.1`
  puis `http://localhost:8790/web/overlay.html?demo&icons`.
- Anticheat : lecture seule de l'API de stats Psyonix (`127.0.0.1:49123`) et de
  `Launch.log`, sans jamais en lire ni stocker les jetons de connexion.
  Ne rien injecter dans le jeu.
- Données locales hors Git : `local.json` et `%APPDATA%\RLOverlay\`.
- Détails : `README.md`.
