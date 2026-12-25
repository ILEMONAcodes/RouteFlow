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
  core/     config, security, db, redis
  models/   user, courier, delivery, pricing, payment, rating, safety, audit
  modules/  auth, customers, couriers, deliveries, pricing, payments,
            ratings, safety, admin (router, schemas, service each)
migrations/ Alembic migrations
```

Routes are under `/v1`: `/auth`, `/customers`, `/couriers`, `/deliveries`,
`/pricing/quotes`, `/payments`, `/ratings`, `/safety`, `/admin`.

Delivery lifecycle:
`requested -> assigned -> picked_up -> in_transit -> delivered`, plus
`cancelled`, `expired`, and `failed`. Pickup requires the pickup code;
completion requires the receiver code. Money is integer kobo; balances come
from the append-only `ledger_entries` table.

## Database note

The initial migration was rewritten for the dispatch schema while the
product is pre-launch. Existing local databases must be recreated before
running `poetry run alembic upgrade head`; do not upgrade an old local
database in place.

## Status

Scaffold only: the web UI still uses mock data and makes no backend calls.
OTP delivery, Paystack, matching notifications, photo upload, and WebSocket
tracking are later phases.
