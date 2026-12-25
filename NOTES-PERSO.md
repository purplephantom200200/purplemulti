# PurpleMulti

Version personnelle d'[Evanovar RAM](https://github.com/evanovar/RobloxAccountManager)
d'evanovar (branche `perso`). La licence GPL-3 et le copyright d'origine sont conservés.

## Lancer

- **Comme une vraie app** : double-clic sur `Installer PurpleMulti.cmd`. Il
  construit l'exe, l'installe dans `%LOCALAPPDATA%\Programs\PurpleMulti` et
  crée un raccourci dans le menu Démarrer : PurpleMulti apparaît dans la
  recherche Windows, et clic droit > « Épingler à la barre des tâches ».
  Relance-le après chaque mise à jour du code. Options (dans un terminal) :
  `--desktop` (raccourci sur le bureau), `--uninstall` (retire l'app, garde
  les comptes).
- **Depuis les sources** (pour tester un changement) : double-clic sur
  `Lancer PurpleMulti.cmd`.

Dans les deux cas, les données sont dans `%LOCALAPPDATA%\PurpleMulti`, hors du
dépôt. Une ancienne copie portable qui a déjà ses comptes dans
`AccountManagerData`, à côté de l'app, continue de les utiliser.

Seuls les noms visibles ont changé. La classe `RobloxAccountManager`, le fichier
`packaging/EvanovarRAM.spec` et les URL de l'updater gardent leur nom, pour que
les fusions avec l'original restent simples.

## Comment l'app fonctionne

| Partie | Fichier | Rôle |
| --- | --- | --- |
| Interface | `src/utils/ui.py` | Toute l'UI PySide6 (8 800 lignes) |
| Comptes | `src/classes/account_manager.py` | Liste des comptes, sauvegarde atomique, `.bak`, connexions automatisées via Selenium |
| Ajout à la main | `src/features/browser_sign_in.py` | Bouton « Add Account » : navigateur normal, session lue après sa fermeture |
| API Roblox | `src/classes/roblox_api.py` | Cookie → ticket d'authentification → lien `roblox-player:` → lancement du client |
| Chiffrement | `src/classes/encryption.py` | Modes Windows (DPAPI), mot de passe, ou aucun |
| Multi-instance | `src/features/account_actions.py` | Mutex singleton de Roblox, ou fermeture du handle via Handle64 |
| Suivi | `src/features/launch_monitor.py`, `presence.py`, `auto_rejoin.py` | Confirmation du lancement par les logs du client, présence, reconnexion |
| Fenêtres | `src/features/window_*.py`, `headless_manager.py` | Renommage, grille, masquage |

Pour se connecter, Roblox demande un ticket à usage unique à partir du cookie
`.ROBLOSECURITY`, puis l'app ouvre le client avec ce ticket. Le cookie est donc
l'équivalent d'une session ouverte : qui le possède contrôle le compte.

## Différences avec l'original

- Mode « Password + Windows account » (le plus sûr, proposé par défaut au
  premier lancement) : le fichier est chiffré avec le mot de passe, puis scellé
  avec DPAPI. Il faut les deux pour l'ouvrir : un fichier volé ne peut même pas
  être attaqué par essais de mots de passe sur un autre PC. Comme DPAPI, il ne
  survit pas à une réinstallation de Windows, d'où la sauvegarde automatique.
- Mode « Windows account » (ex-« Hardware ») : DPAPI, lié au compte Windows,
  au lieu d'une clé déduite d'identifiants matériels lisibles par n'importe
  quel programme.
- Mode mot de passe : PBKDF2-SHA256 à 600 000 itérations au lieu de
  PBKDF2-SHA1 à 100 000.
