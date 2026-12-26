# Anforderungsdokumentation

Retroaktive Erfassung: Der Katalog beschreibt die im Projekt
umgesetzten Anforderungen nachträglich (Stand: nach Container- und
CI-Einführung). Jede Anforderung hat eine stabile ID (`REQ-###`) und
einen zugeordneten Test; die Tests referenzieren ihre REQ-ID im
Kommentar (`# REQ-###`).

## funktionale Anforderungen

| ID | Titel | Beschreibung | Status | Abgedeckt durch |
|----|-------|--------------|--------|-----------------|
| REQ-001 | Mails lesen | Nachrichten listen, Inhalt und Tags auslesen (Entschlüsselung in-process). | umgesetzt | `test_message_view_maps_metadata_and_tags`, `test_message_view_includes_decrypted_body`, `test_message_view_reports_decryption_error`, `test_list_messages_uses_expected_endpoint` |
| REQ-002 | Mails durchsuchen | Suche per Query und erweiterte Suche mit Absender/Empfänger/Betreff/Zeitraum-Filtern. | umgesetzt | `test_search_passes_query_through`, `test_extended_search_passes_filters` |
| REQ-003 | Ordnerstruktur abfragen | Ordnerhierarchie inkl. Verschachtelung (2+ Ebenen) auslesen. | umgesetzt | `test_list_folders_builds_two_level_hierarchy` |
| REQ-004 | Tags auflisten | Benutzerdefinierte Tags auflisten. | umgesetzt | `test_labels_cache_is_used_per_type` |
| REQ-005 | Filterregeln auflisten | Vorhandene Filterregeln auflisten. | umgesetzt | `test_tool_filter_crud` |
| REQ-006 | Anhänge lesen | Anhänge auflisten und Inhalt als Base64 abrufen. | umgesetzt | `test_list_attachments_maps_metadata`, `test_get_attachment_returns_base64_content` |
| REQ-007 | Mails senden | E-Mails versenden (Entwurf + verschlüsselt/signiertes Paket); Absender- und Empfänger-Validierung. | umgesetzt | `test_send_email_builds_draft_and_package`, `test_send_email_rejects_wrong_from`, `test_send_email_rejects_missing_recipients`, `test_send_email_rejects_bad_body_format`, `test_send_email_requires_public_key_without_cleartext` |
| REQ-008 | Entwürfe verwalten | Entwürfe erstellen, bearbeiten und versenden. | umgesetzt | `test_create_draft_returns_id_and_encrypts_body`, `test_create_draft_rejects_wrong_from`, `test_create_draft_rejects_missing_recipients`, `test_update_draft_edits_without_sending`, `test_send_draft_decrypts_and_sends`, `test_send_draft_rejects_empty_recipients`, `test_send_draft_rejects_attachments` |
| REQ-009 | Als gelesen markieren | Nachrichten als gelesen/ungelesen markieren. | umgesetzt | `test_tool_mark_read_and_unread` |
| REQ-010 | Mails verschieben | Nachrichten in einen Zielordner verschieben. | umgesetzt | `test_label_and_move_use_expected_payload` |
| REQ-011 | Mails taggen | Tags zu Nachrichten hinzufügen und entfernen. | umgesetzt | `test_tool_tag_and_untag`, `test_label_and_move_use_expected_payload` |
| REQ-012 | Tags verwalten | Tags erstellen und löschen. | umgesetzt | `test_tool_tag_create_and_delete` |
| REQ-013 | Filterregeln verwalten | Filterregeln erstellen (Sieve/Tree) und löschen. | umgesetzt | `test_tool_filter_crud`, `test_filter_mapping` |
| REQ-014 | Archivieren | Nachrichten in den Systemordner Archive (ID 6) verschieben. | umgesetzt | `test_tool_archive_and_spam_use_system_folder_ids` |
| REQ-015 | Spam | Nachrichten in den Systemordner Spam (ID 4) verschieben. | umgesetzt | `test_tool_archive_and_spam_use_system_folder_ids` |
| REQ-016 | Löschen | Nachrichten endgültig löschen. | umgesetzt | `test_tool_delete_messages` |
| REQ-017 | Star | Nachrichten markieren/demarkieren (System-Label „Starred"). | umgesetzt | `test_star_uses_starred_system_label`, `test_unstar_unlabels` |
| REQ-018 | Ordner verwalten | Ordner erstellen (auch verschachtelt), umbenennen, löschen. | umgesetzt | `test_create_folder_uses_type3_and_default_color`, `test_create_folder_nested_under_parent`, `test_rename_and_delete_folder`, `test_default_color_requires_existing_labels` |
| REQ-019 | Antworten/Weiterleiten | Auf Nachrichten antworten (inkl. CC bei „Allen antworten") und weiterleiten. | umgesetzt | `test_reply_builds_draft_linked_to_original`, `test_reply_all_includes_cc`, `test_forward_builds_fwd_draft` |
| REQ-021 | Anhänge senden | Anhänge verschlüsselt hochladen und mitsenden; bei Signierung wird eine Anhang-Signatur erzeugt. | umgesetzt | `test_attachment_encrypt_decrypt_roundtrip`, `test_attachment_signature_is_verifiable`, `test_send_email_with_signing_includes_attachment_signature`, `test_send_email_uploads_attachments_and_includes_keys`, `test_send_email_rejects_invalid_attachment_base64` |

## nicht-funktionale Anforderungen

| ID | Titel | Beschreibung | Status | Abgedeckt durch |
|----|-------|--------------|--------|-----------------|
| REQ-020 | Read-only-Modus | Jegliche Schreibzugriffe sind konfigurierbar deaktivierbar; Werkzeuge stehen dann nicht zur Verfügung. | umgesetzt | `test_read_only_service_rejects_write`, `test_read_only_registers_only_read_tools`, `test_require_write_blocks_in_read_only`, `test_tool_write_blocked_in_read_only`, `test_tool_create_draft_registered_and_write_gated` |
| REQ-022 | Bearer-Auth | Der MCP-Server ist durch Bearer-Token geschützt; ungültige Tokens werden abgewiesen, zu kurze Tokens beim Start abgelehnt. | umgesetzt | `test_bearer_auth_allows_valid_token`, `test_bearer_auth_rejects_invalid_token`, `test_settings_reject_short_token` |
| REQ-023 | Kein Secret-Leak | Fehlerpfade geben nur HTTP-Status und API-Code aus, niemals den Response-Body oder Credentials. | umgesetzt | `test_api_error_does_not_leak_response_body` |
| REQ-024 | Proton-Login | Anmeldung per SRP (Referenz-verifiziert) mit 2FA/TOTP. | umgesetzt | `test_hash_password_v3_matches_reference`, `test_srp_proofs_match_reference`, `test_expand_hash_is_deterministic_and_256_bytes` |
| REQ-025 | Ende-zu-Ende-Verschlüsselung | PGPym-basierte Schlüsselverwaltung, Paketbau mit/ohne Signatur, Entschlüsselung in-process. | umgesetzt | `test_key`, `test_draft_and_package_roundtrip`, `test_build_package_signature_roundtrip`, `test_build_package_unsigned_has_signature_field_zero` |

## Nicht testbare Anforderungen

| ID | Titel | Beschreibung | Letzte Prüfung |
|----|-------|--------------|----------------|
| REQ-026 | Datenschutz: Datenminimierung | Der Server verarbeitet ausschließlich Proton-Mail-Daten für den lokalen MCP-Zugriff; keine Telemetrie, keine Dritt-Endpunkte. Live-Verifikation am Test-Konto. | 2026-12 (Live-Tests) |
| REQ-027 | Container-Bereitstellung | Auslieferung als Container (non-root, Healthcheck) via CI nach ghcr.io. Verifikation über die CI-Pipeline. | 2026-12 (CI-Run) |
