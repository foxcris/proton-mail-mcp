# Proton Mail API notes

Quellen: offizielle Proton-Clients auf GitHub, insbesondere `ProtonMail/WebClients`,
`ProtonMail/clients` und `ProtonMail/android-mail`. Die folgende Übersicht ist
aus dem Quellcode abgeleitet, nicht aus einer offiziellen Public-API-Doku.

## Basen

- Account/Core: `https://account.proton.me/api`
- Mail: `https://mail.proton.me/api`

## Messages

- `GET /mail/v4/messages` — Metadaten, Paging, `LabelID`, `Keyword`, Filter
- `GET /mail/v4/messages/{id}` — Metadata + Body
- `PUT /mail/v4/messages/read` — `{ "IDs": [...] }`
- `PUT /mail/v4/messages/unread` — `{ "IDs": [...] }`
- `PUT /mail/v4/messages/label` — Tag hinzufügen oder verschieben
  - Body: `{ "Action": 1, "IDs": [...], "LabelID": "...", "SpamAction": optional }`
- `PUT /mail/v4/messages/unlabel` — Tag entfernen
- `PUT /mail/v4/messages/{id}/mark/ham` — aus Spam herausnehmen
- `POST /mail/v4/messages` — Draft erstellen
- `POST /mail/v4/messages/{id}` — Draft senden
- `POST /mail/v4/messages/send/direct` — direkter Versand

System-Label-IDs laut WebClients:

- Inbox: `0`
- All Drafts: `1`
- All Sent: `2`
- Trash: `3`
- Spam: `4`
- All Mail: `5`
- Archive: `6`
- Sent: `7`
- Drafts: `8`
- Outbox: `9`
- Starred: `10`
- Scheduled: `12`

## Labels und Ordner

- `GET /core/v4/labels?type=1` — Tags
- `GET /core/v4/labels?type=3` — Custom-Folders
- `GET /core/v4/labels?type=4` — System-Folders
- `POST /core/v4/labels` — Tag oder Folder erzeugen
  - `Type`: `1` = Tag, `3` = Folder, `4` = System-Folder
- `DELETE /core/v4/labels/{id}` — löschen

## Filter

- `GET /mail/v4/filters`
- `POST /mail/v4/filters`
- `GET /mail/v4/filters/{id}`
- `PUT /mail/v4/filters/{id}`
- `DELETE /mail/v4/filters/{id}`
- `PUT /mail/v4/filters/check`
- `PUT /mail/v4/filters/order`

Filter können als `Sieve` und/oder `Tree` übergeben werden. Das Web-Client-Modell
verwendet `ID`, `Name`, `Status`, `Version`, `Simple`, `Tree` und `Sieve`.

## Krypto

- Nachrichten sind PGP-verschlüsselt; der Body wird mit den Adress-Keys geöffnet.
- Versand verwendet einen gemeinsamen Session-Key und pro Empfänger ein
  `BodyKeyPacket`.
- Externe Empfänger ohne Public-Key können nur mit explizitem Cleartext-Flag
  bedient werden; dann wird der Session-Key als `BodyKey` offengelegt.
- Implementierung nutzt PGPym (`sessionkey=`-Unterstützung), keine externen
  GPG-Prozesse.

## Verifizierte Besonderheiten (live getestet)

- Login (SRP + 2FA/TOTP), Key-Entsperrung, Lesen, Body-Entschlüsselung,
  Ordner-/Label-Abfrage, Versand (mit/ohne Anhang), Mark-as-Read, Tagging,
  Verschieben, Star, erweiterte Suche, Reply/Forward-Drafts, Filter-CRUD
  und Ordner-Verwaltung wurden gegen die echten Server verifiziert.
- Label-/Ordner-Typen: `1` = Label, `2` = Kontaktgruppe, `3` = Nutzer-Ordner,
  `4` = Systemordner. Type `0` ist ungültig (API 2011).
- Batch-Endpunkte (`messages/read`, `label`, `unlabel`) antworten mit
  HTTP 200, Top-Level-Code `1001` und einem `Responses`-Array; maßgeblich
  ist der Code je Eintrag (`1000` = OK).
- `AutoSaveContacts` muss ein `int` sein (Bool führt zu API 2002).
- Label-Farben müssen der Proton-Standardpalette entsprechen; freie
  Hex-Farben werden mit `Invalid color` (API 2001) abgelehnt.
- Free-Konten haben Limits: max. 3 Ordner und max. 3 Labels (API 2011
  bei Überschreitung).
- Message-Drafts akzeptieren als `MIMEType` nur `text/plain` oder
  `text/html` — `multipart/mixed` führt zu „The MIMEType only allows
  text/html, or text/plain" (API 0). Der Body bleibt auch bei Anhängen
  der reine Text; `multipart/mixed` gehört nicht ins Package
  („Invalid package type", API 2001).
- Signierte Sendungen verlangen Signaturen je Anhang
  („One or more attachments are missing a signature", API 2011):
  die detached Signatur über die Klartext-Anhangsdaten geht als binäre
  OpenPGP-Pakete im multipart-Feld `Signature` beim Attachment-Upload mit
  (Referenz: WebClient attachmentUploader.ts; armored führte zu HTTP 500).
  Live verifiziert: signierter Versand mit signiertem Anhang wird
  akzeptiert und das empfangene Attachment trägt das `Signature`-Feld.
- Attachment-Upload: `POST mail/v4/attachments` ist **multipart/form-data**
  mit `Filename`, `MIMEType`, optional `MessageID` und den binären Feldern
  `KeyPackets` (PKESK, base64-dekodiert) und `DataPacket` (SEIPD);
  JSON-Upload schlägt fehl (API 11101).
- Attachment-Download: `GET mail/v4/attachments/{id}` liefert die binären
  DataPackets (der `/blob`-Suffix existiert nicht, HTTP 404).
- Endgültiges Löschen: `PUT mail/v4/messages/delete` mit `{'IDs': [...]}`;
  `DELETE mail/v4/messages/{id}` existiert nicht (HTTP 405).

## Offene Punkte

- Anhänge weiterleiten (Forward mit Original-Anhängen) ist nicht
  implementiert.
