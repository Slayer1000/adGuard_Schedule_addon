# Sperrstunde

Zeitgesteuerte Sperren für **AdGuard Home**: Seiten wie `kleinanzeigen.de`, die nicht in AdGuards
Liste „Bestimmte Dienste sperren" stehen, zu festen Zeiten sperren – für einzelne Geräte oder alle.

![Oberfläche](docs/screenshot.png)

## Funktionen

- **Dienste-Vorlagen zum Anhaken** (TikTok, Instagram, Reddit, YouTube, Kleinanzeigen …) – wie in AdGuard,
  plus beliebige eigene Domains
- Regeln mit beliebig vielen Geräten und Zeitfenstern (auch über Mitternacht, z. B. 18:00–06:00)
- Geräteauswahl direkt aus den AdGuard-Clients
- Wochenansicht pro Regel mit aktueller Uhrzeit
- **Kurz freigeben** (15 Min. bis 3 Std.), danach sperrt die Regel automatisch wieder
- Regeln einzeln ein-/ausschalten, Protokoll aller Schaltvorgänge
- Kein Cron: Der Container prüft selbst jede Minute bzw. alle 30 s, was gelten soll.
  Nach Neustart oder Stromausfall stimmt der Zustand sofort wieder.

## Dienste-Vorlagen

Die Vorlagen stehen in [`app/vorlagen.json`](app/vorlagen.json). Regeln speichern nur die Vorlage
(z. B. `tiktok`), nicht die einzelnen Domains – wird eine Vorlage erweitert, gilt das nach
`git pull && docker compose up -d --build` automatisch für alle Regeln, die sie nutzen.

Fehlt einer App eine Domain: im AdGuard-Abfrageprotokoll beim gesperrten Gerät nachsehen, was noch
durchkommt, und in `vorlagen.json` ergänzen (oder in der Regel unter „Weitere Domains").

![Regel bearbeiten](docs/editor.png)

## So funktioniert es

Sperrstunde schreibt die gerade aktiven Sperren in AdGuard unter
**Filter → Benutzerdefinierte Filterregeln** – eingerahmt von

```
! >>> sperrstunde – automatisch verwaltet, bitte nicht von Hand ändern
||kleinanzeigen.de^$client='SK_iphone'
! <<< sperrstunde
```

Nur dieser Block wird verändert; eigene Regeln außerhalb bleiben unangetastet.
Die Regeln selbst liegen im Docker-Volume (`/data/regeln.json`).

## Installation

```bash
git clone https://github.com/Slayer1000/adGuard_Schedule_addon.git sperrstunde
cd sperrstunde
cp .env.example .env
nano .env            # AdGuard-Adresse, Benutzer und Passwort eintragen
docker compose up -d --build
```

Danach: **http://SERVER-IP:8098** (Port über `SPERRSTUNDE_PORT` in `.env` änderbar)

### Einstellungen (`.env`)

| Variable | Bedeutung | Standard |
|---|---|---|
| `ADGUARD_URL` | Adresse der AdGuard-Weboberfläche | `http://192.168.21.105:8080` |
| `ADGUARD_USER` / `ADGUARD_PASSWORD` | Zugang zur AdGuard-Weboberfläche | – |
| `UI_USER` / `UI_PASSWORD` | optionaler Passwortschutz für Sperrstunde | aus |
| `SPERRSTUNDE_PORT` | Port der Weboberfläche | `8098` |
| `SYNC_INTERVALL` | Prüfintervall in Sekunden | `30` |
| `TZ` | Zeitzone (in `docker-compose.yml`) | `Europe/Berlin` |

### Aktualisieren

```bash
git pull && docker compose up -d --build
```

## Gut zu wissen

- **Geräte** werden über den Namen des AdGuard-Clients angesprochen (Einstellungen → Client-Einstellungen).
  Damit das zuverlässig klappt, braucht das Gerät eine feste IP (Fritzbox) und beim iPhone
  „Private WLAN-Adresse: Fest".
- **Verzögerung:** Geräte merken sich DNS-Antworten kurz. Eine Sperre greift deshalb oft erst nach
  1–2 Minuten bzw. beim nächsten Öffnen der App.
- **Mobile Daten** umgehen jede Sperre im Heimnetz. Beim iPhone „WLAN-Unterstützung" ausschalten
  (Einstellungen → Mobilfunk), sonst weicht es bei gesperrten Seiten automatisch aufs Mobilnetz aus.
- Für Dienste aus AdGuards eigener Liste (TikTok, Reddit, Instagram …) kann man auch AdGuards
  eingebauten Zeitplan nutzen („Dienstblockierung anhalten"). Sperrstunde ist für alles andere –
  oder wenn man alles an einer Stelle haben möchte.

## Entwicklung

```bash
pip install -r requirements.txt pytest
pytest                                                    # Zeitplan-Logik
uvicorn tests.mock_adguard:app --port 3999 &              # AdGuard-Nachbau (admin / geheim)
ADGUARD_URL=http://127.0.0.1:3999 ADGUARD_USER=admin ADGUARD_PASSWORD=geheim \
  DATEN_VERZEICHNIS=./data uvicorn app.main:app --port 8090 --reload
```
