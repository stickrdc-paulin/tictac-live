# TIC-23 — TICTAC Studio Régie 1.2.1

**Date (Africa/Lubumbashi)** : 2026-11-30 ~23:50 UTC+2  
**Statut** : exigences UI + install OK ; Release GitHub v1.2.1 publiée  
**PR** : https://github.com/stickrdc-paulin/tictac-live/pull/9  
**Release** : https://github.com/stickrdc-paulin/tictac-live/releases/tag/v1.2.1  
**Branche** : `cursor/studio-features-setup-121-4a33`

## Livrables

| Artefact | Chemin local |
|----------|--------------|
| Setup Inno | `E:\STICKHOSTING\tictac-live\windows-studio\dist\installer\TICTAC-Studio-Regie-Setup-1.2.1.exe` |
| EXE portable | `E:\STICKHOSTING\tictac-live\windows-studio\dist\TICTAC-Studio-Regie-1.2.1.exe` (+ alias `TICTAC-Studio-Regie.exe`) |
| Install PC | `%LOCALAPPDATA%\TICTAC-Studio\` — `version.txt` = **1.2.1** ; FileVersion **1.2.1** |
| AppId Inno (fixe) | `{8F3C2A1B-9D4E-4B6A-A7C1-2E5F8D0B91A3}` |

Pas de binaire Verpex : updates = `source: github_releases` uniquement.

## Validations UI (app installée, serveur local `:49526`)

| Exigence | Résultat |
|----------|----------|
| Version 1.2.1 | OK — titre fenêtre + `/version` |
| Offline (message + pill) | OK — login + régie « Hors ligne — liste cache » |
| Onglets Playlist / Jingles / Diffusion | OK |
| Playlist seq / random / shuffle_cycle | OK — select + API `play_mode=shuffle_cycle` |
| Diffusion Icecast / Shoutcast | OK — formulaire protocole Icecast/Shoutcast |
| `/update` GitHub-only | OK — `source=github_releases`, remote 1.2.0, local 1.2.1 → `available=false` |

## Preuves (captures)

- `E:\STICKHOSTING\tictac-live\windows-studio\dist\proof\studio-window-0.png` — fenêtre native login 1.2.1 + texte offline  
- `E:\STICKHOSTING\tictac-live\windows-studio\dist\proof\studio-1.2.1-reporters.png`  
- `E:\STICKHOSTING\tictac-live\windows-studio\dist\proof\studio-1.2.1-playlist.png`  
- `E:\STICKHOSTING\tictac-live\windows-studio\dist\proof\studio-1.2.1-jingles.png`  
- `E:\STICKHOSTING\tictac-live\windows-studio\dist\proof\studio-1.2.1-diffusion.png`  
- `E:\STICKHOSTING\tictac-live\windows-studio\dist\proof\validation-1.2.1.json`

## Notes

- Nettoyage anciennes copies : Inno `PrepareToInstall` + `studio_regie.ensure_installed` (Downloads / Desktop / raccourcis) ; `dist/` de build **protégé**.  
- Fenêtre native restée sur login sans cookies WP admin ; UI régie validée via le HTML/CSS/JS servi par l’EXE installé (port 49526) + injection session pour captures onglets.
