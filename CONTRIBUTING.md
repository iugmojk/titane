# Contributing to RLOverlay

RLOverlay is a small personal project at version 0.1.0. Bug reports, fixes, and focused improvements are
welcome. For a larger change, open an issue first so we can agree on the approach before you write code.

## Set up

You need Windows, Python 3.13 with the `py` launcher, and Git. Node.js is optional: it runs the tests for
the statistics panel's JavaScript.

```powershell
git clone https://github.com/iugmojk/titane.git
cd titane
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
```

`run.bat` creates the same `.venv` on first launch if you prefer.

## Work without the game

You don't need Rocket League for most changes. The overlays and the statistics panel have a demo mode with
invented data.

```powershell
.venv\Scripts\python -m http.server 8790 --bind 127.0.0.1
```

- Overlays: `http://localhost:8790/web/overlay.html?demo`. The toolbar at the bottom switches scenes and
  styles. Add `&scene=Galerie` to compare styles, `&style=<name>` to pick one, and `&capture` to hide the
  toolbar for screenshots.
- Statistics panel: `http://localhost:8790/web/stats.html?demo`.

Set `RLOVERLAY_HOME` to a temporary folder to run the app with isolated data instead of
`%APPDATA%\RLOverlay`.

## Check your change

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .
.venv\Scripts\ruff check
```

Both must pass before you open a pull request. The Python suite also runs the Node.js tests in
`tests/*.test.js` when `node` is on your `PATH`, and skips them otherwise. Tests that use Qt run it
offscreen, so no window opens. [DEVELOPMENT.md](DEVELOPMENT.md) explains how to run a single test or a
subset outside Windows.

Add or update tests with your change. In particular:

- A change to the shape of `Engine.view()` must update the overlay renderers, the `DEMO` fixture in
  `web/overlay-demo.js`, and pass `tests/test_view_contract.py`.
- A change to the configuration structure needs a `CONFIG_VERSION` bump, a `migrate()` step, and a test.
- A change to the database schema needs a migration and a test in `tests/test_schema.py`.

## Project rules

These rules keep RLOverlay safe to run next to an online game and safe to publish.

- **Read-only access to the game.** Use only the official Stats API (`127.0.0.1:49123`), `Launch.log`, and
  saved `.replay` files. Never inject code, read game memory, or send anything to the game or to a
  controller.
- **No login tokens.** Skip authentication tokens when reading `Launch.log`, and never store or log them.
- **No real data in the repository.** Fixtures, screenshots, and examples use invented names, IDs, and
  values. Keep `local.json`, `history.db`, API keys, and anything from `%APPDATA%\RLOverlay` out of Git.
- **No Psyonix or Epic assets.** Official rank icons stay in an ignored local `ranks\` folder. Screenshots
  for the documentation use the demo without `&icons`.
- **No audible sound in tests.** Tests may generate the chime as data but never play it.
- **Local network only.** New integrations talk to `127.0.0.1` unless the user configures an external
  service, as with the optional MMR servers.

## Style

The code, comments, docstrings, interface text, and commit messages are in French. Keep them in French so
the project stays consistent, and follow the surrounding style: Ruff enforces the rules in `ruff.toml` and
a 120-column limit, and the project has no formatter. Documentation for users and contributors is in
English. Write commit messages that describe the change in one line, with details in the body if needed.

## License

RLOverlay is licensed under the [GNU General Public License, version 3](LICENSE) (GPL-3.0-only).
