# RLOverlay — agent instructions

A Rocket League overlay written in Python 3.13 (the `rloverlay/` package and
the interface in `web/`).

- Run `run.bat` to start the app (it creates `.venv` when needed), or
  `run.bat --settings` to open the settings.
- Run the tests with `.venv\Scripts\python -m unittest discover -s tests -t .`.
- For a preview without the game, run
  `.venv\Scripts\python -m http.server 8790 --bind 127.0.0.1`, then open
  `http://localhost:8790/web/overlay.html?demo&icons`.
- For anti-cheat compatibility, use read-only access to the Psyonix Stats API
  (`127.0.0.1:49123`) and `Launch.log`. Skip login tokens when reading the log
  and never store them. Never inject anything into the game.
- Keep local data (`local.json` and `%APPDATA%\RLOverlay\`) out of Git.
- See [README.md](README.md) for details.
