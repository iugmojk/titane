# Development notes

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup and project rules, and [AGENTS.md](AGENTS.md) for the
short instructions given to coding agents.

## Additional commands

- Run a single test with `.venv\Scripts\python -m unittest tests.test_core.TestEngine.test_full_match_flow`.
- Outside Windows or without a `.venv` (for example, in a cloud session), run
  `python3 -m unittest tests.test_core` without extra dependencies. The same applies to
  `tests.test_settings` except for `TestSettingsWindow`, which requires PySide6 and sets
  `QT_QPA_PLATFORM=offscreen`.
- Run `.venv\Scripts\ruff check`. The rules in `ruff.toml` cover likely errors and a 120-column
  limit. Install Ruff with `pip install -r requirements-dev.txt`. The project has no formatter.
  Follow the existing style, including French comments, docstrings, UI text, and commit messages.
- Set `RLOVERLAY_HOME=<directory>` to override `%APPDATA%\RLOverlay` and test with isolated data.

## Architecture

Three producer threads feed `Engine`, then the Qt event loop sends the resulting state to the web page.

- `statsapi.StatsApiClient` reads concatenated JSON over TCP, reconnects automatically, and calls
  `Engine.on_stats_event` and `on_stats_status`.
- `launchlog.LogTailer` follows `Launch.log`, replays existing lines with `replay=True`, and detects
  new log files. It passes lines through `LogParser` to `Engine.on_log_event`. The parser has no
  global state and can be tested one line at a time.
- `remote_mmr.RemoteMmr` queues requests, caches results, enforces a minimum interval, and calls
  `Engine.on_remote_result`.

`engine.Engine` combines the sources. Calls from producer threads acquire `self.lock` and set
`dirty`. The engine has no Qt dependency. Its `phase` state machine uses
`idle | match | postgame | freeplay`. `view()` returns the complete dictionary for display.

In `app.App`, an 80 ms `QTimer` (`_fast_tick`) reads controllers and keyboard shortcuts via
`BindingTracker`, calls `engine.view()` if `dirty` is set, and applies visibility, foreground, and
preview settings. It pushes state via `runJavaScript("window.rlUpdate(...)")` only when the JSON
changes. A second timer calls `engine.tick()` every second to end the post-game phase and run
delayed remote MMR requests.

The overlay (`web/overlay.html`, `overlay.css`, `overlay.js`, and `overlay-demo.js`) runs without
a build step. `rlUpdate(state)` positions each overlay with `applyLayout`, then calls `renderX`
for the “Carte” style. This delegates to `renderXCompact` for Compact and Minimal. Minimal uses
the same markup with different CSS via `st-minimal`. **The dictionary returned by `Engine.view()`
is the contract between Python and JavaScript.** When changing its shape, update the render
functions and the `DEMO` fixture in `overlay-demo.js`. The `?demo` query parameter and the
“Aperçu” settings button both use the fixture. The button sends `{"demo": <name>, "layout": …}`.
`tests/test_view_contract.py` compares the keys on both sides. Add any key sent by Python and
unused by the UI to `PY_ONLY_OK` with an explanation.

The statistics panel uses `web/stats.html`, `stats.css`, `stats.js`, `stats-sheets.js` (detail
views), `stats-demo.js` (demo and initialization), `statscore.js` (calculations tested with
Node.js), and `extras/` (one card per file).

The cards added on 2026-11-12 each have a file in `web/extras/` for calculation and rendering, and a
test in `tests/<name>.test.js`. They cover recent form (`forme.js`), this week versus last week
(`semaine.js`), matches by rank (`rangs.js`), records (`records.js`), month-by-month results (`mois.js`),
results after losing streaks (`serie.js`), when you score (`minutes.js`), close matches and blowouts
(`ecarts.js`), and results before and after a selected date over seven days, 30 days, or the full history
(`avantapres.js`). Each card registers with `rlExtra(draw)` and redraws with the page. To disable one
without Git, remove its `<!-- Tn --><script …>` line from `web/stats.html`. The local server only serves
simple filenames from `web/extras/`.

The engine (`rloverlay/engine/`) consists of `core.py` (shared state, log, MMR server, session),
`match.py` (current match), and `view.py` (data displayed by the overlays). The settings window
(`rloverlay/settings/`) uses `window.py`, `home.py` (dashboard), `pages.py` (settings),
`widgets.py`, and `theme.py`. Both web pages share `web/common.js` and `web/common.css` for
rank badges and display helpers.

### Implementation details

- **Match playlist** comes from the most recent matchmaking search in the log because the
  Stats API omits it. The engine consumes `Engine.queued` at the start of the match, within
  `QUEUE_WINDOW_SEC` of the search.
- **Exact MMR arrives later.** The log writes MMR at the next matchmaking search. The end screen
  shows an estimate from `Store.typical_delta` and the engine puts the match in `_pending_exact`.
  `_resolve_exact` uses the log or `_apply_remote_self` uses a server response requested
  `REMOTE_SELF_DELAY_SEC` after the match to update the database and display.
- In a party (`party_size > 1`), the engine ignores the log MMR because it belongs to the party
  leader. `mu_to_mmr` computes `mu × 20 + 100`.
- **Player IDs** use the format `platform:id` (lowercase Epic IDs, `ps4/ps5 → psn`, and
  `xboxone → xbox`). `launchlog.normalize_id`, `normalize_primary_id`, and `remote_mmr._norm_id`
  normalize IDs. Keep this format consistent across history, the remote cache, and account
  matching. Bots use `None`.
- **Remote MMR server**. `parse_players_response` walks the response and tolerates variations in
  its structure. `tests/fixtures/rls_players_response.json` captures the real response format.
  `skill` in the `leaderboard` block is a playlist ID. `played: false` means MMR is unavailable.
  On a 502 for a batch request, fall back to individual requests. Stop on 401 or 403.
- **Configuration**. On load, the app deep-merges `config.DEFAULTS` with the user file and
  writes the merged configuration back. When changing the *structure* of an existing key,
  increment `CONFIG_VERSION`, add a step to `migrate()`, and test it in `tests/test_settings.py`
  to preserve users’ choices. The settings window returns a full dictionary to `App.apply_config`,
  which updates `cfg` **in place** because the engine shares the same reference.
- **SQLite history** uses `history.db` in WAL mode with one connection shared between threads
  under `Store.lock`. `SCHEMA` creates tables in their latest form. `MIGRATIONS` upgrades existing
  databases using `PRAGMA user_version`. For a schema change, update `SCHEMA`, add a migration,
  and add a test to `tests/test_schema.py`. Leave databases from newer app versions untouched.
- **Intentionally caught exceptions** (`except Exception`) call `applog.swallowed("<location>")`,
  which logs the first exception of each type to `logs\rloverlay.log`. The app runs under `pythonw`,
  so `print` has nowhere to write.
- **Windows-specific modules**. `winutil` handles keys and the foreground window. `gamepad` uses
  winmm for read-only access. Never send reports to the controller. Both modules use `IS_WINDOWS`
  and return neutral values on other platforms so that the engine can be tested on Linux.
