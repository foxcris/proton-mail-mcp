# Datenschutz & Verschlüsselung

Grundhaltung: der Nutzer bleibt Herr der eigenen Daten. Der Server
verarbeitet ausschließlich Proton-Mail-Daten für den lokalen
MCP-Zugriff — keine Telemetrie, keine Dritt-Endpunkte, keine
Weitergabe.

## Datenminimierung

- Verarbeitet werden nur die Daten, die die MCP-Werkzeuge brauchen
  (Nachrichten-Metadaten, Inhalte, Tags, Ordner, Filter, Anhänge).
- Keine dauerhafte lokale Speicherung von Mail-Inhalten; alles läuft
  transient über den Prozess.
- Zugangsdaten (Proton-Passwort, Mailbox-Passwort, TOTP, MCP-Token)
  ausschließlich via Environment/`.env` — nie im Repo, nie in Logs.

| Datenfeld | Zweck | Aufbewahrung |
|-----------|-------|--------------|
| Proton-Credentials | Login (SRP + TOTP) | transient im Prozess |
| MCP-Bearer-Token | Server-Zugriffsschutz | Environment |
| Mail-Inhalte | Tool-Ausgaben | transient, keine Dateien |

## Verschlüsselung

- Transport: TLS zur Proton-API; der MCP-Server lauscht standardmäßig
  nur auf localhost (`127.0.0.1:8099` im Compose-Mapping).
- Mail-Inhalte: Ende-zu-Ende per PGPym (in-process), Versand
  verschlüsselt+signiert; Cleartext nur mit expliziter
  Empfänger-Freigabe (`allow_cleartext`).
- Anhänge: verschlüsselt (AES/PGP-Pakete); Signatur pro Anhang bei
  signiertem Versand.

## Secrets-Handhabung

- `*.env`, `*creds*`, `secrets*` sind via `gitignore` und
  `.dockerignore` ausgeschlossen.
- Exception-Messages: nur HTTP-Status + API-Code, niemals
  `resp.text` oder Credentials (geprüft durch
  `test_api_error_does_not_leak_response_body`).
- Live-Tests geben nur Längen/Counts/Booleans aus, nie Werte.
- Bei einem Leak: sofort melden, betroffene Secrets rotieren,
  Vorfall dokumentieren.
