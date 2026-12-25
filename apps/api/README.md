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
  core/     config, security, db, redis, events (live bus), storage (photos)
  models/   user, courier, delivery, pricing, payment, rating, safety, audit
  modules/  auth, customers, couriers, deliveries, pricing, live
            (WebSocket + rider location), files (local-dev photo serving),
            payments, ratings, safety, admin (router, schemas, service each)
migrations/ Alembic migrations
```

Routes are under `/v1`: `/auth`, `/customers`, `/couriers` (including
`POST /couriers/location`), `/deliveries` (including
`POST /deliveries/{id}/photos`), `/pricing/quotes`, `/ws` (authenticated
WebSocket: auth first message, then subscribe/location), `/files/{key}`
(local-development photos only), `/payments`, `/ratings`, `/safety`,
`/admin`.

Delivery lifecycle:
`requested -> assigned -> picked_up -> in_transit -> delivered`, plus
`cancelled`, `expired`, and `failed`. Pickup requires the pickup code and
an uploaded pickup photo; completion requires the receiver code and an
uploaded delivery photo. Photos are private storage keys, never
client-supplied URLs: S3 presigned links in production, authenticated
local files in development. Money is integer kobo; balances come from
the append-only `ledger_entries` table.

## Database note

The initial migration was rewritten for the dispatch schema while the
product is pre-launch (it includes the `photo_uploaded` delivery-event
type). Existing local databases must be recreated before running
`poetry run alembic upgrade head`; do not upgrade an old local database
in place.

## Status

Live quotes, phone OTP auth, real delivery lifecycle with codes,
WebSocket live tracking with polling/REST fallback, and photo proof are
wired to the web app. Still later phases: Paystack/COD ledger,
notifications, ratings saving, share tracking, admin UI and rider
document upload. EXIF metadata is not stripped from photos yet.
