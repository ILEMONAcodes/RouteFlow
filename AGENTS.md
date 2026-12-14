# AGENTS.md

Ride-hailing for Abuja (FCT) only. Backend: FastAPI. Frontend: Next.js.
Working name: `APP_NAME` (set in one config file and never hardcoded).

## 0. Before writing code

If the repository already has code:

1. Read it. List the folders, routes, models and screens that exist.
2. Compare them with this file and write a short gap list: keep, change, remove, missing.
3. Wait for approval before deleting files, changing the database schema or swapping a library.
4. Change in place. Do not rebuild working parts.

If the repository is empty, follow section 11 in order.

## 1. Product

| Borrowed idea | From | Our rule |
|---|---|---|
| Map-first booking, short flow, clear price per category | Bolt | Home screen is the map and one "Where to?" field |
| Upfront fare, trip PIN, share trip, two-way ratings | Uber | Trip cannot start without the rider's PIN |
| Rider offers a price, drivers accept or counter | inDrive | Optional "Offer your fare" mode |

Borrow interaction patterns only. Never copy their logos, names, icons, illustrations, colors or wording.

**Version 1:** cars only, FCT only, cash and Paystack, English.
**Not in version 1:** motorcycles, tricycles, delivery, pooling, scheduled rides, surge pricing.

Roles: rider, driver, admin.

## 2. Legal gate (do before public launch)

- The FCT requires e-hailing operators to be licensed through the Directorate of Road Traffic Services (DRTS-FCT). Confirm current requirements with DRTS directly.
- Confirm driver and vehicle requirements (hackney permit, e-hailing plate, license class, insurance, inspection) and store each as a driver document with an expiry date.
- Follow the Nigeria Data Protection Act 2023: consent, privacy notice, limited retention, account deletion.

## 3. Stack

**Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, PostgreSQL with PostGIS, Redis, a background worker (ARQ), pytest.

**Frontend:** Next.js App Router, TypeScript strict, Tailwind, TanStack Query, Zustand (UI state only), Zod, MapLibre GL or Google Maps behind one `MapProvider` interface.

**Services, each behind an interface with a fake for local development:** SMS OTP (Termii), payments (Paystack), maps, routing and place search, file storage (S3-compatible), push notifications.

Use the versions already in the lockfile. Ask before adding a dependency.

**Web limitation:** a browser cannot reliably send location while the screen is off or the app is in the background. The rider app can be a PWA. Before real drivers use it, the driver app must be wrapped with Capacitor (with a background location plugin) or built natively.

## 4. Structure

```
apps/
  api/app/
    core/          config, security, db, redis
    modules/       auth, riders, drivers, pricing, trips, offers,
                   matching, payments, ratings, safety, admin
                   (each: router, schemas, service, repository, models)
    workers/
  web/src/
    app/(rider)/   app/(driver)/   app/(admin)/
    features/      booking, trip, wallet, onboarding
    components/ui/
    lib/           api client, socket, map, money, config
```

Routers validate and call services. Services hold business rules. Repositories run queries. Components never call `fetch` directly.

## 5. Data model

`users`, `driver_profiles`, `driver_documents`, `vehicles`, `service_area`, `landmarks`, `fare_rules`, `trips`, `trip_events`, `offers`, `driver_locations`, `payments`, `ledger_entries`, `ratings`, `sos_alerts`, `audit_logs`.

- IDs are UUIDs. Timestamps are stored in UTC and shown in Africa/Lagos.
- Money is an integer number of kobo. Never use floats.
- Balances come from `ledger_entries`, which is append-only.
- Latest driver positions live in Redis (GEO). Only trip paths are saved to Postgres.

## 6. Trip rules

```
requested -> offered -> accepted -> arrived -> in_progress -> completed
requested | offered | accepted | arrived -> cancelled
requested | offered -> expired
```

- Only the trip service changes status. Every change writes a `trip_events` row.
- Invalid transitions return 409.
- Accepting is atomic (row lock or conditional update). Two drivers can never win one trip.
- A driver has at most one active trip. So does a rider.
- `POST` requests that create trips or payments require an `Idempotency-Key`.

**Service area:** an FCT polygon in PostGIS. Pickup and drop-off must both be inside it, checked on the server. Outside it, show: "We only operate within Abuja (FCT)."

**Matching:** search online, approved drivers within 3 km, then 5 km, then 8 km. Rank by pickup time, then rating and acceptance rate. Each request stays open 20 seconds. Expire the trip after 3 minutes. All values are configurable.

**Fare:** `max(minimum, base + per_km * km + per_min * minutes) + booking_fee`, rounded to the nearest ₦50. Rates are edited in admin. Ask the owner for real rates; do not invent them.

**Offer your fare:** the rider enters a price no lower than a set percentage of the estimate. Drivers accept or counter once. The rider picks one. Offers expire after 30 seconds.

**Commission:** configurable percentage. Card trips credit the driver minus commission. Cash trips debit the commission from the driver wallet. Block new requests when debt passes the limit.

## 7. API

Prefix `/v1`. Errors use one shape: `{ "code": "", "message": "", "details": {} }`.

