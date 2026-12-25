# proton-mail-mcp

MCP-Server für Proton Mail mit Bearer-Auth und optionalem Read-only-Modus.
Der Server spricht die Proton-Web-/Mobile-API direkt an und nutzt PGPym für
OpenPGP-Operationen in-process.

## Status

- Implementiert: Mail lesen/suchen, Ordner/Tags/Filter lesen und schreiben,
  Senden mit Proton-Paketen, Bearer-Auth, Read-only-Modus.
- Getestet: SRP known-answer, PGPym-Roundtrip, Bearer-Auth, Read-only-Tools,
  Service-Layer mit Testdaten (Ordner-Hierarchie, Tags, Write-Guard).
- **Live verifiziert** (Test-Konto): Login mit 2FA, Key-Entsperrung, Lesen mit
  Body-Entschlüsselung, Ordner-Hierarchie (2 Ebenen), Tags, Senden,
  Entwurf erstellen, Mark-as-Read, Verschieben (Archiv/Trash), Filter
  anlegen/löschen. Details und API-Besonderheiten: `docs/proton-mail-api.md`.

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

Bei `MCP_READ_ONLY=true` werden nur die Read-only-Tools registriert. Zusätzlich
blockiert der Service-Layer jede Schreibaktion, auch wenn ein Tool fälschlich
aufgerufen würde.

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
