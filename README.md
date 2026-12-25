# RouteFlow Abuja

Dispatch (package delivery) for Abuja (FCT) only — for businesses, shops, and
customers who need a parcel moved across the city reliably. Built with a
FastAPI backend and a Next.js frontend.

RouteFlow is **not** ride-hailing. It carries parcels, not passengers:
instant and scheduled delivery by motorbike, car, or van, with live tracking,
a receiver code, photo proof of delivery, and cash-on-delivery records for
shops.

## What works today (phase 1)

The web app is a customer-friendly PWA prototype with example data, built to
the approved design:

- **Customer flow** (`/`): onboarding with Abuja hero, home with Instant and
  Schedule delivery cards, 3-step booking (route + vehicle → parcel details →
  price summary), finding rider, rider assigned, live tracking with receiver
  code, delivered screen with proof, receipt, and rating.
- **Rider mode** (switch on the home screen): Available Requests with
  Accept/Reject, active job with pickup and receiver codes, earnings,
  bookings, and profile.
- **Desktop dashboard** (`/dashboard`): jobs queue with needs-attention
  filters, live Abuja map, job detail timeline, create-delivery drawer with
  live pricing, riders list, and Wallet & COD view.

Prices, riders, and jobs in the UI are prototype examples
(`apps/web/src/lib/mock/dispatch.ts`). No backend calls are made yet and the
map is a stylized SVG. The FastAPI backend in `apps/api` has been renamed to
dispatch (deliveries, couriers, customers, quotes) but is not wired to the UI
yet. There is no service worker yet.

The initial Alembic migration was rewritten for the dispatch schema while
the product is pre-launch. Existing local databases must be recreated before
running `alembic upgrade head`; do not upgrade an old local database in place.

## Stack

- **Backend**: Python 3.12+, FastAPI, SQLAlchemy 2 (async), PostgreSQL with
  PostGIS, Redis, ARQ
- **Frontend**: Next.js 14 App Router, TypeScript, Tailwind CSS, Phosphor icons
- **Services**: Termii (SMS OTP), Paystack (payments), maps and routing provider,
  S3-compatible storage

## Structure

```
apps/
  api/
    app/
      core/       # config, security, db, redis
      models/     # user, courier, delivery, pricing, payment, rating, safety
      modules/    # auth, customers, couriers, deliveries, pricing,
                  # payments, ratings, safety, admin
    migrations/   # Alembic; initial migration is the dispatch schema
  web/
    src/
      app/            # / customer+rider PWA, /dashboard
      features/dispatch/  # DispatchApp (customer/rider), Dashboard
      components/     # Logo (Logo A), AbujaMap
      lib/            # money (kobo), mock prototype data
    public/       # manifest, PWA icons, Abuja hero image
```

## Run the web app

```bash
npm install          # from the repo root (workspaces)
npm run dev:web      # http://localhost:3000
```

Then open `/` for the customer/rider PWA and `/dashboard` for the desktop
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

## Product rules (v1)

- Abuja (FCT) only. Pickup and drop-off must both be inside the FCT;
  landmark addresses are first-class (Banex, Berger, Area 1, estate gates).
- Roles: customer/shop, rider/courier, admin.
- Vehicles: motorbike, car, van. Instant and scheduled delivery.
- Upfront price with a clear breakdown and no hidden charges. The sender or
  the receiver can pay, by card (Paystack), transfer, or cash on delivery.
- Every delivery has a pickup code, a receiver code, and photo proof.
  The receiver code is shared only when the parcel arrives.
- Money is stored as integer kobo. Balances come from an append-only ledger.
- Prohibited items (cash, fuel, gas cylinders, weapons, illegal items) are
  refused in the booking flow and must be refused by the API too.

## Design system

Deep teal `#006B74`, pale mint `#D7ECEC`, soft grey-mint inputs `#EEF3F3`,
cream `#FFF3D6` for in-progress/needs-attention, white surfaces, Figtree,
tabular numbers for prices and times. Logo A: an R formed by a route ending
in a location pin, with a mint parcel in the counter
(`apps/web/src/components/Logo.tsx`). Touch targets at least 48px, primary
buttons 56px, bottom sheet on mobile, side panel and dashboard on desktop.
Motion is purposeful (sheet morph, route draw, gliding rider, price count-up,
timeline fill) and respects `prefers-reduced-motion`.

## Next phase

Wire the UI to the backend: real quote rates set by the owner, phone OTP
auth, courier matching and availability, Paystack payments and COD ledger,
WebSocket live tracking, photo proof upload, and a service worker for offline
PWA support. Rider background location will need a Capacitor/native wrapper
before real riders rely on it.

## Legal

- Confirm current FCT requirements for dispatch/courier operators and rider
  documents (licence, vehicle papers, insurance) before public launch; store
  each document with an expiry date.
- Nigeria Data Protection Act 2023: consent, privacy notice, limited
  retention, account deletion.

## License

Private - RouteFlow Abuja Technologies
