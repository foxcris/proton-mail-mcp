# proton-mail-mcp

MCP-Server für Proton Mail mit Bearer-Auth und optionalem Read-only-Modus.
Der Server spricht die Proton-Web-/Mobile-API direkt an und nutzt PGPym für
OpenPGP-Operationen in-process.

## Status

- Implementiert: Mail lesen/suchen (mit Absender/Empfänger/Betreff/Zeitraum-
  Filtern), Anhänge lesen und senden, Ordner/Tags/Filter lesen und schreiben,
  Senden (standardmäßig signiert), Entwürfe anlegen/bearbeiten/senden,
  Antworten/Weiterleiten, Favorisieren, endgültig löschen, Bearer-Auth,
  Read-only-Modus.
- Getestet: SRP known-answer, PGPym-Roundtrip, Bearer-Auth, Read-only-Tools,
  Service-Layer mit Testdaten (Ordner-Hierarchie, Tags, Mails, Anhänge).
- **Live verifiziert** (Test-Konto): Login mit 2FA, Key-Entsperrung, Lesen mit
  Body-Entschlüsselung, Ordner-Hierarchie (2 Ebenen), Tags, Senden (signiert,
  mit und ohne signiertem Anhang), Anhang-Entschlüsselung, Entwürfe
  (anlegen/bearbeiten/senden), Antworten, Mark-as-Read, Verschieben
  (Archiv/Trash), Star, erweiterte Suche, Filter anlegen/löschen.
  Details und API-Besonderheiten: `docs/proton-mail-api.md`.

## Setup

```bash
uv sync --extra dev
cp .env.example .env
# .env ausfüllen
uv run proton-mail-mcp
```

Alternativ als Modul:

```bash
uv run proton-mail-mcp
```

Der MCP-Endpoint liegt unter `/mcp`. Er erwartet bei jedem Request:

```http
Authorization: Bearer $MCP_AUTH_TOKEN
```

## Umgebung

| Variable | Bedeutung |
|---|---|
| `PROTON_USERNAME` | Proton-Benutzername |
| `PROTON_PASSWORD` | Proton-Passwort |
| `TOTP_SEED` | Base32-TOTP-Seed, falls 2FA aktiv |
| `MAILBOX_PASSWORD` | Mailbox-Passphrase; leer = `PROTON_PASSWORD` |
| `PROTON_ADDRESS_EMAIL` | Absender-Adresse, falls mehrere Adressen existieren |
| `MCP_AUTH_TOKEN` | Bearer-Token für MCP-Clients, mind. 16 Zeichen |
| `MCP_READ_ONLY` | `true` = nur Lese-Tools registrieren |
| `MCP_HOST` / `MCP_PORT` | Bind-Adresse des MCP-Servers |

## Tools

Read-only:

- `mail_list`
- `mail_get`
- `mail_search`
- `mail_list_folders`
- `mail_list_tags`
- `mail_list_filters`

Write:

- `mail_send`
- `mail_create_draft`
- `mail_mark_read`
- `mail_move`
- `mail_tag`
- `mail_create_tag`
- `mail_delete_tag`
- `mail_create_filter`
- `mail_delete_filter`
- `mail_archive`
- `mail_spam`
- `mail_delete`
- `mail_star`
- `mail_create_folder`
- `mail_rename_folder`
- `mail_delete_folder`
- `mail_reply`
- `mail_forward`
- `mail_update_draft`
- `mail_send_draft`

Bei `MCP_READ_ONLY=true` werden nur die Read-only-Tools registriert. Zusätzlich
blockiert der Service-Layer jede Schreibaktion, auch wenn ein Tool fälschlich
aufgerufen würde.

## Bekannte Einschränkungen

- Entwürfe mit Anhängen können nicht gesendet werden (Session-Key-Recovery
  aus `KeyPackets` mit PGPym nicht möglich).
- Beim Weiterleiten werden Anhänge des Originals nicht mitgeschickt.
- Free-Konten: max. 3 Ordner und 3 Labels; Label-Farben müssen der
  Proton-Standardpalette entsprechen.

## Sicherheit

- Keine Secrets in Logs, Exception-Texten oder Tool-Rückgaben.
- API-Fehler enthalten nur HTTP-Status und Proton-API-Code, keine Response-Bodies.
- Der Bearer-Vergleich ist konstantzeit.
- PGPym arbeitet in-process; keine Passphrasen über argv oder temporäre Keyrings.
- Versand ohne Empfänger-Public-Key schlägt fehl, außer `allow_cleartext=True`
  wurde explizit gesetzt.

## Tests

```bash
uv run pytest tests/ -q
```

## Container

Multi-stage-Image (non-root, Healthcheck auf dem Endpunkt inkl. 401-Check):

```bash
docker compose up -d --build
```

Die Konfiguration kommt aus `.env` (Vorlage `.env.example`). Der Container
bindet intern auf `0.0.0.0`, der Host-Port ist loopback-only
(`127.0.0.1:8099:8099`). MCP-Clients verbinden sich mit
`http://127.0.0.1:8099/mcp` und dem Bearer-Token aus `MCP_AUTH_TOKEN`.

Auf dem Docker-Host (`home2.lan`): Repo clonen, `.env` anlegen (chmod 600),
`docker compose up -d --build`.

## CI

GitHub-Actions-Pipeline (wie in `proton-calendar-ha`):

1. **pytest** — komplette Testsuite unter Python 3.14 via uv
2. **trivy** — Container-Build + Vulnerability-Scan (fs + Image,
   CRITICAL/HIGH brechen den Build)
3. **build-and-push** — bei Push auf `main` wird das Image nach
   `ghcr.io/foxcris/proton-mail-mcp` geschoben (Tags `latest` + Commit-SHA)

Wöchentlicher Cron-Lauf fängt aktualisierte CVE-Datenbanken und neue
Basisimage-Updates ab; Dependabot aktualisiert Docker-/Pip-/Actions-Pins.

Deploy des gebauten Images auf dem Docker-Host:

```bash
docker compose pull   # oder: image: ghcr.io/foxcris/proton-mail-mcp:latest
docker compose up -d
```
