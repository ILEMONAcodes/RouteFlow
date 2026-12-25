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
| Customer PWA, rider mode, desktop dashboard | Customer + rider flows wired to the API; desktop dashboard still example data |
| Backend (FastAPI) | Dispatch modules: deliveries, couriers, customers, quotes, auth |
| Frontend ↔ backend wiring | Live quotes, phone OTP auth, and real delivery creation / rider accept / pickup + receiver codes, with 5-second polling (WebSocket tracking is next) |
| Auth | Phone OTP sign-in wired for customers/shops and riders, with onboarding and admin approval state; guests can browse and get prices, sign-in is required to request a rider |
| Payments, photo proof, live location | Planned (Paystack/COD ledger, photo upload, WebSocket) |
| Service worker / offline PWA | Planned |

Signed-in customers book real deliveries and approved online riders accept
real jobs; the customer screen polls the delivery every 5 seconds and the
rider screen polls available requests. Pickup and receiver codes are only
ever shown to the customer who booked — the API never sends them to the
rider, who must ask for them in person. An unaccepted instant request
stays open for the matching window (15 minutes by default), then expires;
scheduled deliveries open to riders 60 minutes before pickup. The desktop
dashboard, rider earnings/bookings, wallet, and recent-delivery lists are
still labelled prototype examples (`apps/web/src/lib/mock/dispatch.ts`).
Prices come from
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
  summary), real delivery creation, finding-rider and tracking screens that
  poll the API, pickup/receiver codes, delivered receipt. Rating saving and
  photo proof are not wired yet and say so in the UI.
- **Rider mode** (switch on the home screen): approved online riders poll
  real Available Requests (Accept is atomic; Reject just hides the request
  on that phone), then arrive → pickup code → on my way → receiver code.
  Dropping a job before pickup releases it to other riders. Guest and
  unapproved riders see labelled example requests; earnings and bookings
  are still examples.
- **Desktop dashboard** (`/dashboard`): example jobs queue with
  needs-attention filters, Abuja map, job detail timeline, create-delivery
  drawer with live pricing, riders list, and Wallet & COD view. Dashboard
  jobs are not wired to the API yet.

Every delivery has landmark-friendly pickup and drop-off, package type and
quantity, receiver name and phone, a gate/estate instruction, vehicle type,
an upfront price breakdown, a pickup code, and a receiver code. Photo proof
joins in the next phase. The receiver code is shared only when the parcel
arrives.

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
        lib/              money (kobo), api (quote + auth + delivery clients), mock prototype data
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

## Test a real delivery locally (two browsers)

You need the full stack running (Docker above, or Postgres + Redis + API +
web). The database must be on the current initial migration; if your local
database predates it, recreate it first (`docker-compose down -v`, then
`docker-compose up --build`). Use two different phone numbers — one account
cannot be both customer and rider. In development the OTP code prints in
the API console (`docker-compose logs -f api`).

1. **Rider browser** (or a private window): open http://localhost:3000,
   choose “I am a rider”, sign in with the rider phone number, and finish
   licence/vehicle onboarding. The account will say it is waiting for
   approval.
2. Approve that rider for local testing only (refuses to run in
   production; production approval stays with the admin API until the
   admin dashboard and document upload exist):

   ```bash
   cd apps/api
   python -m scripts.dev_approve_courier --phone 08035550142
   ```

   With Docker, run it inside the API container instead:
   `docker-compose exec api python -m scripts.dev_approve_courier --phone 08035550142`
3. Back in the rider browser, refresh and tap **Go online** (allow
   location, or it will refuse). You should see “No requests right now”.
4. **Customer browser**: sign in with the other phone number, book an
   instant delivery (for example Wuse Market → Gwarimpa Estate gate, bike),
   and tap **Request rider**. The finding screen is live — no fake rider.
5. The request appears in the rider browser within a few seconds. Tap
   **Accept**. The customer screen now shows the rider name/plate and the
   pickup + receiver codes. The rider never sees the codes in the app.
6. Rider: **I have arrived**, then enter the pickup code from the customer
   screen, then **I am on my way**. Customer timeline updates by polling.
7. Rider: enter the receiver code from the customer screen and tap
   **Complete delivery**. The customer sees the delivered receipt with the
   server total.

Things worth trying: wrong codes (attempts are limited when Redis is
running), rider dropping the job before pickup (it returns to available
requests), customer cancelling while finding a rider, and booking with the
API stopped (plain error with retry, never a fake booking).

## API

Prefix `/v1`. Main route groups:

```
POST /v1/auth/otp/request        POST /v1/auth/otp/verify
POST /v1/pricing/quotes
POST /v1/deliveries              GET  /v1/deliveries/{id}
GET  /v1/deliveries/available    GET  /v1/deliveries/mine/active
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
3. 🚧 Wire the UI to the backend: quote API wired with offline fallback; still to do — real quote rates set by the owner, seeded FCT polygon
4. ✅ Phone OTP auth, shop/rider onboarding, admin approval state (document photo upload and admin dashboard still to come)
5. 🚧 Real delivery creation, rider accept, pickup/receiver codes, polling tracking; still to do — photo proof, WebSocket live location, notifications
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
