# ADR 0020 — Shipment documents: rate confirmation, BOL, cargo photo and POD

> **Amended by [ADR 0025](0025-stabilization-custody-dispatch-replay.md)** (2026-12-18): the BOL and cargo photo rule applies to all three pickup paths (stop confirmation, trip pickup, local pickup at the shipper), and removal is serialized with pickups and closing.

Date: 2026-12-17. Status: accepted prototype implementation decision.

## Context

Until now a shipment held only references to paperwork: a POD number typed at the delivery
confirmation or on the trip. Dispatchers need the papers themselves next to the load: the rate
confirmation the shipment was created from, the bill of lading and a photo of the freight at
pickup, and the signed proof of delivery.

## Decision

- One table, `shipment_documents` (migration `0019_documents`), stores each file with its kind
  (`RATE_CON`, `BOL`, `CARGO_PHOTO`, `POD`, `OTHER`), an optional stop, file name, detected type,
  size, SHA-256, notes, who uploaded it and when.
- Files are kept in PostgreSQL (`bytea`, loaded only when the file is opened). The prototype has a
  single database and no object storage; the 4 MB limit per file keeps rows small and stays
  under the hosting platform's 4.5 MB request limit. Moving the bytes to object storage later
  only changes where `content` lives.
- Upload is the raw file body (`POST /shipments/{id}/documents?kind=&stop_id=&filename=`) with an
  idempotency key, not a multipart form. The server decides the type from the file's first bytes
  (PDF, JPEG, PNG, WebP); the browser's claim and the file extension are ignored. A rate
  confirmation must be a PDF, a cargo photo an image.
- BOL and cargo photo belong to a pickup stop, POD to a delivery stop. With exactly one stop of
  that type the stop is filled in; otherwise it must be chosen.
- Gates:
  - a pickup is confirmed (`PICKED_UP`, or a trip `PICKUP` event at that site) only when the stop
    has an active BOL and an active cargo photo (`409 DOCUMENTS_REQUIRED`);
  - a shipment closes only when every delivery stop has an active POD document. The POD
    reference text stays as an optional note.
- Documents are never deleted. Removal is a soft state with a reason and stays in the history.
  A POD of a closed shipment, or the last BOL / photo of a confirmed pickup, cannot be removed
  (`409 DOCUMENT_IN_USE`).
- Read-only users see the list (names, kinds, dates) but cannot open files: paperwork carries
  names, phone numbers and signatures. Files are served inline with `nosniff`, `no-store` and a
  sandboxing Content-Security-Policy, so an uploaded file cannot run script in the app's origin.
- The rate-confirmation import stores the PDF on the shipment it creates.
- Each upload and removal writes an audit event (`DOCUMENT_<KIND>`, `DOCUMENT_REMOVED`).

## Not decided here

Virus scanning, OCR of BOL / POD contents, e-signatures, retention periods and sharing documents
with brokers or carriers.
