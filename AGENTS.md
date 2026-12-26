# AGENTS.md — proton-mail-mcp

Diese Datei folgt dem Regelwerk des Projekt-Templates
(`project-template`, Abschnitte 1–12) und ergänzt die
projektspezifischen Fakten. Kernregeln des Templates gelten
unverändert; hier steht, was projektbezogen wichtig ist.

## 1. Anforderungen und Tests

- Der Anforderungskatalog ist retroaktiv erfasst:
  `docs/requirements.md` (REQ-001 bis REQ-027, Status „umgesetzt").
- Der Meta-Test `tests/test_requirements_coverage.py` erzwingt, dass
  jede REQ-### in `tests/` referenziert ist — niemals deaktivieren.
- Jeder neue Test trägt seine REQ-ID als Kommentar (`# REQ-###`)
  über der Testfunktion; Zuordnung in `docs/test-plan.md`.
- Tests: `uv run pytest tests/ -q`

## 2. Secrets — NIEMALS in Logs/Outputs (REQ-023)

- Keine Credentials/Tokens/Cookies/TOTP/Passphrases in
  Exception-Messages oder Logs.
- Exception-Messages: nur HTTP-Status + API-Code, NIEMALS `resp.text`.
- Live-Tests: nur Längen/Counts/Booleans, nie Werte.
- Bei einem Leak: sofort melden, Secrets rotieren, Vorfall
  dokumentieren.

## 3. Coding-Regeln

- Minimal-invasiv: Nur betroffene Stellen ändern, Struktur/Namen
  beibehalten; Änderungen an bestehenden Dateien mit
  `# CHANGED: <was und warum>` markieren.
- Sprache: Englisch in Code, Deutsch in Konversation.
- Style: 4 Leerzeichen, Single Quotes; Lint via
  `uvx ruff check .` (Regelwerk in `pyproject.toml` gepinnt).
- Unsicherheiten als `UNSURE:`-Kommentar an der Stelle markieren.

## 4. Projekt-Fakten

- Login: `login.py` mit `curl-cffi` (`impersonate='chrome'`) —
  alter SRP/httpx-Flow verboten (CAPTCHA 9001).
- TOTP: Single-use (30s) — bei `TotpReuse` (Code 8002) auf nächstes
  Fenster warten.
- Mail-Krypto: PGPym in-process; keine externen GPG-Prozesse, keine
  Passphrase in argv.
- Read-only-Modus (REQ-020): Schreib-Tools stehen dann nicht zur
  Verfügung — `mcp_read_only=true`.
- Archiv = Ordner-ID `6`, Spam = Ordner-ID `4` (System-Ordner).
- Architektur: `docs/architecture.md`; Datenschutz:
  `docs/data-protection.md`; API-Besonderheiten (verifiziert):
  `docs/proton-mail-api.md`.

## 5. Bekannte Einschränkungen

- Entwürfe mit Anhängen senden: nicht möglich
  (Session-Key-Recovery mit PGPy nicht machbar) — dokumentiert.
- Forward übernimmt Original-Anhänge nicht mit — dokumentiert.

## 6. Betrieb (Container + CI)

- Image: `ghcr.io/foxcris/proton-mail-mcp:latest` (+ Commit-SHA),
  gebaut in CI auf `main`.
- CI: lint (ruff) + pytest + trivy (fs + image, CRITICAL/HIGH =
  Fail) + build-and-push; Dependabot wöchentlich.
- Lokales Projekt: kein Deploy oder Systemeingriff ohne
  ausdrückliche Freigabe.

## 7. Branches, Tags, Issues, Orchestrierung

- Branches/Tags: Abschnitt 10 des Templates (`feat/`, `fix/`,
  SemVer-Tags, `main` geschützt).
- Issues: Abschnitt 12 des Templates (Scope-Prüfung durch den
  Agenten, Umsetzungsvorschlag zur Freigabe, `fixes #N`).
- Agenten-Orchestrierung: Abschnitt 11 des Templates (Master
  delegiert und verifiziert; Delegation überträgt keine
  Verantwortung).

## 8. Globale Regeln (aus ~/.vibe/AGENTS.md)

- Ehrlichkeit: Keine Halluzinationen — Unsicheres als `UNSURE:`
  markieren.
- Freigabe: Vor Fixes/Config-Änderungen Plan als Klartext zeigen +
  Freigabe abwarten.
- Prüfen heißt prüfen: „prüfe" = nur untersuchen + Befund, keine
  Fixes.
