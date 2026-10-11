# RLOverlay

Overlay perso pour Rocket League : MMR, rang, victoires/défaites, série, MMR avant le prochain rang,
écran de fin de partie, récap de session en freeplay, joueurs de la partie (avec leur MMR) sur une
touche ou un bouton de manette, historique.

## Sans risque pour l'anticheat

- Données live : **API de stats officielle de Psyonix** (`127.0.0.1:49123`), activée dans
  `Documents\My Games\Rocket League\TAGame\Config\TAStatsAPI.ini` (`PacketSendRate=30`, `Port=49123`).
- MMR et compte : lecture seule de `Launch.log`. Les jetons de connexion du log ne sont jamais lus ni stockés.
- Manette : lecture passive via winmm (la couche DirectInput qu'utilise aussi le jeu). Rien n'est envoyé à
  la manette : basculer une DualSense en mode étendu casserait sa lecture par Rocket League.
- L'overlay est une fenêtre Windows transparente posée au-dessus du jeu, sans aucune injection.

## Lancer

1. Rocket League en **Fenêtré sans bordure** (le plein écran exclusif cache les overlays).
2. Double-clic sur `run.bat`. Une icône « RL » apparaît dans la barre des tâches.
3. **Double-clic sur l'icône** (ou clic droit → Paramètres…) pour ouvrir les paramètres.
   `run.bat --settings` les ouvre directement.

## Paramètres

| Page | Contenu |
|---|---|
| Overlays | activer / désactiver chaque overlay, position (9 ancres + décalage X/Y), taille, bouton « Aperçu » qui l'affiche quelques secondes avec de fausses données et suit les réglages en direct |
| Touches & manette | pour « Afficher les joueurs », « Afficher la session » et « Masquer / afficher tout » : une touche clavier et / ou un bouton de manette (DualSense : Croix, Rond, pavé tactile, croix directionnelle…), mode « Maintenir » ou « Appuyer pour basculer » |
| MMR des joueurs | serveur MMR externe : activation, adresse, clé API, bouton « Tester la connexion » |
| Général | casual comptées ou non, affichage seulement quand le jeu est au premier plan, écran, taille générale, chemin de Launch.log, port de l'API |

Par défaut : `Tab` **ou le pavé tactile** (maintenus) montrent les joueurs, comme le tableau des scores du
jeu ; `F8` masque tout.

## MMR des autres joueurs

Il vient du serveur d'un ami (celui qu'utilise RL Overlay Studio), avec son accord. Le serveur exige une
**clé API personnelle** (`X-API-Key`) : demande la tienne au propriétaire, colle-la dans
Paramètres → MMR des joueurs, coche « Récupérer le MMR des autres joueurs » et clique sur « Tester ».

- L'app s'identifie comme `RLOverlay/<version>` et n'envoie **qu'une requête groupée** quand les joueurs
  de la partie changent (au plus une toutes les 15 s, cache de 10 min par joueur).
- Ton propre MMR est redemandé quelques secondes après chaque match : l'écran de fin passe d'une
  estimation (`≈ +9`) au chiffre exact sans attendre la recherche suivante.
- La première réponse réussie est enregistrée dans `%APPDATA%\RLOverlay\remote_sample.json`. Si le format
  n'est pas reconnu, le test le signale et ce fichier sert à adapter l'analyse.
- Serveur indisponible ou clé absente : l'overlay affiche ton historique avec ces joueurs à la place.

## Logos de rang officiels

Ils ne sont pas versionnés (images de Psyonix). L'app les cherche dans `%APPDATA%\RLOverlay\ranks\` puis
dans `ranks\` à la racine du projet, nommés par numéro de tier :

`0` Non classé · `1-3` Bronze I-III · `4-6` Argent · `7-9` Or · `10-12` Platine · `13-15` Diamant ·
`16-18` Champion · `19-21` Grand Champion · `22` Supersonic Legend (formats `.png`, `.webp`, `.svg`, `.jpg`).

Un logo manquant est remplacé par le badge dessiné.

## Configuration

`%APPDATA%\RLOverlay\config.json`, modifiée par la fenêtre de paramètres. Une config d'une version
précédente est migrée automatiquement (choix conservés).

- **Seuils de rangs** : estimations communautaires 2026 pour le 2v2, ajustables dans
  `%APPDATA%\RLOverlay\ranks.json` : `{"2v2": [min Bronze I, …, min SSL]}`.

## Bon à savoir

- Le MMR exact n'est écrit dans le log **qu'à la recherche suivante** : sans serveur MMR, l'écran de fin
  affiche une estimation, corrigée automatiquement ensuite.
- En groupe, le log donne le MMR du chef de groupe : il est ignoré dans ce cas.
- L'app Claude Desktop est un paquet Windows : ce qu'elle lance écrit dans un `AppData` virtualisé. Lance
  donc l'app toi-même (`run.bat`), pas depuis Claude.

## Développement

```
.venv\Scripts\python -m unittest tests.test_core tests.test_settings
.venv\Scripts\python -m http.server 8790 --bind 127.0.0.1   # puis http://localhost:8790/web/overlay.html?demo&icons
```
