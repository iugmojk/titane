# Titane · RLOverlay

[![GitHub release](https://img.shields.io/github/v/release/iugmojk/titane?include_prereleases)](https://github.com/iugmojk/titane/releases)
[![License: GPL-3.0-only](https://img.shields.io/badge/license-GPL--3.0--only-blue)](LICENSE)

RLOverlay is a Windows overlay for Rocket League. It shows matchmaking rating (MMR), rank, match results and session progress. The statistics dashboard uses your local match history.

![RLOverlay statistics dashboard showing synthetic match history and rank progression](docs/images/stats-demo.png)

- See post-match MMR changes, wins and losses, streaks and progress toward your next rank.
- Open the player list with a keyboard key or controller button.
- Review historical trends and analyze saved replays for boost and positioning statistics.

Version 0.1.0 is a source preview for Windows with a French interface. RLOverlay is an independent project. Psyonix and Epic Games are unaffiliated.

## Install on Windows

1. Install [Python 3.13](https://www.python.org/downloads/) with the Windows `py` launcher. Verify it with `py -3.13 --version`.
2. Download and extract the source ZIP from [GitHub Releases](https://github.com/iugmojk/titane/releases), or clone the repository.
3. Enable the game's Stats API by setting `PacketSendRate=30` and `Port=49123` in `Documents\My Games\Rocket League\TAGame\Config\TAStatsAPI.ini`. Restart the game after changing the file.
4. Set Rocket League to **Borderless Windowed** and run `run.bat`. The first run creates a local virtual environment and installs the required packages.
5. Double-click the tray icon to open the dashboard. Choose **Statistiques…** from the tray menu for match history.

Use `run.bat --settings` to open settings directly. See the [user guide](docs/usage.md) for overlay styles, saved replays and MMR sources.

## Try it without Rocket League

From the repository folder, serve the demo pages locally with Python.

```powershell
py -3.13 -m http.server 8790 --bind 127.0.0.1
```

Open the [overlay demo](http://127.0.0.1:8790/web/overlay.html?demo) or the [statistics demo](http://127.0.0.1:8790/web/stats.html?demo). Both use synthetic data and work without installing RLOverlay's Python dependencies. Stop the server with Ctrl+C.

![RLOverlay demo showing session, in-game, and player-list overlays with synthetic names](docs/images/overlay-demo.png)

## Game data

The app reads the local Psyonix Stats API, the game log and saved replays. The Windows overlay is a separate transparent window and uses no injection. Match data is stored locally. MMR lookups from external services are optional and described in the [user guide](docs/usage.md#other-players-mmr).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for tests and [DEVELOPMENT.md](DEVELOPMENT.md) for the architecture. Open a [GitHub issue](https://github.com/iugmojk/titane/issues) for bugs or feature requests and follow the [security policy](SECURITY.md) for private vulnerability reporting.

## License

RLOverlay is licensed under the [GNU General Public License v3.0 only](LICENSE).
