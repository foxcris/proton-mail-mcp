# Testplan

Zuordnung Tests ↔ Anforderungen. Der Meta-Test
`tests/test_requirements_coverage.py` prüft, dass jede `REQ-###` aus
`docs/requirements.md` in `tests/` referenziert wird.

## Testorganisation

| Datei | Inhalt |
|-------|--------|
| `tests/test_api.py` | API-Endpunkt-Mapping, Payloads, Fehlerpfade ohne Secret-Leak |
| `tests/test_auth.py` | Bearer-Auth, Settings-Validierung, Read-only-Gating |
| `tests/test_crypto.py` | PGPym-Schlüssel, Paketbau (Roundtrip, Signatur) |
| `tests/test_service.py` | Service-/Tool-Logik: Lesen, Suchen, Senden, Entwürfe, Ordner, Tags, Filter, Anhänge |
| `tests/test_srp.py` | SRP-Login gegen Referenzwerte |

## Traceability

Die vollständige Zuordnung REQ ↔ Tests steht in
`docs/requirements.md` (Spalte „Abgedeckt durch"); die Tests selbst
tragen ihre REQ-ID als Kommentar (`# REQ-###`) über der
Testfunktion.

## Regeln

- Neue Funktionalität kommt mit Tests; der REQ-Kommentar ist Pflicht
  (sonst failt der Meta-Test).
- Nicht automatisiert prüfbare Anforderungen (z. B. REQ-026
  Datenminimierung) stehen im Abschnitt „Nicht testbare
  Anforderungen" der requirements-Doku und werden manuell verifiziert.
- Ausführen: `uv run pytest tests/ -q`.
