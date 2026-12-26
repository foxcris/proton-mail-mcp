# Architektur

## Bausteine

| Baustein | Zweck | Technologie |
|----------|-------|-------------|
| `proton_mail_mcp/server.py` | FastMCP-Server + Starlette-App, Bearer-Auth, Healthcheck | FastMCP, uvicorn |
| `proton_mail_mcp/tools.py` | MCP-Werkzeuge (Lesen/Schreiben) über `MailService` | FastMCP-Tools |
| `proton_mail_mcp/config.py` | Settings (Zugangsdaten via Environment, Read-only-Flag, Token-Mindestlänge) | pydantic-settings |
| `proton_mail_mcp/proton/login.py` | Proton-Anmeldung (SRP + TOTP) mit curl-cffi | curl-cffi (`impersonate='chrome'`) |
| `proton_mail_mcp/proton/srp.py` | SRP-Proofs (Referenz-verifiziert) | pure Python |
| `proton_mail_mcp/proton/crypto.py` | PGPym-Krypto: Schlüssel, Paketbau, Signatur, Entschlüsselung | PGPy |
| `proton_mail_mcp/proton/client.py` | Proton-API-Client (REST, Labels, Messages, Filter, Anhänge) | httpx/curl-cffi |
| `proton_mail_mcp/proton/keychain.py` | Adress-Schlüsselverwaltung | PGPy |
| Container | Laufzeit: python:3.14-slim, non-root `mcp` (uid 1000), Healthcheck (401 = lebendig) | Docker |

## Datenflüsse

```
MCP-Client (lokal, Bearer-Token)
   → FastMCP (Bearer-Auth) → MailService (Read-only-Gate)
      → ProtonClient (SRP-Session, curl-cffi) → Proton-API
      → MailCrypto (PGPym: encrypt/sign/decrypt, in-process)
   → Antwort an MCP-Client
```

## Krypto-Grundsätze

- Ent- und Verschlüsselung in-process (PGPym); keine externen
  GPG-Prozesse, keine Passphrase in argv.
- Versand: standardmäßig verschlüsselt+signiert; Cleartext nur nach
  expliziter Empfänger-Freigabe (`allow_cleartext`).
- Anhänge: verschlüsselt hochgeladen; bei signiertem Versand wird
  pro Anhang eine Signatur erzeugt (multipart-Feld `Signature`).

## Betrieb

- Container-Image: `ghcr.io/foxcris/proton-mail-mcp:latest`
  (Tags: `latest` + Commit-SHA, gebaut in CI).
- CI: `.github/workflows/ci.yml` — lint (ruff), pytest, trivy
  (fs + image, CRITICAL/HIGH = Fail), build-and-push auf `main`.
- Konfiguration: Environment/`.env` (nie committen); Details in
  `docs/data-protection.md` und `README.md`.
- API-Besonderheiten (verifiziert): `docs/proton-mail-api.md`.

## Bekannte Einschränkungen

- Entwürfe mit Anhängen senden: nicht möglich (Session-Key-Recovery
  mit PGPy nicht machbar) — dokumentiert, Bewusst-Entscheidung.
- Forward übernimmt Original-Anhänge nicht mit — dokumentiert.
