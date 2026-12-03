# RLOverlay

A Windows overlay for Rocket League with MMR (matchmaking rating), rank, wins and losses, streaks,
and MMR needed for the next rank. See your post-match results, review your session in free play,
or show the current players and their MMR with a keyboard key or controller button. Match history
is stored locally.

RLOverlay is an independent project with no affiliation with Psyonix or Epic Games.

## How RLOverlay reads game data

- Live data comes from the **official Psyonix Stats API** (`127.0.0.1:49123`). Enable it in
  `Documents\My Games\Rocket League\TAGame\Config\TAStatsAPI.ini` (`PacketSendRate=30`, `Port=49123`).
- The app reads MMR and account information from `Launch.log`, skipping login tokens without storing them.
- Controller input is read passively through winmm, the layer Rocket League also uses for DirectInput.
  The app sends nothing to the controller. Switching a DualSense to extended mode would break input in Rocket League.
- The overlay is a transparent Windows window above the game. It uses no code injection.

## Installation

You need **Windows**, **Rocket League**, and **Python 3.13** with the Windows Python launcher (`py`).
Check your Python installation with `py -3.13 --version` and enable the game's Stats API as described
above. Clone the repository with Git or download the ZIP of the `main` branch.

```powershell
git clone https://github.com/iugmojk/titane.git
cd titane
```

On first launch, `run.bat` creates a local virtual environment and installs the dependencies.

## Getting started

The RLOverlay interface uses French labels, quoted below where they help you find a control.

1. Set Rocket League to **Borderless Windowed**. Exclusive fullscreen hides overlays.
2. Double-click `run.bat`. The RLOverlay icon appears in the Windows notification area.
3. **Double-click the tray icon** or right-click it and select **Dashboard**. You can also open the dashboard
   with `run.bat --settings`.
4. Right-click the tray icon and select **Statistiques…** for your local history by playlist and time
   period. The panel includes an MMR chart with rank thresholds, peak MMR, a GitHub-style activity calendar,
   streaks, play habits, players you encounter most often, and a daily breakdown. Peak MMR uses confirmed or
   manually entered values (manual entries are marked ≈). It excludes overlay estimates.
   - **Face à tes adversaires** compares your team's average MMR, including yours, with your opponents'
     average MMR. It shows your win rate and MMR change by rating gap (±15, ±50). The panel counts ranked
     matches with known MMR from the MMR server or Tracker for every teammate and at least one opponent.
     This breakdown appears only in the statistics panel.
   - **Au fil de la session** shows your win rate by match number and identifies where your results drop
     noticeably, if they do. Matches less than 45 minutes apart count toward the same session.
   - **Lag et résultats** compares lag-free matches with matches affected by at least three freezes, a
     freeze lasting at least half a second, a disconnect, more than 5% internet packet loss or more than 15 ms
     of internet jitter, or matchmaking ping 30 ms above normal. The **Sans lag** filter at the top removes
     affected matches from the statistics. Match lists label them **LAG**.
   - **Tes coéquipiers** shows your record, the difference from your usual win rate, and MMR gained or
     lost together for each teammate you've played at least three matches with.
   - **Scénario des parties** tracks comebacks, blown leads, and your win rate after scoring or conceding
     first and while leading or trailing by one or two goals. It only uses matches with a complete goal record.
   - **Seul ou en groupe** compares your record and MMR when solo or in a party, and gives a breakdown by
     party member when the party makes up your whole team. The app reads party size from `Launch.log` at
     each matchmaking search. Earlier matches may lack this data.
   - **Quand tu joues le mieux** shows your win rate by time of day and day of the week. Sessions that go
     past midnight count toward the preceding evening.
   - **Par arène** groups arena variants such as night and storm when calculating win rates.
   - **Musique** compares matches with and without music and breaks them down by track and the most-played
     artist in each match. During matches, RLOverlay checks every five seconds. It queries Luma's
     `GET /v1/now_playing` endpoint, which reads Windows media sessions and prioritizes Spotify. If Luma
     is closed or lacks that endpoint, RLOverlay reads the Spotify window title (“Artist - Track”).
     The app only observes playback. Listening history stays in `match_music` in `history.db` and is
     excluded from exports. See **Avancé → Musique**.

   **Statistiques dans le navigateur** opens the same panel at `http://127.0.0.1:8791/`. Set `stats_port`
   in the configuration to change the port. The panel refreshes when you return to its browser tab.
   The server listens on the local PC only.

