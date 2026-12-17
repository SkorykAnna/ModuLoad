# ADR 0013 — Rate confirmation PDF → draft shipment

Status: ACCEPTED for the prototype, 2026-12-16. Extraction rules are PROPOSED.

## Context

The owner wants to upload rate cons (addresses, dimensions, rate) instead of typing them.
There are no real rate con samples yet, so the safest option was chosen: local rules and
no external services.

## Decision

1. `POST /api/v1/ratecons/parse` (Admin / Dispatcher, CSRF) accepts an `application/pdf`
   body up to 4 MB and 15 pages. Text is extracted with `pypdf` 7.4.0 (pure Python). The PDF
   is neither stored nor logged; the response is only a draft for review.
2. Scans / photos without a text layer are refused with an explanation; OCR is not
   implemented. Encrypted PDFs are refused.
3. Rules: numbers (Load / Order / Conf, PO, BOL, PU#, Delivery / Appt#), rate (total,
   linehaul, accessorials: fuel, detention, lumper, stop-off, layover, TONU…), equipment,
   commodity, weight, unit count and type, `LxWxH` dimensions, stops by heading (Pick up /
   Shipper / Origin / PU n, Delivery / Consignee / Receiver / DEL n) with the address from
   the `City, ST ZIP` line and the street before it, suite / dock, date and window (Phase 3a
   parsers), and the time zone by state with a flag for states in two zones. Missing values
   are never invented; they are reported as issues.
4. UI: "Import rate con (PDF)" on Shipments → a review form for every field → "Create draft
   shipment". Each stop reuses an existing facility with the same street + ZIP or creates a
   new one (geocoded by the server, ADR 0012); then a DRAFT shipment with references,
   appointments and a cargo line is created. Rates become charges (ADR 0015).
5. Location search (`q`) also matches street, city and ZIP.

## Consequences / open

- Accuracy depends on broker templates; 3–5 samples (de-identified is fine) are needed.
- Possible extensions: broker-specific templates, OCR, or a hosted extraction service
  (needs an owner decision about sending PDFs to an external API).
- On the hosted stand a real rate con puts real addresses and rates into Supabase once the
  draft is created; that is the owner's decision at each import.
