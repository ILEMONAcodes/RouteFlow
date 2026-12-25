# RouteFlow Abuja API

FastAPI backend for RouteFlow dispatch (package delivery) in Abuja (FCT) only.
The rider is called a `courier` in backend code; UI copy says rider.

## Stack

- Python 3.12+
- FastAPI
- SQLAlchemy 2 (async)
- PostgreSQL with PostGIS
- Redis
- ARQ (background workers)
- Alembic (migrations)

## Layout

```
app/
  core/     config, security, db, redis, events (live bus), storage
            (private photos/documents), time (Africa/Lagos), audit
  models/   user, courier, delivery, pricing, payment, rating, safety, audit
  modules/  auth, customers, couriers, deliveries, pricing, live
            (WebSocket + rider location), files (local-dev photo/document
            serving),
            payments, ratings, safety, admin (router, schemas, service each)
migrations/ Alembic migrations
```

Routes are under `/v1`: `/auth` (OTP; admin role is existing-admin-only
sign-in, generic/no-SMS for other numbers), `/customers`, `/couriers`
(including `POST /couriers/location`, multipart
`POST /couriers/documents`, `GET /couriers/me/documents`), `/deliveries`
(including `POST /deliveries/{id}/photos`), `/pricing/quotes`, `/ws`
(authenticated WebSocket: auth first message, then subscribe/location),
`/files/{key}` (local-development photos/documents only, ownership
checked), `/payments`, `/ratings`, `/safety`, `/admin` (overview,
couriers/documents approval, deliveries detail/cancel, payouts, manual
remittances, effective price rules, incidents; actions audit-logged).

Delivery lifecycle:
`requested -> assigned -> picked_up -> in_transit -> delivered`, plus
`cancelled`, `expired`, and `failed`. Pickup requires the pickup code and
an uploaded pickup photo; completion requires the receiver code and an
uploaded delivery photo. Photos and rider documents are private storage
keys, never client-supplied paths/URLs: S3 presigned links in
production, authenticated local files in development (documents:
owner rider or admin only). Document upload is JPEG/PNG/WebP/PDF by
magic bytes, max 10MB, expiry required for permit/licence/insurance/
inspection; replacing a required document resets it to pending and
forces an approved rider offline. Money is integer kobo; balances come
from the append-only `ledger_entries` table. Admin overview uses the
Africa/Lagos day (revenue = commission + service fees on deliveries
completed today).

## Database note

The initial migration was rewritten for the dispatch schema while the
product is pre-launch (it includes the `photo_uploaded` delivery-event
type). Existing local databases must be recreated before running
`poetry run alembic upgrade head`; do not upgrade an old local database
in place.

## Status

Live quotes, phone OTP auth (including existing-admin dashboard
sign-in), real delivery lifecycle with codes, WebSocket live tracking
with polling/REST fallback, photo proof, Paystack/COD ledger, rider
document upload/approval, and the real-data admin dashboard are wired
to the web app. Still later: notifications, ratings saving, share
tracking, service worker/offline, native rider wrapper. EXIF metadata
is not stripped from photos/documents yet. No schema change was needed
for admin/documents (the document storage key lives in the existing
`courier_documents.file_path` column).
