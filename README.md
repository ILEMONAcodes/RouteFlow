<p align="center">
  <img src="apps/web/public/icon-512.svg" alt="RouteFlow logo" width="96" />
</p>

<h1 align="center">RouteFlow Abuja</h1>

<p align="center">
  Dispatch (package delivery) for Abuja (FCT) — for businesses, shops, and
  customers who need a parcel moved across the city reliably.
</p>


RouteFlow carries parcels, not passengers. It is **not** ride-hailing.
Instant and scheduled delivery by motorbike, car, or van, with an upfront
price, live tracking, a pickup code, a receiver code, photo proof of
delivery, and cash-on-delivery records for shops.

## Status

| Part | State |
|---|---|
| Customer PWA, rider mode, desktop dashboard | Built, with example data |
| Backend (FastAPI) | Renamed to dispatch: deliveries, couriers, customers, quotes |
| Frontend ↔ backend wiring | Booking + dashboard pricing call the live quote API, with labelled example-price fallback when it is offline |
| Auth | Phone OTP sign-in wired for customers/shops and riders, with onboarding and admin approval state; guests can browse and get prices, sign-in is required to request a rider |
| Payments, live tracking | Planned (Paystack, WebSocket) |
| Service worker / offline PWA | Planned |

Riders and jobs in the UI are still prototype examples
(`apps/web/src/lib/mock/dispatch.ts`), not live operations. Prices come from
`POST /v1/pricing/quotes` when the backend is running; when it is not, the
booking flow falls back to clearly labelled example prices. The rates behind
the quote endpoint are placeholder examples matching the prototype — the
owner must set real rates in the `price_rules` table before launch. Quote
distance is estimated road distance (straight line scaled by a road factor)
until a routing provider is wired in, and the FCT check uses an approximate
bounding box until the PostGIS service-area polygon is seeded. The map is a
stylized SVG until a maps provider is wired in.

Sign-in uses a 6-digit SMS code (5-minute expiry, 5 tries, resend cooldown
and an hourly cap per number). Nigerian numbers are accepted as `0803…`,
`234…`, or `+234…`. The access token is kept in memory in the browser; the
refresh token is an httpOnly cookie, rotated on refresh and revoked
server-side when Redis is available (without Redis, a rotated or
logged-out refresh token stays valid until it expires — run Redis in
production). In development with no `TERMII_API_KEY`, the code is printed
to the API console so sign-in can be tested; in production with no Termii
key, requesting a code fails instead of printing it. Real SMS needs
`TERMII_API_KEY` and an approved `TERMII_SENDER_ID`. Rider document photo
upload is not built yet: riders complete licence/vehicle details, see the
documents that will be required, and stay in a pending-approval state —
the API refuses to let an unapproved rider go online. Admin accounts
cannot self-register; create one with the operator script (admin sign-in
arrives with the admin dashboard phase, so for now admin is API/seed only):

```bash
cd apps/api
python -m scripts.create_admin --phone 08035550142 --name "Ops Lead"
```

## What the app does

- **Customer flow** (`/`): onboarding, home with Instant and Schedule
  delivery cards, 3-step booking (route + vehicle → parcel details → price
  summary), finding rider, rider assigned, live tracking with receiver
  code, delivered screen with proof, receipt, and rating.
- **Rider mode** (switch on the home screen): Available Requests with
  Accept/Reject, active job with pickup and receiver codes, earnings,
  bookings, and profile.
- **Desktop dashboard** (`/dashboard`): jobs queue with needs-attention
  filters, live Abuja map, job detail timeline, create-delivery drawer with
  live pricing, riders list, and Wallet & COD view.

Every delivery has landmark-friendly pickup and drop-off, package type and
quantity, receiver name and phone, a gate/estate instruction, vehicle type,
an upfront price breakdown, a pickup code, a receiver code, and photo proof.
The receiver code is shared only when the parcel arrives.

## Stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async),
  Alembic, PostgreSQL with PostGIS, Redis, ARQ
- **Frontend:** Next.js 14 App Router, TypeScript, Tailwind CSS, Phosphor icons
- **Services (planned, behind interfaces):** Termii SMS OTP, Paystack
  payments, maps/routing provider, S3-compatible storage

## Structure

```
RouteFlow/
  apps/
    api/                  FastAPI backend
      app/
        core/             config, security, db, redis
        models/           user, courier, delivery, pricing, payment, rating, safety
        modules/          auth, customers, couriers, deliveries, pricing,
                          payments, ratings, safety, admin
      migrations/         Alembic — initial migration is the dispatch schema
    web/                  Next.js frontend
      src/
        app/              / customer + rider PWA, /dashboard
        features/dispatch/  DispatchApp (customer/rider), Dashboard
        components/       Logo, AbujaMap
        lib/              money (kobo), api (quote + auth clients), mock prototype data
      public/             manifest, PWA icons, Abuja hero image
  docker-compose.yml
  AGENTS.md               product, design, and engineering rules
```

