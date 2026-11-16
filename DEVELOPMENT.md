# Development notes

See [AGENTS.md](AGENTS.md) for the repository instructions.

## Commandes complémentaires

- Un seul test : `.venv\Scripts\python -m unittest tests.test_core.TestEngine.test_full_match_flow`
- Hors Windows / sans `.venv` (session cloud) : `python3 -m unittest tests.test_core` passe sans
  dépendance. `tests.test_settings` aussi, sauf `TestSettingsWindow` qui exige PySide6 (le test force
  `QT_QPA_PLATFORM=offscreen`).
- Contrôle : `.venv\Scripts\ruff check` (`ruff.toml` : erreurs probables et lignes ≤ 120 colonnes ; installer
  avec `pip install -r requirements-dev.txt`). Pas de formateur : suivre le style existant (commentaires,
  docstrings, textes d'interface et messages de commit en français).
- `RLOVERLAY_HOME=<dossier>` remplace `%APPDATA%\RLOverlay` (copie isolée pour tester sans toucher aux
  vraies données).

## Architecture

Flux de données : trois threads producteurs → `Engine` → boucle Qt → page web.

- `statsapi.StatsApiClient` (TCP, JSON concaténés, reconnexion auto) → `Engine.on_stats_event` / `on_stats_status`.
- `launchlog.LogTailer` (suit `Launch.log`, rejoue l'existant avec `replay=True`, détecte un nouveau
  fichier) → `LogParser` → `Engine.on_log_event`. Le parseur est sans état global, testable ligne par ligne.
- `remote_mmr.RemoteMmr` (file de requêtes, cache, intervalle minimum) → `Engine.on_remote_result`.

`engine.Engine` est le seul endroit qui combine les sources. Ses points d'entrée prennent `self.lock`
(appelés depuis les threads) et marquent `dirty` ; il ne touche jamais à Qt. Machine d'état `phase` :
`idle | match | postgame | freeplay`. `view()` produit le dict complet affiché.

`app.App` : un `QTimer` à 80 ms (`_fast_tick`) lit manettes et touches (`BindingTracker`), recalcule
`engine.view()` seulement si `dirty`, applique masquage / premier plan / aperçu, puis pousse le JSON via
`runJavaScript("window.rlUpdate(...)")` uniquement s'il a changé. Un second timer à 1 s appelle
`engine.tick()` (fin du postgame, relance différée du MMR distant).

`web/overlay.html` (+ `overlay.css`, `overlay.js`, `overlay-demo.js`, sans build) : `rlUpdate(state)` place
chaque overlay (`applyLayout`), puis appelle `renderX` (style Carte), qui délègue à `renderXCompact` pour
Compact et Minimal (Minimal ne diffère qu'en CSS, classe `st-minimal`). **Le dict de `Engine.view()` est le
contrat Python ↔ JS** : en changer la forme impose de mettre à jour les fonctions de rendu *et* les données
factices `DEMO` de `overlay-demo.js` (utilisées par `?demo` et par le bouton « Aperçu » des paramètres, qui
envoie `{"demo": <nom>, "layout": …}`). `tests/test_view_contract.py` compare les clés des deux côtés ; une
clé envoyée mais pas affichée va dans sa liste `PY_ONLY_OK`, avec la raison.
Le panneau de stats : `web/stats.html` + `stats.css`, `stats.js`, `stats-sheets.js` (fiches), `stats-demo.js`
(démo et démarrage), `statscore.js` (calculs testés par Node) et `extras/` (une carte par fichier).

### Points non évidents

- **Mode de jeu d'une partie** : l'API de stats ne le donne pas. Il vient de la dernière recherche lue
  dans le log (`Engine.queued`, valable `QUEUE_WINDOW_SEC`) et est consommé au début du match.
- **MMR exact différé** : le log n'écrit le MMR qu'à la recherche suivante. À la fin d'un match, l'écran
  affiche une estimation (`Store.typical_delta`), la partie va dans `_pending_exact`, puis
  `_resolve_exact` (log) ou `_apply_remote_self` (serveur, redemandé `REMOTE_SELF_DELAY_SEC` après) corrige
  la valeur en base et à l'écran.
- En groupe (`party_size > 1`), le MMR du log est celui du chef : ignoré. `mu_to_mmr` : `mu × 20 + 100`.
- **Identifiants joueurs** normalisés en `plateforme:id` (Epic en minuscules, `ps4/ps5 → psn`,
  `xboxone → xbox`) par `launchlog.normalize_id` / `normalize_primary_id` et `remote_mmr._norm_id` ;
  ils doivent rester identiques partout (historique, cache distant, comparaison avec le compte). Bots : `None`.
- **Serveur MMR distant** : analyse volontairement tolérante (`parse_players_response` parcourt la
  réponse). Format réel figé dans `tests/fixtures/rls_players_response.json` ; `skill` du bloc
  `leaderboard` est un ID de mode, pas un MMR ; `played: false` = pas de MMR ; 502 groupé → repli joueur
  par joueur ; 401/403 → arrêt.
- **Config** : `config.DEFAULTS` fusionné en profondeur avec le fichier utilisateur, puis réécrit au
  chargement. Changer la *structure* d'une clé existante → incrémenter `CONFIG_VERSION`, ajouter l'étape
  dans `migrate()` et un test dans `tests/test_settings.py` (les choix de l'utilisateur doivent survivre).
  La fenêtre de paramètres renvoie un dict complet à `App.apply_config`, qui modifie `cfg` **sur place**
  (le moteur partage la même référence).
- **Historique SQLite** (`history.db`, WAL, une connexion partagée entre threads sous `Store.lock`) :
  `SCHEMA` crée la dernière forme des tables, `MIGRATIONS` (numérotées par `PRAGMA user_version`) met à jour
  une base existante. Changer le schéma → modifier `SCHEMA`, ajouter une étape et un test dans
  `tests/test_schema.py`. Une base plus récente que l'app n'est pas touchée.
- **Erreurs avalées** (`except Exception` volontaires) : appeler `applog.swallowed("<endroit>")`, qui note la
  première de chaque type dans `logs\rloverlay.log`. L'app tourne sous `pythonw` : `print` n'arrive nulle part.
- **Spécifique Windows** : `winutil` (touches, fenêtre au premier plan) et `gamepad` (winmm, lecture
  seule, ne jamais envoyer de rapport à la manette) sont protégés par `IS_WINDOWS` et renvoient des
  valeurs neutres ailleurs ; c'est ce qui permet de tester le moteur sous Linux.
