# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionierung nach [SemVer](https://semver.org/).

## [Unreleased]

### Added

- MCP-Server für Proton Mail: Lesen/Suchen, Senden (verschlüsselt +
  signiert), Entwürfe, Ordner-/Tag-/Filter-Verwaltung, Star,
  Archiv/Spam/Löschen, Anhänge (lesen + senden), Reply/Forward
- Bearer-Token-Auth und konfigurierbarer Read-only-Modus
- Retroaktive Anforderungsdokumentation (`docs/requirements.md`,
  REQ-001 bis REQ-027) inkl. Meta-Test zur Abdeckung
- Architektur- und Datenschutz-Doku (`docs/architecture.md`,
  `docs/data-protection.md`)
- Container (Dockerfile, docker-compose) und CI-Pipeline
  (lint + pytest + trivy + build-and-push nach ghcr.io)
- Lint-Job (ruff, gepinnte Kernregeln) und Dependabot

### Fixed

- toter Code in `forward_message` entfernt (unerreichbarer Block
  nach `return`, referenzierte undefinierte `cc`/`bcc`)
- unbenutzte Imports entfernt (crypto.py, test_service.py)
