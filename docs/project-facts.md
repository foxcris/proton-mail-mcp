# Projekt-Fakten — proton-mail-mcp

Projektspezifisches Wissen, das keine Regel ist: Eigenheiten von
APIs und Umgebungen, bekannte Einschränkungen, Betrieb-Details.
Regeln stehen in der AGENTS.md.

## Login & Authentifizierung

- Login über `login.py` mit `curl-cffi` (`impersonate='chrome'`);
  der alte SRP/httpx-Flow ist verboten — Proton liefert dann
  CAPTCHA (API-Code 9001).
- TOTP ist single-use (30s-Fenster); bei `TotpReuse`
  (API-Code 8002) auf das nächste Fenster warten.

## Krypto

- Mail-Kryptographie in-process über PGPym; keine externen
  GPG-Prozesse, keine Passphrase in argv.
- Versand standardmäßig verschlüsselt + signiert; Cleartext nur mit
  expliziter Empfänger-Freigabe (`allow_cleartext`).
- Signierte Sendungen erzeugen pro Anhang ein `Signature`-Feld.

## IDs und Konventionen

- System-Ordner: Archiv = `6`, Spam = `4`.
- Star nutzt das dynamisch aufgelöste System-Label „Starred".
- Read-only-Modus: `mcp_read_only=true` entfernt alle Schreib-Tools.

## Bekannte Einschränkungen (bewusste Entscheidungen)

- Entwürfe mit Anhängen senden: nicht möglich
  (Session-Key-Recovery mit PGPy nicht machbar).
- Forward übernimmt die Original-Anhänge nicht mit.

## Betrieb

- Image: `ghcr.io/foxcris/proton-mail-mcp:latest` (+ Commit-SHA);
  MCP-Port 8099; Healthcheck: 401 ohne Token = lebendig.
- API-Besonderheiten (verifiziert): `docs/proton-mail-api.md`.