Backend code calls the rider a `courier` for clarity; the UI says rider.

## Run the web app

```bash
npm install          # from the repo root (workspaces)
npm run dev:web      # http://localhost:3000
```

For live prices and sign-in, also run the backend (see Docker below) and,
if it is not on `http://localhost:8000`, copy `apps/web/.env.local.example`
to `apps/web/.env.local` and set `NEXT_PUBLIC_API_URL`. Without the
backend, the app still works as a guest with labelled example prices, and
sign-in shows a plain offline message. In development the OTP code appears
in the API console log.

Open `/` for the customer/rider PWA and `/dashboard` for the desktop
dispatch dashboard. On a phone-sized screen the PWA fills the screen; on
desktop it shows in a phone frame beside a short intro.

Checks:

```bash
cd apps/web
npm run lint
npm run type-check
npm run build
```

## Run everything with Docker

```bash
cp .env.example .env   # edit with your keys; at minimum SECRET_KEY
docker-compose up --build
```

- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API docs: http://localhost:8000/docs

Backend local development:

```bash
cd apps/api
poetry install
cp ../../.env.example .env
poetry run uvicorn app.main:app --reload
poetry run alembic upgrade head
```

> The initial Alembic migration was rewritten for the dispatch schema while
> the product is pre-launch. Existing local databases must be recreated
> before running `alembic upgrade head`; do not upgrade an old local
> database in place.

## API

Prefix `/v1`. Main route groups:

```
POST /v1/auth/otp/request        POST /v1/auth/otp/verify
POST /v1/pricing/quotes
POST /v1/deliveries              GET  /v1/deliveries/{id}
POST /v1/deliveries/{id}/accept  POST /v1/deliveries/{id}/arrive
POST /v1/deliveries/{id}/pickup  POST /v1/deliveries/{id}/in-transit
POST /v1/deliveries/{id}/complete POST /v1/deliveries/{id}/cancel
/v1/customers   /v1/couriers   /v1/payments   /v1/ratings
/v1/safety      /v1/admin/*
```

Delivery lifecycle:

```
requested -> assigned -> picked_up -> in_transit -> delivered
```

with `cancelled`, `expired`, and `failed` as the other endings. Accepting a
delivery is atomic, so two riders can never win the same job.

## Product rules (v1)

- Abuja (FCT) only. Pickup and drop-off must both be inside the FCT;
  landmark addresses are first-class (Banex, Berger, Area 1, estate gates).
- Roles: customer/shop, rider/courier, admin.
- Vehicles: motorbike, car, van. Instant and scheduled delivery.
- Upfront price with a clear breakdown and no hidden charges. The sender or
  the receiver can pay, by card (Paystack), transfer, or cash on delivery.
- Money is stored as integer kobo. Balances come from an append-only ledger.
- Prohibited items (cash, fuel, gas cylinders, weapons, illegal items) are
  refused in the booking flow and must be refused by the API too.
- Not in v1: carrying passengers, pooling, surge pricing, deliveries
  outside the FCT.

## Design

Deep teal `#006B74`, pale mint `#D7ECEC`, soft grey-mint inputs `#EEF3F3`,
cream `#FFF3D6` for in-progress and needs-attention, white surfaces, Figtree,
tabular numbers for prices and times. The logo is an R formed by a route
ending in a location pin, with a mint parcel in the counter
(`apps/web/src/components/Logo.tsx`). Touch targets are at least 48px,
primary buttons 56px, bottom sheet on mobile, side panel and dashboard on
desktop. Motion is purposeful (sheet morph, route draw, gliding rider,
price count-up, timeline fill) and respects `prefers-reduced-motion`.
Plain, customer-friendly copy throughout: "Where is it going?",
"Who will pay?", "See price".

## Roadmap

1. ✅ Dispatch PWA, rider mode, desktop dashboard (example data)
2. ✅ Repo cleanup and backend rename to dispatch
3. 🚧 Wire the UI to the backend: quote API wired with offline fallback; still to do — real quote rates set by the owner, seeded FCT polygon, delivery creation
4. ✅ Phone OTP auth, shop/rider onboarding, admin approval state (document photo upload and admin dashboard still to come)
5. Matching, delivery lifecycle, codes, photo proof, WebSocket tracking
6. Paystack payments, cash-on-delivery ledger, commission, payouts
7. Ratings, share tracking, notifications, admin tools
8. Service worker/offline support; rider app wrapper for background location

A browser cannot reliably send location while the screen is off, so before
real riders rely on it, the rider app needs a Capacitor/native wrapper with
background location.

## Before public launch

- Confirm current FCT requirements for dispatch/courier operators and rider
  documents (licence, vehicle papers, insurance) with the relevant
  authorities; store each document with an expiry date. A rider goes online
  only when approved and no document is expired.
- Nigeria Data Protection Act 2023: consent, privacy notice, limited
  retention, account deletion.

## License

Private — RouteFlow Abuja Technologies