- Les anciens fichiers et leur `.bak` sont convertis à l'ouverture.
- Connexion : un mauvais mot de passe au démarrage permet de réessayer, avec
  une attente croissante après 2 échecs (2 s, 4 s, 8 s… jusqu'à 60 s).
- Verrouillage automatique (modes avec mot de passe) : après 15 min sans
  activité par défaut, quand l'app est réduite ou cachée dans la barre des
  tâches, et sur Win+L. `Ctrl+L` ou le cadenas en bas de la barre latérale
  verrouillent tout de suite. Auto-Rejoin, Anti-AFK et les clients Roblox
  continuent de tourner. Réglages : `Settings > Misc > Auto-Lock`.
  Code : `src/features/unlock_guard.py` et `_lock_app` dans `ui.py`.
- Choisir un chiffrement au premier lancement chiffre tout de suite le
  fichier ouvert (avant, il restait en clair jusqu'au redémarrage).
- L'auto-update ne remplace plus jamais l'application par la version d'origine.

- Interface refaite : thème violet par défaut, nouvelle icône, barre latérale,
  cartes, interrupteurs et réglages en onglets.
- « Add Account » ouvre un navigateur ordinaire, sans Selenium ni script dans la
  page : tu te connectes et passes la vérification toi-même, puis tu fermes la
  fenêtre (sans te déconnecter) et le compte est ajouté. Le profil temporaire est
  supprimé ensuite. Le mot de passe tapé n'est pas enregistré.
- `Import User:Pass` fait pareil pour une liste : plusieurs navigateurs ordinaires
  côte à côte (nombre réglable : `Import Browsers at Once`) et une fenêtre d'aide
  pour copier chaque identifiant. Rien n'est tapé automatiquement : c'est ce qui
  déclenchait la vérification impossible. Le mot de passe de la liste est enregistré.
- `Account Creator` et `Javascript` passent toujours par Selenium.
- `Ctrl+1`, `Ctrl+2`… ouvrent les pages de la barre latérale, dans l'ordre affiché
  (les catégories se déplacent et se masquent).
- Multi Roblox toujours actif : plus d'interrupteur, il démarre avec l'app.
  Si Roblox est déjà ouvert et que tu refuses de le fermer, la page Multi
  Roblox affiche « Start Now ». Le choix Default / Handle64 reste sur la page.
- Sauvegarde automatique (`Settings > Misc > Automatic Backup`) : un `.rambak`
  protégé par son propre mot de passe, tous les 7 jours par défaut, dans
  `Documents\PurpleMulti Backups`, en gardant les 5 derniers. Le mot de passe
  est rangé avec les comptes chiffrés, et effacé si tu désactives la fonction.
  Pour restaurer : `Import Accounts` + ce mot de passe. Code :
  `src/features/auto_backup.py`.
- Onglet `Settings > Donations` : il n'apparaît que si `DONATION_LINKS`, en haut de
  `src/utils/ui.py`, contient au moins un lien (PayPal, Ko-fi…). Chaque lien
  a une carte avec « Copy Link » et « Open ».
- Listes vides (comptes, Auto-Rejoin, jeux récents) : message centré qui dit
  quoi faire. Avatars pas encore chargés : initiales du pseudo.
- Le lanceur fait `uv sync` à chaque démarrage (instantané si rien n'a changé),
  donc les nouvelles dépendances arrivent toutes seules après une fusion.

## Légèreté

- Dépendances : `pyside6-essentials` + `pyside6-addons` au lieu du paquet
  `pyside6`, qui installait aussi WebEngine et Pdf (355 Mo jamais utilisés).
  Addons ne sert qu'à QtMultimedia, pour les fonds vidéo.
- Exe (`scripts/build.py`) : le `.spec` exclut les modules Python et les
  fichiers Qt que l'app ne charge jamais (Selenium macOS/Linux, DevTools et
  trio, QtQuick/QML/Pdf, rendu OpenGL logiciel, traductions Qt…). Si un jour
  une fonction a besoin de l'un d'eux, retire-le des listes `EXCLUDED_*`.
- Le module WebSocket n'est chargé que si le serveur est activé.

Si `uv sync` laisse PySide6 cassé (`DLL load failed while importing QtCore`),
les paquets PySide6 se partagent des fichiers :
`uv sync --reinstall-package pyside6-essentials --reinstall-package pyside6-addons --reinstall-package shiboken6`.

## Interface

| Partie | Fichier | Rôle |
| --- | --- | --- |
| Styles | `src/utils/theme_styles.py` | Tous les composants, avec les variantes de boutons (`primary`, `ghost`, `danger`, `icon`) |
| Briques de page | `src/utils/ui_kit.py` | Cartes, en-têtes de page, pastilles, lignes de réglage, `EmptyState`, `OptionCard`, `initials()` |
| Icône | `assets/icon-source.png` | Image d'origine ; `uv run python scripts/make_icon.py [image.png]` régénère `icon.ico` et l'image du README |
| Couleurs | `src/features/color_themes.py` | Palette `default` (Purple) et les 7 autres thèmes |
| Thème actif | `src/utils/theme_runtime.py` | Jetons `@RAM_*@`, interrupteurs SVG, barre de titre Windows |

Pour changer une couleur ou un composant, modifie ces fichiers plutôt que
d'ajouter un style dans `ui.py`. Les champs numériques ont besoin de la règle
`subcontrol-origin: border` de `theme_styles.py`, sans quoi leur zone de saisie
retombe à 1 px.

## Limites

- DPAPI seul protège contre le vol du fichier et contre les autres comptes
  Windows, pas contre un programme qui tourne sous ta session. Les modes avec
  mot de passe résistent mieux à ce cas, au prix d'une saisie à chaque
  démarrage.
- Une fois l'app déverrouillée, les cookies sont en mémoire : le verrouillage
  protège contre quelqu'un devant ton PC, pas contre un programme malveillant
  déjà lancé sous ta session. L'attente après les erreurs ralentit les essais
  au clavier ; contre un fichier copié, c'est la dérivation de clé (et le
  scellement Windows) qui protège.
- DPAPI ne survit pas à une réinstallation de Windows ni à une réinitialisation
  forcée du mot de passe Windows. Active la sauvegarde automatique (ou fais un
  export de temps en temps) : c'est le seul moyen de récupérer les comptes dans
  ces cas.
- Les exports `.rambak` faits ici ne s'ouvrent pas dans la version d'origine.

## Récupérer les nouveautés de l'original

L'interface ayant été largement réécrite, attends-toi à des conflits dans
`src/utils/ui.py` quand l'original modifie ses pages.

Une fois tes changements commités :

```powershell
git fetch upstream
git merge upstream/main
uv sync --locked
```
