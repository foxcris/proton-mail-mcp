# AGENTS.md — proton-mail-mcp

## Secrets — NIEMALS in Logs/Outputs

- Keine Credentials/Tokens/Cookies/TOTP/Passphrases in Exception-Messages oder Logs
- Exception-Messages: nur HTTP-Status + API-Code, NIEMALS `resp.text`
- Live-Tests: nur Längen/Counts/Booleans, nie Werte

## Coding-Regeln

- Minimal-invasiv: Nur betroffene Stellen ändern, Struktur/Namen beibehalten
- Markierung: `# CHANGED: <was und warum>` bei jeder Änderung an bestehenden Dateien
- Sprache: Englisch in Code, Deutsch in Konversation
- Style: 4 Leerzeichen, Single Quotes, Semicolons (TS/JS, falls verwendet)

## Projekt-Fakten

- Login: `login.py` mit `curl-cffi` (`impersonate='chrome'`) — alter SRP/httpx-Flow verboten (CAPTCHA 9001)
- TOTP: Single-use (30s) — bei `TotpReuse` (Code 8002) auf nächstes Fenster warten
- Mail-Crypto: PGPym in-process; keine externen GPG-Prozesse, keine Passphrase in argv
- Tests: `uv run pytest tests/ -q`
- Lokales Projekt: kein Remote, Deploy oder Systemeingriff ohne ausdrückliche Freigabe

## Globale Regeln (aus ~/.vibe/AGENTS.md)

- Ehrlichkeit: Keine Halluzinationen — Unsicheres als `UNSURE:` markieren
- Freigabe: Vor Fixes/Config-Änderungen Plan als Klartext zeigen + Freigabe abwarten
- Prüfen heißt prüfen: „prüfe“ = nur untersuchen + Befund, keine Fixes