```
POST /auth/otp/request        POST /auth/otp/verify       POST /auth/refresh
GET  /places/search           POST /quotes
POST /trips                   GET  /trips/{id}            POST /trips/{id}/cancel
POST /trips/{id}/accept       POST /trips/{id}/arrive     POST /trips/{id}/start
POST /trips/{id}/complete     POST /trips/{id}/offers     POST /offers/{id}/accept
POST /trips/{id}/rating       POST /trips/{id}/sos        POST /trips/{id}/share
POST /drivers/documents       PUT  /drivers/availability
GET  /drivers/earnings        POST /payments/initialize   POST /webhooks/paystack
/admin/*   drivers, documents, trips, fares, payouts, alerts
WS  /ws    trip status, offers, driver position
```

The WebSocket is authenticated. Clients reconnect with backoff, then refetch the trip, because the server is the source of truth. Publish events through Redis so more than one API instance works.

## 8. Security and safety

- Phone OTP login. Rate limit by phone and IP. Codes expire in 5 minutes, five attempts.
- Short access tokens, rotating refresh tokens in httpOnly cookies.
- Check role and ownership on every request.
- Verify Paystack webhook signatures and verify each transaction server-side.
- Driver documents are private files served by expiring links.
- A driver goes online only when approved and no document is expired.
- Riders see driver photo, name, plate, car and color before boarding.
- SOS calls 112, alerts admin and records the location. Share-trip links expire.
- Never log OTPs, tokens, card data or ID numbers. Secrets come from the environment.

## 9. Design

The feel: a dependable city utility. The map is the interface; everything else is a sheet or a bar.

### Tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| surface | `#FFFFFF` | `#000000` | sheets, pages |
| raised | `#F2F3F5` | `#17191C` | inputs, selected rows |
| text | `#000000` | `#FFFFFF` | main text |
| muted | `#5C6168` | `#A2A8B0` | secondary text |
| accent | `#1D4ED8` | `#3B6FF0` | primary button, route line |
| danger | `#C62828` | `#E5484D` | SOS, destructive actions |

- Font: Figtree. Sizes 13, 15, 17, 22, 28. Weights 400, 600, 700. Tabular figures for prices and times.
- Spacing: multiples of 4. Screen padding 16.
- Radius: sheet 16 (top only), buttons and inputs 10, avatars round.
- One shadow, used only on things floating over the map.
- Icons: one set (Phosphor), one weight.
- Touch targets at least 48px. Primary button is full width, 56px, fixed at the bottom.
- Motion: only sheet movement, the moving car and the request countdown. Respect reduced motion.

### Rider screens

1. **Home:** full map, nearby cars, "Where to?" field, saved places, recent trips.
2. **Search:** pickup and destination, results with area names, "Set on map". Support landmarks, since many Abuja trips are described that way (for example Banex, Berger, Area 1).
3. **Choose ride:** route on map; rows showing car type, pickup time and price; payment method; button reads "Request Economy".
4. **Finding driver:** cancel button and, in offer mode, a list of driver offers.
5. **Driver coming:** plate number is the largest text. Driver, car, PIN, call, share, cancel.
6. **On trip:** destination, arrival time, share, SOS.
7. **Receipt:** fare breakdown, rating, report a problem.

### Driver screens

1. **Home:** map, large Go online button, today's earnings.
2. **Request:** full sheet with fare, pickup distance, destination area, countdown, Accept, Decline, counter.
3. **Trip:** one button at a time (Arrived, Start trip with PIN, End trip), Navigate opens Google Maps.
4. **Earnings and wallet.** 5. **Documents** with status and expiry.

### Admin

Plain, dense tables. Document review, live trips, fare rules, payouts, SOS queue.

### Every screen needs

Loading, empty, error, offline and permission-denied states. Design for 360px width, weak networks and low-end Android first.

## 10. No generated-looking output

**Interface**
- No gradients, glows, glass effects, blobs, sparkle icons or emoji.
- No grid of identical feature cards, no tiny all-caps labels above headings, no fake stats or testimonials.
- No placeholder text such as "Lorem ipsum" or "John Doe". Use realistic Abuja data in seeds only.

**Copy**
- Short and literal: "Request ride", "Driver is 4 min away".
- No slogans such as "seamless", "elevate", "unlock" or "your journey, reimagined".
- Errors say what happened and what to do next.

**Code and repository**
- Comments explain why, never what. No banner comments or commented-out code.
- No mentions of AI tools in code, comments, commit messages or co-author lines.
- No unused files, speculative abstractions or auto-written extra documentation.
- Commits are small and plain: `add trip cancel rules`.

## 11. Build order

Finish and test each phase before the next.

| Phase | Build | Done when |
|---|---|---|
| 1 | Setup, Docker Compose, config, database, design tokens | App and API start with one command |
| 2 | OTP auth, roles | Rider and driver can sign in |
| 3 | Driver onboarding, admin approval | Unapproved driver cannot go online |
| 4 | Map, place search, FCT boundary, quotes | Trips outside FCT are rejected |
| 5 | Trip lifecycle, matching, WebSocket | Two browsers complete a cash trip |
| 6 | Offer your fare | Rider picks a countered price |
| 7 | Paystack, ledger, commission | Replayed webhook does not double credit |
| 8 | Ratings, SOS, share trip, admin | Alerts appear in admin |
| 9 | Driver app wrapper, push, monitoring | Location updates with screen off |

## 12. Working rules

- State a short plan before each task. Change only what the task needs.
- Required tests: fare math, state transitions, concurrent accept, webhook replay, permissions, FCT boundary.
- Before saying a task is done, run `ruff`, `mypy`, `pytest`, `eslint`, `tsc` and the web build. Report what failed or was not run.
- Ask when a business rule is missing. Do not guess prices, commissions or legal requirements.