Run this command to add **RLOverlay** to the Windows Start menu.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-start-menu.ps1
```

The shortcut opens settings without a console window. The same logo appears in the taskbar for the
settings window and in the notification area while the overlay runs in the background. Run the script
again after moving the project or changing the logo. Use a standard PowerShell session with access
to your regular `%APPDATA%` so the shortcut appears in your Start menu.

## Settings

The window opens to **Accueil**, the dashboard. The remaining pages appear under **Réglages**.

| Page | What you can do |
|---|---|
| Accueil | See your live rank and MMR for the tracked playlist, rank icon, division, MMR needed for the next division and rank, match status, session wins, losses, MMR progress and streak, and recent matches. Quick actions hide the overlays, keep them visible, create a **Carte de session**, or start a **Nouvelle session** without saving settings. |
| Affichage | Pick one style for every overlay using thumbnails and a live preview. Each overlay has its own tab with visibility, a **3 × 3** screen-position grid with X/Y offsets, size and opacity sliders, **Valeurs par défaut** to reset, and **Aperçu** to preview. |
| Raccourcis | Assign a keyboard key, controller button, or both to each action. The touchpad works as a controller button. Use **Maintenir** to hold or **Appuyer pour basculer** to toggle. |
| Rangs des joueurs | Enable the external MMR server, set its URL and API key, and select **Tester la connexion** to test it. |
| Avancé | Choose whether casual matches count toward the session. Set a session goal (wins or MMR gained, chime, and volume), break reminders (consecutive losses or session MMR loss), automatic startup with Rocket League, foreground-only visibility, monitor, overall size, `Launch.log` path, Stats API port, and Luma lighting when your team scores. This page also provides data export and lag reports. |

**Luma lighting.** For every goal, RLOverlay sends Luma (Bismuth) the scoring team and its color when
available. It uses the local API at `127.0.0.1:43129` with the `game_event` action. Luma chooses the
effect. When your team scores, the fans and GPU display its color for two seconds before the scene
resumes. The request runs in the background. The overlay still works when Luma is closed or has no
active scene. The request goes only to Luma.

**Export data for AI analysis.** **Avancé → Exporter toutes les données…** writes a single JSON file.
It contains a playlist summary, each match's score, duration, MMR before and after the match, rank, your stats,
other players' display names and stats, goals and their speed, MMR history, pings, and notes explaining
each field. The export excludes settings, API keys, and other players' platform IDs.

**Match stats.** The post-match screen shows your goals, assists, saves, shots, demolitions, score, and
fastest goal. The compact banner summarizes goals and assists as G/A and shows saves. The statistics
panel calculates per-match averages in wins and losses, shot conversion, and your fastest goal.
Each match also stores every player's **ball touches**, **demolitions taken**, and **hardest hit**
(the ball speed immediately after a `BallHit` event, excluding 50/50s and replays). The panel shows
your averages, your share of team touches, and your hardest hit. Match sheets show those metrics for
all players. The Psyonix API only exposes boost and car speed in spectator mode, so these metrics
are unavailable here.

**Launch with Rocket League.** Enable **Avancé → Démarrage → Ouvrir RLOverlay quand Rocket League
démarre** to start a small watcher at Windows login (value `RLOverlay` in the current user's `Run`
registry key, running `scripts\watch-game.pyw`). It checks the process list every five seconds,
like Task Manager, without opening processes. If Rocket League starts and RLOverlay is closed, it opens
the overlay. The watcher leaves RLOverlay running when the game closes. If you quit the overlay during
a match, the watcher opens it on the next launch of the game. Clearing the checkbox removes the registry
value and stops the watcher. Enable this from the app launched with `run.bat` to use your regular Windows
profile. The watcher can also run `lms unload --all` when the game starts and LM Studio is running,
freeing up to 10 GB of video memory while leaving LM Studio open.

**Game mode.** The watcher can coordinate other apps while the game is running (`rloverlay/gamemode.py`).
Enable it under **Avancé → Démarrage**. Yoru pauses its manga upscaling and frees video memory
(`POST 127.0.0.1:8766/v1/gaming`), and Luma switches to the selected profile
(`POST 127.0.0.1:43129/v1/actions`). When you close the game, Yoru resumes and Luma restores its
previous profile unless you changed it in the meantime. RLOverlay records the previous profile in
`%APPDATA%\RLOverlay\with_game_state.json`. The watcher works even if Yoru or Luma is closed.
If Yoru stays paused, the pause times out after six hours. Hafnium shows **Mode jeu** on its home page.

**Session card.** Select **Accueil → Carte de session** or right-click the tray icon and select
**Carte de session (image)**. RLOverlay creates a 1200 × 630 image with your record, MMR and rank,
MMR chart, goals, assists, saves, shots, fastest goal, and hardest hit. It copies the image to the
clipboard for sharing and saves it in Downloads. The card shows only your own display name.

**Goal speed.** When a goal is scored, the in-game overlay shows its speed for six seconds. It uses gold
when you beat your record across recorded online matches in any playlist. The Psyonix docs describe
`GoalSpeed` in Unreal units per second, but the examples look like km/h. The app treats values over
250 as Unreal units per second and converts them using 1 uu = 1 cm.

**Break reminder.** After three losses in a row or a loss of 40 MMR in the session, a subtle reminder
appears on the post-match screen after a loss and on the session overlay. Both thresholds are configurable
and zero disables the corresponding threshold. The reminder clears when your results recover.

**Session goal.** Set a target for wins or MMR gained in **Avancé**. It is off by default. A progress bar
appears on the session overlay and post-match screen. When you reach the goal, the app generates a short
chime with its own volume control (25% by default) and an **Écouter** preview button. It sounds once
and skips startup and changes to goals you've already reached. **Nouvelle session** resets progress.

**Lag report.** During each match, the app records potential causes of lag in the background.

- *Game freezes* are gaps of more than 0.15 seconds in the stats stream. The game loop sends
  `PacketSendRate` messages per second. RLOverlay excludes messages arriving late in a batch as well as
  goals, replays, and pauses.
- *PC load* is sampled once a second and covers CPU, Rocket League's CPU share, GPU, RAM, and the most active
  processes. CPU times come from a Windows system snapshot taken without opening any process.
- *Network measurements* include adapter throughput and errors, Wi-Fi signal, one ping per second to
  your router and `1.1.1.1` (for loss and jitter), matchmaking ping from `Launch.log`, and match-server disconnects.

`history.db` stores the match summary (`match_health`), per-second samples and each freeze
(`match_samples`, about 10 KB of compressed JSON per match), and PC and game configuration changes
(`machine_snapshots`). The app checks Windows, driver, power plan, graphics settings, and other configuration
on startup and every 15 minutes. These records have no expiration date.

**Avancé → Rapport de lag…** writes a Markdown file for AI analysis. It includes a prompt asking for a
diagnosis, fixes, and blind spots. The report lists your PC and game configuration (Windows, CPU, GPU and
driver, power plan, Game Mode, Game Bar, network adapter, and graphics settings), a **full-history
summary**, **week-by-week trends** (freezes, CPU, ping and loss, disconnects, and losses), dated
**configuration changes**, and details of the last 50 matches and the longest freezes with PC load
at the time. **Avancé → Mesures brutes du lag…** exports the raw per-second measurements as JSON.
Both exports omit display names, identifiers, and addresses. To run either export without opening
the app, use `.venv\Scripts\python -m rloverlay --report [path]` or pass `--lag-data [path]` instead.
These commands open the database read-only and default to Downloads. For in-match frame rate and ping,
use Rocket League's performance graphs under **Settings → Interface**.

**Rank and division changes.** At the end of a match, promotions and demotions animate once. A promotion
uses a flash in the new rank color and a spinning rank icon. Demotions use a subtler effect. RLOverlay
skips these animations when Windows requests reduced motion.

**Nouvelle session** immediately resets session wins, losses, streak, recent matches, and the session
chart. Recorded matches, player encounters, and ranks stay in your history. A match already in progress
continues and counts toward the new session. The tray menu offers the same action under
**Réinitialiser les stats de session**. Changes to settings are marked as unsaved until you select
**Enregistrer** (Ctrl+S). **Annuler les modifications** reloads your saved settings. The app prompts you
to save if you close the window with pending changes. Game connection status appears below the menu.

### Styles

Four **Studio** layouts are inspired by the [RL Overlay Studio previews](https://github.com/Lukiseven/-RL-Overlay-Studio-Best-MMR-WIN-LOSES-STREAK-Overlay-Rocket-League#02--streaming-overlays).
They include a four-counter banner, a two-column horizontal layout, a vertical stack of pills, and a tower
with a large rank icon and division progress ring. They also cover the players, post-match, and session
overlays. These layouts use Titane's data and have no global leaderboard.
To preview one without the game, try `?demo&icons&style=studio-tower`.

The chosen style applies to all overlays (`overlay_style` in the configuration). Configuration version 5
migrates older settings by selecting the style most often used across the individual overlays.

- **Compact** (default) puts everything on one line over a subtle background. In a match, it can look like this.
  `1 103 · Champion I · II | div +24 · Champ II +92 | 5V 3D 🔥3V +27`.
- **Minimal** shows the same information with no background and a drop shadow like an esports HUD.
- **Carte** is a detailed panel with an MMR chart, match list, and more.

Other single-line styles include the following.

- **Esport** uses a slanted broadcast banner with a rank-colored edge. It comes in several variants.
  - **Esport équipe** tints the banner blue or orange to match your team.
  - **Esport rang** fills the banner with your rank color and adds a white edge.
  - **Esport clair** uses a white banner and dark text.
  - **Esport duo** puts the main value (MMR, result, or player MMR) in a slanted colored block.
  - **Esport néon** uses a dark banner with glowing top and bottom lines and numbers in your rank color.
  - **Esport or** uses black and gold.
  - **Esport carbone** uses woven carbon fiber and a rank-colored edge.
  - **Esport vitesse** uses speed lines in your rank color and a glow at the end of the banner.
  - **Esport rétro** uses a synthwave sunset and a yellow edge.
  - **Esport contour** uses a nearly transparent slanted banner, white outline, and rank-colored bar.
- **Néon** uses a dark background with a glowing outline and numbers in your rank color.
- **Clair** uses white glass and dark text.
- **Contour** is nearly transparent with a simple white outline.
- **Arcade** uses a retro monospace font, pixel border, and scanlines.
- **Icône** shows only your rank icon and MMR, or the result and MMR change after a match.
- **Rang** fills the background with your current rank color.
- **Équipe** uses a blue or orange edge to match your team.
- **Stream** uses large numbers with black outlines and no background to stay readable on compressed video.
- **Ticker** uses a monospace trading ticker style with ▲ and ▼ for gains and losses.
- **Contraste élevé** uses black, white, yellow, and pink with larger text and symbols alongside the colors.
- **Pastilles** gives each piece of information its own pill.

The detailed panel also comes in **Carte néon**, **Carte claire**, and **Carte esport**.

An unrecognized style in a manually edited configuration falls back to Compact. To compare styles
without the game, open `overlay.html?demo&icons&scene=Galerie` and use the style selector in the demo toolbar.

The defaults use space left open by the Rocket League HUD. The in-game overlay is in the lower left,
the post-match banner sits below the scoreboard, the player list is on the right, and the session
summary is on the left.

By default, hold `Tab` **or the controller touchpad** to see the player list alongside the scoreboard.
`F8` hides all overlays. You can assign the touchpad to any action under **Raccourcis**.

## Other players' MMR

Fetching other players' MMR is optional. If you have access to a compatible server, enter its final
**HTTPS URL** and **API key** (`X-API-Key`) under **Rangs des joueurs** and select **Tester la connexion**.
You can also put these settings in `local.json` at the project root. Git ignores this file.

```json
{ "remote_mmr": { "enabled": true, "url": "https://mmr.example.org", "api_key": "your-api-key" } }
```

At startup, the app picks up these values if its configuration has no API key yet.

Response format verified on 2026-10-11. `GET /players?ids=epic:…,steam:…` returns
`data.players[] = {player: {platform, platformUserId}, ranks: [{playlistId, tier, division, mmr, played}]}`.
For other players, the app displays the server's rank and division. It treats `played: false`
(“Unranked, 100 MMR”) as missing MMR. The player list always shows **ranked 2v2** rank, division, and
MMR for everyone, including you, even in a different playlist or a private match. If ranked 2v2 data
is unavailable, these fields remain unknown. Your separate in-match MMR and post-match change still
use the playlist you're playing.

- The app identifies itself as `RLOverlay/<version>`. When the players in the match change, it sends
  one batch request at most every 15 seconds and caches results for 10 minutes per player. If one
  invalid player causes a batch request to fail (`502 UPSTREAM_ERROR`), the app falls back to
  `/player/{platform}/{id}` with up to two concurrent calls, prioritizing opponents. Each rank appears
  as soon as it arrives. A rejected key (401/403) or server rate limit (429) stops new requests.
- Identical pending requests are merged. During a match, the app retries missing profiles up to twice,
  30 seconds apart. It skips profiles already received and players who have left. A forced refresh
  of your own MMR skips the stale cached value.
- The app requests your own MMR again a few seconds after each match. Server values apply only to ranked
  playlists, leaving casual MMR to the game log. A post-match correction must match the outcome,
  differ by at most 40 MMR, and arrive within one minute and before the next match. Otherwise the
  estimate remains until the next matchmaking search.
- The first successful response is written to `%APPDATA%\RLOverlay\remote_sample.json`. If the format
  is unrecognized, the connection test flags it and the sample can help update the parser.
- If the server is unavailable or no key is configured, the overlay shows your history with those players instead.

### Fallback source: Tracker Network

If the main server is unavailable or does not recognize a player, RLOverlay queries the public
Tracker Network API (`https://public-api.tracker.gg`) with a `TRN-Api-Key` approved for Rocket League
by the service operator. Enter it under **Rangs des joueurs → Source de secours : Tracker Network**,
or in `local.json` under `tracker` (the previous name, `rlstats`, also works).

