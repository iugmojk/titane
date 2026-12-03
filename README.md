# RLOverlay

Overlay perso pour Rocket League : MMR, rang, victoires/défaites, série, MMR avant le prochain rang,
écran de fin de partie, récap de session en freeplay, joueurs de la partie (avec leur MMR) sur une
touche ou un bouton de manette, historique.

Projet indépendant de Psyonix et d’Epic Games.

## Sans risque pour l'anticheat

- Données live : **API de stats officielle de Psyonix** (`127.0.0.1:49123`), activée dans
  `Documents\My Games\Rocket League\TAGame\Config\TAStatsAPI.ini` (`PacketSendRate=30`, `Port=49123`).
- MMR et compte : lecture seule de `Launch.log`. Les jetons de connexion du log ne sont jamais lus ni stockés.
- Manette : lecture passive via winmm (la couche DirectInput qu'utilise aussi le jeu). Rien n'est envoyé à
  la manette : basculer une DualSense en mode étendu casserait sa lecture par Rocket League.
- L'overlay est une fenêtre Windows transparente posée au-dessus du jeu, sans aucune injection.

## Installation

Il te faut **Windows**, **Rocket League** et **Python 3.13** avec le lanceur Windows `py`
(vérifie avec `py -3.13 --version`). Active l’API de stats du jeu comme indiqué ci-dessus.
Clone le dépôt avec Git ou télécharge le ZIP de la branche `main`.

```powershell
git clone https://github.com/iugmojk/titane.git
cd titane
```

Au premier lancement, `run.bat` crée l’environnement Python local et installe les dépendances.

## Lancer

1. Rocket League en **Fenêtré sans bordure** (le plein écran exclusif cache les overlays).
2. Double-clic sur `run.bat`. Le logo apparaît dans la zone de notification Windows.
3. **Double-clic sur l'icône** (ou clic droit → Dashboard) pour ouvrir le dashboard.
   `run.bat --settings` les ouvre directement.
4. Clic droit sur l'icône → **Statistiques…** : tout l'historique local, par mode et par période
   (courbe de MMR avec les seuils de rang, peak, jours joués façon GitHub, séries, habitudes,
   joueurs les plus croisés, détail d'une journée). Le peak ne compte que les MMR réels ou saisis à
   la main (marqués ≈), jamais une estimation de l'overlay. Le panneau croise aussi l'historique :
   - **Face à tes adversaires** : écart entre le MMR moyen des adversaires et celui de ton équipe (toi
     compris), puis ton taux de victoires et ta variation de MMR par tranche (±15, ±50). Parties classées dont
     tous les coéquipiers et au moins un adversaire ont un MMR connu (serveur MMR ou Tracker). Rien dans l'overlay.
   - **Au fil de la session** : taux de victoires selon le rang de la partie dans la session (parties espacées
     de moins de 45 min), et la partie à partir de laquelle tes résultats baissent nettement, s'il y en a une.
   - **Lag et résultats** : parties propres face aux parties perturbées (au moins 3 figeages ou un figeage
     d'une demi-seconde, coupure, plus de 5 % de pings perdus ou 15 ms de gigue vers internet, ping de
     matchmaking 30 ms au-dessus de l'habituel). Le filtre **Sans lag**, en haut, retire les parties perturbées
     de toutes les stats ; elles sont marquées « LAG » dans les listes.
   - **Tes coéquipiers** : bilan avec chaque coéquipier d'au moins 3 parties, écart avec ton taux habituel et
     MMR gagné ou perdu ensemble.
   - **Scénario des parties** : remontées et avances perdues, taux de victoires quand tu marques ou encaisses
     le premier, quand tu es mené ou devant d'un ou deux buts. Seules comptent les parties dont tous les buts
     sont connus (pas une partie rejointe en cours).
   - **Seul ou en groupe** : bilan et MMR seul ou en groupe (lu dans `Launch.log` à chaque recherche, mesuré
     depuis cette version), puis avec chaque partenaire de groupe quand le groupe forme toute ton équipe.
   - **Quand tu joues le mieux** : taux de victoires par tranche horaire et par jour (après minuit, la soirée
     compte pour la veille).
   - **Par arène** : taux de victoires par arène, variantes (nuit, orage…) regroupées.
   - **Musique** : avec ou sans musique, par artiste le plus écouté de la partie, par morceau. La musique est
     relevée toutes les 5 s en partie : demandée à Luma (`GET /v1/now_playing`, qui lit les sessions média de
     Windows, Spotify d'abord), ou, si Luma est fermé ou d'une version sans cette adresse, lue dans le titre de
     la fenêtre Spotify (« Artiste - Titre »). Rien ne met en pause ni ne change de morceau. L'historique
     d'écoute reste dans `history.db` (`match_music`) et n'entre pas dans l'export. Option : Avancé → Musique.
   **Statistiques dans le navigateur** ouvre le même panneau sur `http://127.0.0.1:8791/`
   (port réglable : `stats_port` dans la configuration), relu à chaque retour sur l'onglet.
   Il n'écoute que ce PC : aucun autre appareil ni site ne peut le lire.

Pour ajouter **RLOverlay** au menu Démarrer :
`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-start-menu.ps1`.
Le raccourci ouvre les paramètres sans console. Le même logo est utilisé dans la
barre des tâches pour la fenêtre des paramètres et dans la zone de notification
quand l'overlay tourne en arrière-plan. Relancer le script après un déplacement du projet
ou un changement de logo, depuis un PowerShell ordinaire qui accède à ton `%APPDATA%` habituel
pour que le raccourci apparaisse dans ton menu Démarrer.

## Paramètres

La fenêtre s'ouvre sur l'**Accueil**, le tableau de bord de l'app ; les autres pages sont rangées sous
« Réglages ».

| Page | Contenu |
|---|---|
| Accueil | en direct : rang et MMR du mode suivi (logo, division, MMR avant la division et le rang suivants), état de la partie, victoires, défaites, progression MMR et série de la session, dernières parties ; **actions rapides** sans enregistrement : masquer les overlays, toujours afficher, **Carte de session**, **Nouvelle session** |
| Affichage | un **style unique** pour tous les overlays, choisi sur des tuiles avec miniature (l'aperçu s'affiche à chaque choix) ; puis un onglet par overlay : affiché ou non, position sur une **grille 3 × 3** qui figure l'écran + décalage X/Y, taille et **opacité** au curseur, « Valeurs par défaut », bouton « Aperçu » qui suit les réglages en direct |
| Raccourcis | pour chaque action : une touche clavier et / ou un bouton de manette (pavé tactile compris), mode « Maintenir » ou « Appuyer pour basculer » |
| Rangs des joueurs | serveur MMR externe : activation, adresse, clé API, bouton « Tester la connexion » |
| Avancé | parties casual comptées ou non dans la session, **objectif de session** (victoires ou MMR, carillon et son volume), **pause conseillée** (défaites d'affilée, MMR perdu sur la session), **ouverture avec Rocket League**, affichage seulement quand le jeu est au premier plan, écran, taille générale, chemin de Launch.log, port de l'API, flash de l'éclairage du PC quand ton équipe marque (Luma), **export de toutes les données**, **rapport de lag** |

**Flash Luma.** À chaque but, RLOverlay signale à Luma (Bismuth, API locale `127.0.0.1:43129`,
action `game_event`) l'équipe qui marque et sa couleur si le jeu la donne. Luma choisit l'effet :
quand c'est ton équipe, ventilateurs et GPU prennent sa couleur 2 secondes, puis la scène reprend.
L'envoi part en arrière-plan ; Luma fermé ou sans scène ne gêne rien. Rien n'est envoyé au jeu.

**Export pour une IA.** Avancé → « Exporter toutes les données… » écrit un seul fichier JSON : résumé par mode,
chaque partie (score, durée, MMR avant / après, rang, tes stats, pseudos et stats des autres joueurs, buts avec leur
vitesse), l'historique du MMR et les pings, avec des notes qui expliquent chaque champ. Ni réglages, ni clés API,
ni identifiants de plateforme des autres joueurs.

**Tes stats de match.** L'écran de fin affiche tes buts, passes, arrêts, tirs, démolitions et ton score, plus
ton but le plus rapide (le bandeau compact résume en G/A, buts + passes, et arrêts). Le panneau de statistiques en tire des moyennes par partie (en victoire et en défaite),
le taux de tirs transformés et ton record de vitesse.
Chaque partie garde aussi, pour chaque joueur, ses **touches de balle**, ses **démolitions subies** et sa **frappe
la plus forte** (vitesse de la balle juste après sa touche, `BallHit` ; un 50/50 et les ralentis ne comptent pas).
Le panneau en tire tes moyennes, ta part des touches de ton équipe et ton record de frappe ; les feuilles de match
les montrent pour tous. Le boost et la vitesse des voitures ne sont pas mesurés : l'API de Psyonix ne les envoie
qu'en mode spectateur.

**Ouverture avec Rocket League.** Avancé → « Ouvrir RLOverlay quand Rocket League démarre » inscrit un petit
veilleur au démarrage de Windows (clé `Run` de l'utilisateur, valeur `RLOverlay`, `scripts\watch-game.pyw`).
Il lit la liste des processus toutes les 5 secondes, comme le Gestionnaire des tâches, sans ouvrir aucun
processus, et lance l'app quand le jeu démarre si elle ne tourne pas déjà. Il ne la ferme jamais ; si tu la
quittes pendant une partie, elle revient au prochain lancement du jeu. Décocher retire la clé et arrête le
veilleur. Comme pour le menu Démarrer, active-le depuis l'app lancée par `run.bat`.
À chaque lancement du jeu, il peut aussi décharger les modèles de LM Studio (`lms unload --all`, seulement si
LM Studio tourne ; l'appli reste ouverte), qui sinon gardent jusqu'à 10 Go de mémoire vidéo pendant les parties.

**Mode jeu.** Le veilleur pilote aussi les autres projets le temps d'une partie (`rloverlay/gamemode.py`), si
c'est coché dans Paramètres → Démarrage : l'upscale manga de Yoru se met en pause et rend la mémoire vidéo
(`POST 127.0.0.1:8766/v1/gaming`), et Luma passe sur le profil choisi (`POST 127.0.0.1:43129/v1/actions`).
À la fermeture du jeu, Yoru reprend et Luma revient au profil d'avant, sauf si tu en as changé entre-temps
(profil d'avant noté dans `%APPDATA%\RLOverlay\with_game_state.json`). Yoru ou Luma fermés ne gênent rien ;
une pause de Yoru oubliée expire seule au bout de 6 h. Hafnium affiche « Mode jeu » sur son accueil.

**Carte de session.** Accueil → « Carte de session », ou clic droit sur l'icône → « Carte de session (image) » :
une image 1200 × 630 de la session (bilan, MMR et rang, courbe, buts, passes, arrêts, tirs, but le plus rapide,
frappe la plus forte), copiée dans le presse-papiers pour la coller dans Discord et enregistrée dans
Téléchargements. Seul ton pseudo y figure.

**Vitesse du but.** À chaque but, sa vitesse s'affiche 6 secondes dans l'overlay en partie, en or quand tu bats
ton record (parties en ligne enregistrées, tous modes). La doc Psyonix annonce `GoalSpeed` en unités Unreal/s,
ses exemples ressemblent à des km/h : une valeur au-delà de 250 est convertie (1 uu = 1 cm).

**Pause conseillée.** Après 3 défaites d'affilée, ou 40 MMR perdus sur la session (réglables, 0 = ignoré),
un message discret apparaît sur l'écran de fin (après une défaite) et sur l'overlay de session. Il s'efface
dès que la session repart.

**Objectif de session.** Un nombre de victoires ou de MMR à gagner dans la session (Avancé, coupé par défaut).
Une jauge le suit sur l'overlay de session et l'écran de fin ; quand il est atteint, l'app joue un petit carillon
qu'elle produit elle-même (aucun son de Windows), avec son propre volume (25 % par défaut, bouton « Écouter »).
Il ne sonne qu'une fois : ni au démarrage, ni quand tu changes l'objectif alors qu'il est déjà dépassé.
« Nouvelle session » le remet à zéro.

**Rapport de lag.** Pendant chaque partie, l'app mesure ce qui peut faire laguer, sans rien afficher :
- *figeages du jeu* : l'API de stats se tait plus de 0,15 s alors qu'elle envoie `PacketSendRate` messages par
  seconde depuis la boucle du jeu (les messages arrivés groupés, donc en retard côté app, les buts, ralentis et
  pauses ne comptent pas) ;
- *charge du PC*, une fois par seconde : CPU, part de Rocket League, GPU, RAM, processus les plus actifs. Les
  temps CPU viennent de l'instantané système de Windows : aucun processus n'est ouvert, le jeu non plus ;
- *réseau* : débit et erreurs de la carte, signal Wi-Fi, un ping par seconde vers ta box et vers `1.1.1.1`
  (pertes, gigue), le ping que le jeu écrit dans `Launch.log` avant chaque recherche, et les coupures avec le
  serveur de partie.

**Tout est gardé, sans limite de durée** dans `history.db` : le bilan de chaque partie (`match_health`), les
mesures brutes de chaque seconde et chaque figeage (`match_samples`, JSON compressé, une dizaine de Ko par
partie), et la config du PC et du jeu à chaque changement (`machine_snapshots`, relevée au lancement de l'app
puis toutes les 15 minutes : pilote, Windows, plan d'alimentation, réglages graphiques…). Rien n'est effacé.

Avancé → « Rapport de lag… » écrit un fichier Markdown à donner à une IA : une consigne qui lui demande
diagnostic, corrections et angles morts, la config du PC et du jeu (Windows, CPU, GPU et pilote, plan
d'alimentation, mode Jeu, Game Bar, carte réseau, réglages graphiques), le bilan de **tout l'historique**,
son **évolution semaine par semaine** (figeages, CPU, ping et pertes, coupures, défaites), les **changements de
configuration** datés, puis le détail des 50 dernières parties et les figeages les plus longs avec la charge du
PC à ce moment. Avancé → « Mesures brutes du lag… » exporte en JSON tout ce qui a été mesuré, seconde par
seconde, pour un diagnostic plus poussé. Ni pseudo, ni identifiant, ni adresse. Sans ouvrir l'app (base lue en
lecture seule, dans Téléchargements par défaut) : `.venv\Scripts\python -m rloverlay --report [chemin]` ou
`--lag-data [chemin]`.
Le jeu n'expose ni ses images par seconde ni son ping en partie : pour ceux-là, Paramètres du jeu → Interface
→ graphiques de performance.

**Promotion.** Un changement de rang ou de division en fin de partie est animé une fois : éclat à la couleur
du nouveau rang et logo qui arrive en tournant (plus sobre pour une rétrogradation). Les animations sont
coupées si Windows demande de réduire les animations.

**Nouvelle session** agit immédiatement et repart à 0 victoire / 0 défaite, sans effacer les parties
enregistrées, les joueurs croisés ni tes rangs. La série, les dernières parties et la courbe de session
repartent aussi de zéro. Une partie en cours continue normalement et son résultat compte dans la
nouvelle session. La même action est accessible par clic droit sur l'icône de l'app
(« Réinitialiser les stats de session »). Les changements de réglages sont signalés comme non enregistrés et s'appliquent avec « Enregistrer » (Ctrl+S) ;
« Annuler les modifications » revient aux réglages enregistrés. Fermer la fenêtre avec des changements en
attente propose de les enregistrer. L'état de la connexion au jeu s'affiche sous le menu.

### Styles

Quatre présentations **Studio**, inspirées des [aperçus de RL Overlay Studio](https://github.com/Lukiseven/-RL-Overlay-Studio-Best-MMR-WIN-LOSES-STREAK-Overlay-Rocket-League#02--streaming-overlays),
sont disponibles : **bandeau** à quatre compteurs, **horizontal** sur deux colonnes,
**vertical** en capsules empilées et **tour** avec grand logo de rang et anneau de progression
dans la division. Elles habillent aussi les joueurs, la fin de partie et le récap de session.
Ces présentations utilisent les données de Titane ; elles n'ajoutent pas de classement mondial.
L'aperçu sans jeu accepte par exemple `?demo&icons&style=studio-tower`.

Le style s'applique à tous les overlays à la fois (`overlay_style` dans la config ; depuis la config v5,
qui reprend le style le plus utilisé des anciens réglages par overlay).

- **Compact** (par défaut) : une ligne, fond discret. Exemple en partie : `1 103 · Champion I · II | div +24 · Champ II +92 | 5V 3D 🔥3V +27`.
- **Minimal** : même contenu, sans fond, texte avec ombre portée (façon HUD esport).
- **Carte** : panneau détaillé (courbe de MMR, liste des parties, etc.).

Habillages du même contenu sur une ligne :

- **Esport** : bandeau incliné façon broadcast, liseré à la couleur du rang. Variantes :
  - **Esport équipe** : bandeau teinté de la couleur de ton camp (bleu ou orange).
  - **Esport rang** : bandeau plein à la couleur de ton rang, liseré blanc.
  - **Esport clair** : bandeau blanc, texte sombre.
  - **Esport duo** : le chiffre clé (MMR, verdict, MMR des joueurs) dans un bloc incliné coloré.
  - **Esport néon** : bandeau sombre, lignes haute et basse et chiffres lumineux à la couleur du rang.
  - **Esport or** : noir et or, façon finale.
  - **Esport carbone** : fibre de carbone tissée, liseré du rang.
  - **Esport vitesse** : traits de vitesse à la couleur du rang, lueur en bout de bandeau.
  - **Esport rétro** : coucher de soleil synthwave, liseré jaune.
  - **Esport contour** : le bandeau incliné presque transparent, cerné d'un liseré blanc, barre du rang.
- **Néon** : fond sombre, contour et chiffres lumineux à la couleur du rang.
- **Clair** : verre blanc, texte sombre.
- **Contour** : presque transparent, simple liseré blanc.
- **Arcade** : rétro, police à chasse fixe, cadre pixel et lignes de balayage.
- **Icône** : le strict minimum, logo de rang et MMR (en fin de partie : verdict et variation).
- **Rang** : fond plein teinté à la couleur de ton rang, qui change à chaque promotion.
- **Équipe** : liseré bleu ou orange selon ton camp dans la partie.
- **Stream** : sans fond, gros chiffres cernés de noir, lisibles même sur une vidéo compressée.
- **Ticker** : façon cotation boursière, chasse fixe, ▲ et ▼ devant les hausses et les baisses.
- **Contraste élevé** : noir, blanc, jaune et rose, plus gros, symboles en plus des couleurs.
- **Pastilles** : plus de panneau, chaque info dans sa propre capsule.

Et trois variantes de la carte détaillée : **Carte néon**, **Carte claire** et **Carte esport**.

Un style inconnu (config éditée à la main) retombe sur Compact. Pour les comparer sans le jeu :
`overlay.html?demo&icons&scene=Galerie`, puis le sélecteur de style de la barre de démo.

Par défaut, tout est rangé là où le HUD de Rocket League laisse de la place : en partie en bas à gauche,
fin de partie en bandeau sous le tableau des scores, joueurs à droite, session à gauche.

Par défaut : `Tab` **ou le pavé tactile** maintenus montrent les joueurs, comme le tableau des scores
du jeu ; `F8` masque tout. Le pavé tactile est un bouton comme les autres : il peut être associé à
n'importe quelle action dans Paramètres → Raccourcis.

## MMR des autres joueurs

La récupération du MMR des autres joueurs est optionnelle. Si tu as accès à un serveur compatible,
saisis son **adresse HTTPS** et sa **clé API** dans Paramètres → MMR des joueurs, puis clique sur
« Tester la connexion ». L’adresse doit être celle du serveur final. Tu peux aussi renseigner ces
champs dans `local.json` à la racine du projet, un fichier ignoré par Git.

```json
{ "remote_mmr": { "enabled": true, "url": "https://mmr.example.org", "api_key": "ta-cle-api" } }
```

Au lancement, l’app reprend ces paramètres si sa configuration ne contient pas déjà de clé API.

Format réel (vérifié le 2026-10-11) : `GET /players?ids=epic:…,steam:…` →
`data.players[] = {player: {platform, platformUserId}, ranks: [{playlistId, tier, division, mmr, played}]}`.
Le rang et la division affichés pour les autres joueurs sont ceux du serveur ; un mode `played: false`
(« Unranked, 100 MMR ») est traité comme sans MMR.
Pour tous les joueurs du tableau (toi, tes coéquipiers et les adversaires), le rang, la division et
le MMR affichés sont toujours ceux du **ranked 2v2**,
même dans un autre mode ou une partie privée. Si le 2v2 est indisponible, ils restent inconnus.
Ton MMR en partie et les variations de fin de partie restent ceux du mode joué, séparés de ce tableau.

- L'app s'identifie comme `RLOverlay/<version>` et n'envoie **qu'une requête groupée** quand les joueurs
  de la partie changent (au plus une toutes les 15 s, cache de 10 min par joueur). Si la requête groupée
  échoue à cause d'un seul joueur invalide (`502 UPSTREAM_ERROR`), l'app interroge
  `/player/{plateforme}/{id}` avec au maximum deux appels simultanés, en priorité pour les adversaires.
  Chaque rang s'affiche dès réception, sans attendre les joueurs plus lents. Une clé refusée (401/403)
  ou une limite serveur (429) arrête les nouvelles requêtes.
- Les demandes identiques en attente sont regroupées. Pendant une partie, les profils encore manquants
  sont retentés au maximum deux fois, à 30 secondes d'intervalle, sans redemander les profils reçus
  ni ceux des joueurs partis. Une actualisation forcée de ton MMR n'affiche pas d'abord l'ancien cache.
- Ton propre MMR est redemandé quelques secondes après chaque match. Les valeurs serveur concernent
  uniquement les modes classés : elles ne remplacent jamais le MMR casual. Une correction de fin de
  partie doit correspondre au résultat, rester dans une variation de 40 MMR et arriver avant la
  partie suivante, dans la minute qui suit. Sinon l'estimation attend la prochaine recherche.
- La première réponse réussie est enregistrée dans `%APPDATA%\RLOverlay\remote_sample.json`. Si le format
  n'est pas reconnu, le test le signale et ce fichier sert à adapter l'analyse.
- Serveur indisponible ou clé absente : l'overlay affiche ton historique avec ces joueurs à la place.

### Source de secours : Tracker Network

Si le serveur principal ne répond pas, ou ne connaît pas un joueur, l'app interroge l'API publique de
Tracker Network (`https://public-api.tracker.gg`, en-tête `TRN-Api-Key`), avec une clé validée pour
Rocket League (accord du gérant). Clé à saisir dans Paramètres → Rangs des joueurs → « Source de
secours », ou dans `local.json` (section `tracker`, ou `rlstats` pour l'ancien nom) :

```json
{ "tracker": { "api_key": "…" } }
```

- Tracker cherche par **pseudo** (Epic, PlayStation, Xbox) ou par SteamID64 ; l'ID Epic seul renvoie 404.
  Le pseudo vient de l'API de stats du jeu. Les joueurs Switch ne sont pas cherchés.
- Un appel par joueur (6 au plus par partie). Clé refusée ou limite atteinte (401/403/429) : arrêt immédiat.
- Après un échec du serveur principal, Tracker est utilisé seul pendant 2 minutes (pas d'attente du délai
  d'expiration à chaque partie), puis le principal est retenté automatiquement.
- `api.tracker.gg` (API interne du site, protégée par Cloudflare) n'est jamais utilisé.

### Sobriété (pas de bannissement)

- **Mémoire locale** (3e source) : chaque MMR récupéré est gardé 6 h dans `history.db` ; un joueur recroisé
  dans ce délai ne coûte aucune requête.
- Joueur introuvable sur Tracker : pas redemandé pendant 6 h. Ton propre MMR n'est jamais demandé à
  Tracker (le log du jeu le donne).
- Budget par heure glissante : 120 appels au serveur principal, 40 à Tracker ; au-delà, l'app attend.
- « Trop de requêtes » (429) ou clé refusée (401/403) : la source concernée est laissée tranquille 30 min.

## Logos de rang officiels

Ils ne sont pas versionnés (images de Psyonix). L'app les cherche dans `%APPDATA%\RLOverlay\ranks\` puis
dans `ranks\` à la racine du projet, nommés par numéro de tier :

`0` Non classé · `1-3` Bronze I-III · `4-6` Argent · `7-9` Or · `10-12` Platine · `13-15` Diamant ·
`16-18` Champion · `19-21` Grand Champion · `22` Supersonic Legend (formats `.png`, `.webp`, `.svg`, `.jpg`).

Un logo manquant est remplacé par le badge dessiné.

## Configuration

`%APPDATA%\RLOverlay\config.json`, modifiée par la fenêtre de paramètres. Une config d'une version
précédente est migrée automatiquement (choix conservés).

**Sauvegardes.** Chaque jour où l'app tourne, une copie de `history.db` part dans
`%APPDATA%\RLOverlay\backups\history-AAAA-MM-JJ.db` ; les 7 dernières sont gardées, rien ne quitte le PC. Chaque
copie est vérifiée avant d'être gardée : une copie abîmée ne remplace aucune ancienne, et l'échec se voit sur
l'icône (infobulle et ligne du menu, sans notification). Pour restaurer : Paramètres → Avancé → **Restaurer une
sauvegarde…**, puis quitter et relancer RLOverlay. L'historique remplacé reste dans
`backups\history-avant-restauration-….db`, jamais effacé automatiquement.

**Journal.** `%APPDATA%\RLOverlay\logs\rloverlay.log` (et `veilleur.log` pour l'ouverture avec le jeu), 1 Mo
× 4 fichiers au plus : démarrage, sauvegardes, migrations, erreurs. Une erreur qui se répète n'est notée qu'une
fois. Clic droit sur l'icône → **Ouvrir le journal**.

- **Seuils de rangs** : estimations communautaires 2026 pour le 2v2, ajustables dans
  `%APPDATA%\RLOverlay\ranks.json` : `{"2v2": [min Bronze I, …, min SSL]}`.

## Bon à savoir

- Le MMR exact n'est écrit dans le log **qu'à la recherche suivante** : sans serveur MMR, l'écran de fin
  affiche une estimation, corrigée automatiquement ensuite.
- En groupe, le log donne le MMR du chef de groupe : il est ignoré dans ce cas.
- Quitter le serveur ne prouve pas un forfait. L'app reconnaît aussi le vainqueur dans les mises à
  jour et le podium, puis attend deux secondes les événements tardifs lors d'une sortie. Sans
  résultat confirmé, elle n'ajoute ni défaite ni variation de MMR à cette partie.
- Lance l'app directement avec `run.bat` pour utiliser ton profil Windows habituel.

## Développement

```
.venv\Scripts\python -m unittest discover -s tests -t .   # toute la suite, une vingtaine de secondes
.venv\Scripts\python -m pip install -r requirements-dev.txt   # une fois : ruff
.venv\Scripts\ruff check
.venv\Scripts\python -m http.server 8790 --bind 127.0.0.1   # puis http://localhost:8790/web/overlay.html?demo&icons
```

Le panneau de statistiques a la même démo : `http://localhost:8790/web/stats.html?demo&icons`. Ses calculs
(sans affichage) sont dans `web/statscore.js`, testés par `tests/statscore.test.js` avec Node.js : la suite
Python les lance si `node` est installé, sinon ce test est sauté.

Cartes ajoutées le 2026-11-12, une par fichier dans `web/extras/` (calcul et dessin, test dans
`tests/<nom>.test.js`) : forme récente (`forme.js`), cette semaine et la précédente (`semaine.js`), parties par
rang (`rangs.js`), records (`records.js`), mois par mois (`mois.js`), après une série de défaites (`serie.js`),
quand tu marques (`minutes.js`), matchs serrés ou larges (`ecarts.js`), avant / après une date de ton choix sur 7 j, 30 j ou tout l'historique
(`avantapres.js`). Chacune s'inscrit par `rlExtra(dessin)`
et se redessine avec la page. Pour en couper une sans Git : retirer sa ligne `<!-- Tn --><script …>` de
`web/stats.html` ; le serveur local ne sert que des noms simples de `web/extras/`.

Le moteur (`rloverlay/engine/`) est en trois parties : `core.py` (état partagé, log, serveur MMR, session),
`match.py` (match en cours) et `view.py` (ce qu'affichent les overlays). La fenêtre des paramètres
(`rloverlay/settings/`) : `window.py`, `home.py` (accueil), `pages.py` (réglages), `widgets.py` et `theme.py`.
`web/common.js` et `web/common.css` (badges de rang, aides d'affichage) servent aux deux pages.

## Licence

RLOverlay est distribué sous [GNU GPL version 3](LICENSE) (GPL-3.0-only).
