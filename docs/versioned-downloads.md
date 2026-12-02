# Téléchargements versionnés et mises à jour

## Principe : GitHub Releases uniquement

Les apps **TICTAC LIVE** (APK) et **Tictac Studio Radio** (EXE) ne se téléchargent / ne se mettent à jour **que** depuis :

`https://github.com/stickrdc-paulin/tictac-live/releases/...`

(aliases `latest/download/…` ou assets taggés `vX.Y.Z`).

**Interdit** comme source de binaires :

- Verpex / cPanel (`wp-content/uploads/…`)
- tictachebdo.cd, stickrdc.cd, WHMCS, CDN perso
- chemins locaux `www/downloads` hébergeant des `.exe` / `.apk`

Publier une **GitHub Release** (tag `vX.Y.Z` + assets) met à jour en même temps :

1. **Mon compte** (WordPress) — liens + libellés via l'API Releases (cache 6 h)
2. **TICTAC Studio (Windows)** — check in-app `GET /update` → API GitHub Releases
3. **TICTAC LIVE (Android)** — `UpdateChecker` → API GitHub Releases
4. **Secours catalogue** — `downloads/index.json` (raw GitHub) si l'API est indisponible ; les champs `download` pointent quand même vers Releases

## Assets à joindre à chaque Release

| Rôle | Nom (obligatoire) | Optionnel versionné |
|------|-------------------|---------------------|
| APK stable (`latest/download`) | `TICTAC-LIVE.apk` | `TICTAC-LIVE-X.Y.Z.apk` |
| EXE stable Windows | `Tictac-Studio-Radio.exe` | `Tictac-Studio-Radio-X.Y.Z.exe` |
| Setup Inno (si build) | — | `Tictac-Studio-Radio-Setup-X.Y.Z.exe` |

Les URLs stables `releases/latest/download/TICTAC-LIVE.apk` et `…/Tictac-Studio-Radio.exe` ne changent **jamais** de chemin : seul le fichier derrière `latest` change.

## Flux de publication

1. Bump `windows-studio` / `android-shell` VERSION, rebuild.
2. Créer la Release GitHub `vX.Y.Z` avec les assets (stables **et** versionnés).
3. Mettre à jour `downloads/index.json` sur `main` (version + URLs GitHub) — secours catalogue.
4. Aucun upload de binaire sur Verpex. Le mu-plugin WordPress ne doit servir que des URLs `github.com/.../releases/...`.

## Windows — check in-app

- `windows-studio/app_update.py` interroge `api.github.com/.../releases/latest`.
- Secours : `raw.githubusercontent.com/.../downloads/index.json` (pas tictachebdo.cd).
- Toute URL de téléchargement hors préfixe Releases est rejetée / remplacée par l’alias stable GitHub.
- Compare `tag_name` (sans `v`) à `APP_VERSION` locale.
- UI : bandeau « Mise à jour disponible » + lien téléchargement (`/update`).
- Hors ligne / erreur réseau → `available=false`, `offline=true` — **aucun** faux positif bloquant.

## Android — check in-app

- `UpdateChecker` interroge d’abord l’API GitHub Releases, puis `index.json` raw.
- Ouvre uniquement une URL `github.com/stickrdc-paulin/tictac-live/releases/...`.

## WordPress (Mon compte) — hors repo

Plugin `stick-tth-live-apps.php` (mu-plugin sur cPanel tictache / tictachebdo.cd) :

- Doit résoudre le catalogue vers GitHub Releases uniquement
- Ne doit plus proposer de fallback Verpex / `wp-content/uploads/tictac-live/*.apk|exe`
- Si un vieux `index.json` reste sur Verpex, le supprimer ou le faire pointer exclusivement vers GitHub (idéalement supprimer le dossier uploads des binaires)

## Dépôt — pas de binaires trackés

- `.gitignore` ignore `*.exe`, `*.apk`, `downloads/*.exe`, `downloads/*.apk`
- `downloads/` ne garde que `index.json` (catalogue → URLs GitHub)
- Les scripts de build peuvent copier un miroir local dans `downloads/` pour packaging, mais ces fichiers ne sont **pas** commités