```json
{ "tracker": { "api_key": "…" } }
```

- Tracker looks up Epic, PlayStation, and Xbox players by **display name** and Steam players by SteamID64.
  A bare Epic ID returns 404. Display names come from the in-game Stats API. The app skips Switch players.
- The app makes one call per player, up to six per match. A rejected key or a rate limit (401/403/429)
  stops calls immediately.
- If the main server fails, RLOverlay uses Tracker alone for two minutes to avoid waiting for a timeout
  in every match. It then retries the main server automatically.
- The app only uses the public Tracker API. It never uses the site's internal `api.tracker.gg` API.

### Caching and rate limits

- Each retrieved MMR value is cached locally for six hours in `history.db`. If you meet a player again
  within that period, the app reuses the cached result.
- The app waits six hours before retrying Tracker for a player it could not find. It always gets your own
  MMR from other sources, such as the game log.
- The rolling hourly budget is 120 calls to the main server and 40 to Tracker. The app waits when the
  budget is exhausted.
- If a service rate-limits the app (429) or rejects a key (401/403), the app waits 30 minutes before trying it again.

## Official rank icons

Psyonix's images are kept out of the repository. The app looks for files named by tier number in
`%APPDATA%\RLOverlay\ranks\`, then in `ranks\` at the project root.

`0` Unranked · `1-3` Bronze I–III · `4-6` Silver · `7-9` Gold · `10-12` Platinum · `13-15` Diamond ·
`16-18` Champion · `19-21` Grand Champion · `22` Supersonic Legend.
Supported formats are `.png`, `.webp`, `.svg`, and `.jpg`.

The app draws a fallback badge whenever a rank icon is missing.

## Configuration

The settings window writes `%APPDATA%\RLOverlay\config.json`. RLOverlay migrates configurations from
previous versions automatically and preserves your choices.

**Backups.** For each day the app runs, it copies `history.db` to
`%APPDATA%\RLOverlay\backups\history-YYYY-MM-DD.db`. It keeps the seven most recent backups on the PC.
Each copy is verified before it is kept. A failed copy leaves earlier backups intact and shows an error
in the tray tooltip and menu without a notification. To restore a backup, select
**Avancé → Restaurer une sauvegarde…**, then quit and reopen RLOverlay. The replaced history stays
in `backups\history-avant-restauration-….db` until you remove it yourself.

**Logs.** `%APPDATA%\RLOverlay\logs\rloverlay.log` and the automatic launch watcher's `veilleur.log`
record startup, backups, migrations, and errors. The logs keep up to four files of 1 MB each. Repeated
errors are recorded once. Right-click the tray icon and select **Ouvrir le journal** to open the log.

**Rank thresholds.** The default 2v2 thresholds are from 2026 community estimates. You can adjust them
in `%APPDATA%\RLOverlay\ranks.json` using the format `{"2v2": [min Bronze I, …, min SSL]}`.

## Good to know

- The log records exact MMR **at the next matchmaking search**. Without an MMR server, the post-match
  screen displays an estimate and corrects it automatically once the log updates.
- When you are in a party, the app ignores the reported log MMR because it belongs to the party leader.
- A disconnect alone does not count as a forfeit. The app looks for the winner in game updates and on
  the podium, then waits two seconds for late events when you leave. Matches with an unconfirmed outcome
  receive no loss or MMR change.
- Launch RLOverlay directly with `run.bat` so it uses your regular Windows profile.

## Development

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .   # Full suite, about 20 seconds
.venv\Scripts\python -m pip install -r requirements-dev.txt   # Install Ruff once
.venv\Scripts\ruff check
.venv\Scripts\python -m http.server 8790 --bind 127.0.0.1   # Then open http://localhost:8790/web/overlay.html?demo&icons
```

The statistics panel has a demo too at `http://localhost:8790/web/stats.html?demo&icons`. Its calculations
live in `web/statscore.js`, separate from rendering. Node.js runs `tests/statscore.test.js`. The Python
suite runs that test if `node` is installed and skips it otherwise.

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

## License

RLOverlay is licensed under the [GNU General Public License, version 3](LICENSE) (GPL-3.0-only).
