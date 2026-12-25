# AGENTS.md

Dispatch (package delivery) for Abuja (FCT) only. Backend: FastAPI.
Frontend: Next.js. RouteFlow carries parcels, not passengers — it is not
ride-hailing. Working name: `APP_NAME` (set in one config file and never
hardcoded in product copy paths that already read config).

## 0. Before writing code

If the repository already has code:

1. Read it. List the folders, routes, models and screens that exist.
2. Compare them with this file and write a short gap list: keep, change, remove, missing.
3. Wait for approval before deleting files, changing the database schema or swapping a library.
4. Change in place. Do not rebuild working parts.

## 1. Product

Borrow interaction patterns only (map-first booking, bottom sheet, live
tracking timeline, upfront price, one primary action). Never copy another
product's logo, name, icons, illustrations, colours or wording. RouteFlow's
chosen reference direction is deep teal / pale mint / cream with Instant and
Schedule delivery cards, vehicle-type selection, and rider Available
Requests.

**Version 1:** Abuja (FCT) only, instant + scheduled parcel delivery,
motorbike / car / van, English, card (Paystack) / transfer / cash on
delivery. Sender or receiver can pay.

**Not in version 1:** carrying passengers, pooling, surge pricing, deliveries
outside the FCT, prohibited items (cash, fuel, gas cylinders, weapons,
illegal items).

Roles: customer/shop, rider/courier, admin.

Every delivery has: pickup and drop-off (landmark-friendly), package type
and quantity, receiver name and phone, gate/estate instruction, vehicle
type, upfront price breakdown, pickup code, receiver code, photo proof of
pickup and delivery, and a receipt. The receiver code is shared only when
the parcel arrives; the rider must not hand over the parcel before it
matches.

## 2. Legal gate (do before public launch)

- Confirm current FCT requirements for dispatch/courier operators directly
  with the relevant authorities; do not assume ride-hailing rules apply.
- Confirm rider and vehicle requirements (licence class, vehicle papers,
  insurance, inspection) and store each as a rider document with an expiry
  date. A rider goes online only when approved and no document is expired.
- Follow the Nigeria Data Protection Act 2023: consent, privacy notice,
  limited retention, account deletion.

## 3. Stack

**Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async),
Alembic, PostgreSQL with PostGIS, Redis, a background worker (ARQ), pytest.

**Frontend:** Next.js App Router, TypeScript strict, Tailwind, Phosphor
icons (one set, one weight). Add data-fetching, state, validation, or map
libraries only when the phase that needs them starts.

**Services, each behind an interface with a fake for local development:**
SMS OTP (Termii), payments (Paystack), maps, routing and place search, file
storage (S3-compatible), push notifications.

Use the versions already in the lockfile. Ask before adding a dependency.

**Web limitation:** a browser cannot reliably send location while the screen
is off or the app is in the background. The customer/shop app is a PWA.
Before real riders use it, the rider app must be wrapped with Capacitor
(with a background location plugin) or built natively. A service worker for
offline PWA support is a planned step, not yet added.

**Prototype data:** clearly named mock data in `apps/web/src/lib/mock/`
with realistic Abuja examples still powers rider bookings and
recent-delivery lists — label it as examples wherever it shows. The
desktop dashboard (`/dashboard`) is real admin data only behind admin
sign-in; guests see sign-in, never example ops figures. The signed-in
customer wallet, rider earnings, and rider wallet are real
ledger/payment figures; guests see a sign-in prompt, never example
money. Booking prices come from `POST /v1/pricing/quotes` when the API
is running and fall back to labelled example prices when it is not.
Phone OTP auth is wired (customer and rider onboarding, pending-approval
state, rider document upload/approval, and existing-admin-only dashboard
sign-in; OTP never creates or promotes an admin and admin OTP requests
for other numbers answer generically with no SMS/code).
Delivery creation, rider accept, and pickup/receiver codes are wired end
to end, with authenticated WebSocket live tracking (status + rider
location; polling/REST fallback) and photo proof (customer parcel photo
optional; rider pickup + delivery photos are required gates). Paystack
card/transfer checkout, COD goods cash, the commission ledger, rider
wallet/remittance/payout requests, and cancel refunds are wired against
the Paystack API with mocked HTTP in tests; no live Paystack transaction
has been run yet (owner test keys still needed), and with no secret key
checkout fails plainly. Never fake a booking, a rider, a live marker, a
photo, or a payment when the API or Paystack is offline/unconfigured.
Rider documents upload through `POST /v1/couriers/documents` (multipart,
magic-byte checked, private storage; never a client-supplied path) and
are approved/rejected per document in the dashboard; replacing a
required document resets it to pending and forces an approved rider
offline until re-approved. Every uploaded image (delivery photos and
rider documents) is decoded and re-encoded server-side before storage
(Pillow): EXIF orientation applied, EXIF/GPS/ICC/text metadata stripped,
longest side capped at 2048px, 40MP decompression-bomb guard,
transparency kept as PNG and everything else JPEG, animated images keep
the first frame. PDFs pass through unchanged — PDF metadata stripping is
still a TODO; do not claim it. Abuse-prone routes are IP/user
rate-limited (Redis fixed window, per-instance in-process fallback
without Redis; 429 + `Retry-After`): OTP request 10/hour/IP, OTP verify
30/hour/IP, quotes 60/minute/IP, payment/remittance initialize
20/hour/user+IP, uploads 30/hour/user+IP, admin mutations
120/minute/user+IP, webhook flood cap 600/minute/IP. `TRUST_PROXY` makes
the first `X-Forwarded-For` entry the client IP and is only safe behind
a trusted proxy that overwrites that header. CORS origins come from
`CORS_ORIGINS` (localhost defaults in development; hosted staging and
production require explicit origins and reject `*`). Production boot refuses a
missing/short/placeholder `SECRET_KEY`, unset/wildcard/invalid
`CORS_ORIGINS`, or detectable default `DATABASE_URL` credentials, and
warns (log only) when Termii/Paystack/S3 are unset. Cancelled paid
deliveries with an unfinished refund sit in the dashboard Money
"Refunds waiting" queue; admin retry re-asks Paystack idempotently and
is audit-logged (still no refund outbox).
Codes are shown only to the customer who booked; the API never sends them
to the rider or to admin. Guests may browse and price a delivery;
requesting a rider requires sign-in. The default rates behind the quote
endpoint are placeholder examples, not real rates, until the owner saves
real rates in the dashboard Price rules view (effective rules flag
`is_default`; saving creates the `price_rules` row). Admin actions
(document/rider review, payout review, manual remittance, price change,
delivery cancel) write `audit_logs` rows. Overview money uses the
Africa/Lagos day: revenue is commission + service fees on deliveries
completed today, GMV is delivered totals, COD owed is negative rider
wallet balances. Do not present mock figures as real business stats.

## 4. Structure

```
apps/
  api/app/
    core/          config, security, db, redis
    models/        user, courier, delivery, pricing, payment, rating, safety
    modules/       auth, customers, couriers, deliveries, pricing,
                   payments, ratings, safety, admin
                   (each: router, schemas, service)
  web/src/
    app/           / (customer + rider PWA), /dashboard, /payment/callback
    features/      dispatch (DispatchApp, Dashboard)
    components/    Logo, AbujaMap
    lib/           money, api/ (quote/auth/delivery/live/payments/admin clients), mock/
```

Backend code calls the rider a `courier` for clarity; UI copy says rider.
The initial Alembic migration is the dispatch schema. The product is
pre-launch, so existing local databases must be recreated rather than
upgraded in place.

Routers validate and call services. Services hold business rules.
Repositories run queries. Components never call `fetch` directly.

## 5. Data model

`users`, `courier_profiles`, `courier_documents`, `courier_vehicles`,
`service_area`, `landmarks`, `price_rules`, `deliveries`, `delivery_events`,
`courier_locations`, `payments`, `ledger_entries`, `payouts`, `ratings`,
`incident_alerts`, `audit_logs`.

- IDs are UUIDs. Timestamps are stored in UTC and shown in Africa/Lagos.
- Money is an integer number of kobo. Never use floats.
- Balances come from `ledger_entries`, which is append-only. Cash on
  delivery collected by a rider is a ledger entry, never an edited balance.
- Latest rider positions live in Redis (GEO). Only delivery paths are saved
  to Postgres.

## 6. Delivery rules

```
requested -> assigned -> picked_up -> in_transit -> delivered
requested | assigned -> cancelled
requested -> expired
assigned | picked_up | in_transit -> failed (receiver unreachable, etc.)
```

- Only the delivery service changes status. Every change writes a
  `delivery_events` row. Invalid transitions return 409.
- Accepting is atomic (row lock or conditional update). Two riders can never
  win one delivery. A rider has at most one active delivery in v1.
- `POST` requests that create deliveries or payments require an
  `Idempotency-Key`.
- Pickup requires the pickup code and an uploaded pickup photo;
  completion requires the receiver code and an uploaded delivery photo.
  Client-supplied photo URLs are never trusted. Codes are shown only to
  the customer, compared in constant time, and wrong-code attempts are
  limited via Redis when it is available.
- Matching only notifies; an unaccepted request stays open for the matching
  window (default 15 minutes; scheduled deliveries open to riders 60
  minutes before pickup and expire after it), then lazily expires on read.
  A rider dropping a job before pickup releases it back to requested;
  customer cancel cancels. Idempotency keys are scoped per customer.

**Service area:** an FCT polygon in PostGIS. Pickup and drop-off must both
be inside it, checked on the server. Outside it, show: "We only operate
within Abuja (FCT)." Until ops seeds the authoritative boundary
(`scripts/seed_service_area.py`, `--confirm-production` in production),
the server checks a bundled **approximate** operational polygon
(`FCT_POLYGON` in `app/modules/pricing/calc.py`) by point-in-polygon —
never claim it is a survey/legal boundary.

**Matching:** search online, approved riders near pickup first, widening the
radius. Rank by pickup time, then rating and acceptance rate. Each request
stays open for a configurable window, then expires. All values configurable.

**Price:** upfront, by vehicle type:
`max(minimum, base + per_km * km) + service_fee`, rounded to the nearest
₦50, shown as a breakdown with no hidden charges. Rates are edited in
admin. Ask the owner for real rates; do not invent them. Who pays (sender
or receiver) and payment type (card, transfer, cash on delivery) are part
of the delivery, not an afterthought.

**Commission and COD:** commission is integer `COMMISSION_BPS` basis
points (default 2000 = 20% placeholder; owner has not set the final rate),
charged on the price estimate excluding the service fee (platform
revenue), rounded half up in kobo. Rider earning E = total T − commission
C, credited only on delivered. Card/transfer (sender pays in app;
receiver-pays is cash-only in v1) must be paid before riders can see or
accept the job. COD: rider collects fee T (receiver at door or sender at
pickup) plus optional goods cash G (`cod_amount_kobo`, separate from the
fee); settlement writes +E and −(T+G), net −(C+G) owed. Wallet balance is
the ledger sum: positive withdrawable, negative remit (Paystack checkout
or admin-recorded manual cash). Payouts are held on request and paid by
manual ops bank transfer after admin approval — no Paystack Transfers
yet. Block going online/listing/accepting when balance is below
−`COURIER_DEBT_LIMIT_KOBO` (default ₦20,000 placeholder), stating the
amount owed. Settlement and remittance/payout references are
deterministic and unique so webhook replay, verify + webhook, or double
complete never double-credits.

## 7. API

Prefix `/v1`. Errors use one shape: `{ "code": "", "message": "", "details": {} }`.

```
POST /auth/otp/request        POST /auth/otp/verify       POST /auth/refresh
GET  /places/search           POST /quotes
POST /deliveries              GET  /deliveries/{id}       POST /deliveries/{id}/cancel
GET  /deliveries/available    GET  /deliveries/mine/active
POST /deliveries/{id}/accept  POST /deliveries/{id}/arrive
POST /deliveries/{id}/pickup  POST /deliveries/{id}/in-transit
POST /deliveries/{id}/complete POST /deliveries/{id}/fail
POST /ratings/deliveries/{id} POST /safety/share-delivery
POST /couriers/documents      GET  /couriers/me/documents
PUT  /couriers/availability
GET  /couriers/earnings       POST /payments/initialize
GET  /payments/verify/{ref}   POST /payments/remittance/initialize
GET  /payments/wallet         GET  /payments/wallet/entries
POST /payments/payouts        GET  /payments/payouts
POST /payments/webhooks/paystack  (raw-body HMAC-SHA512, secret key)
POST /pricing/quotes          /admin/* overview, couriers (+approve/reject/
                              suspend/reinstate), document review, deliveries
                              (+detail/cancel), price rules (effective +
                              create-or-update), payments (list by status,
                              retry-refund), payouts (list/approve/reject),
                              remittances (manual cash by phone/ID), incidents
WS  /ws    delivery status, rider position
```

The WebSocket is authenticated. Clients reconnect with backoff, then refetch
the delivery, because the server is the source of truth. Publish events
through Redis so more than one API instance works.

## 8. Security and safety

- Phone OTP login. Rate limit by phone and IP (defaults in section 3;
  env-overridable, Redis-backed with per-instance fallback). Codes expire
  in 5 minutes, five attempts. Security headers on API responses
  (nosniff, frame DENY, no-referrer, no-store on auth/payment/admin,
  HSTS only in production with an https `PUBLIC_WEB_URL`).
- Short access tokens, rotating refresh tokens in httpOnly cookies.
- Check role and ownership on every request.
- Verify Paystack webhook signatures (HMAC-SHA512 over the raw body with
  the secret key; reject when no secret is configured) and verify each
  transaction server-side: success only on status success + exact amount
  + NGN + matching reference. No key means plain 503, never a fake
  checkout. Card details never touch RouteFlow (hosted checkout).
- Rider documents and proof photos are private files served by expiring
  signed links (S3) or the authenticated local file endpoint (owner/admin
  for documents; booking customer/assigned rider/admin for photos).
  Malformed/traversal keys are rejected before touching disk.
- Admin accounts come only from `scripts/create_admin.py`, or on
  shell-less hosts from `BOOTSTRAP_ADMIN_PHONE`/`BOOTSTRAP_ADMIN_NAME`
  on first boot (creates the admin only if no user has that number,
  never promotes an existing customer/courier, logs the number masked;
  remove the variables after first sign-in). Admin OTP sign-in works
  only for an existing active admin; other numbers get a generic
  response with no SMS and no usable code (no enumeration).
- Staging deploys to Render from `render.yaml` (see `DEPLOY.md`):
  free web/API/Postgres/Redis in Frankfurt, `ENVIRONMENT=staging`.
  Staging is test data only — OTP codes print to the API log without
  Termii keys, uploads on local disk vanish on redeploy without S3,
  free Postgres is deleted after 30+14 days. Web and API are
  different sites there, so staging needs `COOKIE_SAMESITE=none`
  (forces Secure) and explicit `CORS_ORIGINS`; hosted environments
  (staging/production) refuse to boot without explicit CORS.
  `DATABASE_URL` accepts hosted `postgres://`/`postgresql://` URLs
  (normalized to asyncpg, `sslmode` translated to `ssl`).
- Customers see rider photo, name, plate, vehicle and colour before pickup.
- Share-tracking links expire. Support contact is reachable from tracking.
- Never log OTPs, tokens, card data or ID numbers. Secrets come from the
  environment.

## 9. Design

The feel: warm, dependable, customer-friendly. Plain words, one obvious
action at a time, price always clear. The map is the interface during
booking and tracking; everything else is a sheet or a bar. Desktop is an
operations dashboard: action list first (late, unassigned, failed), map
second, detail panel third.

### Tokens

| Token | Value | Use |
|---|---|---|
| teal | `#006B74` | primary button, route line, active states |
| teal-deep | `#003F45` | headings on mint, sidebar, drop-off pin |
| mint | `#D7ECEC` | selected cards, highlights |
| mint-soft | `#EAF4F4` | page wash, soft panels |
| input | `#EEF3F3` | input fields, unselected cards |
| cream | `#FFF3D6` | in-progress, needs-attention |
| ink | `#12292C` | main text |
| muted | `#51666A` | secondary text (AA on white) |
| danger | `#C62828` | destructive actions, failed states |

- Font: Figtree. Sizes 13, 15, 17, 22, 28. Weights 400, 600, 700. Tabular
  figures for prices, codes and times.
- Spacing: multiples of 4. Screen padding 20 on mobile.
- Radius: sheet 28 (top only), cards 24, buttons and inputs 14, avatars round.
- One soft shadow for things floating over the map; cards use a lighter one.
- Icons: Phosphor, one weight. No emoji as UI icons.
- Logo A everywhere: an R formed by a route ending in a location pin, mint
  parcel in the counter (`components/Logo.tsx`, colour/white/tile variants).
- Touch targets at least 48px. Primary button is full width, 56px.
- Motion: purposeful and spring-like — sheet morph between stages while the
  map persists, route-line draw, gliding rider marker, price count-up,
  timeline fill, success check draw. 200-500ms, transform/opacity only.
  Respect reduced motion. No gradients (except the onboarding photo scrim),
  glows, glass effects, blobs, or sparkle icons.

### Customer screens

1. **Onboarding:** Abuja hero photo, Logo A, "Send a parcel across Abuja in
   a few taps", Get Started, Sign in, page dots.
2. **Home:** greeting, cream delivery-in-progress card, Instant Delivery
   (mint) and Schedule Delivery cards, recent deliveries with Send again,
   bottom nav (Home, Deliveries, Wallet, Account).
3. **Booking step 1 of 3:** map, "Where should we pick it up?", "Where is it
   going?", landmark chips (Banex, Berger, Area 1, Jabi, estate gates),
   vehicle type bike/car/van with prices. Schedule adds day/time slots.
4. **Step 2, parcel details:** what are you sending, prohibited-items note,
   quantity stepper, who pays (Me/Receiver large cards), payment type large
   rows, receiver name/phone, gate instruction with helper text, parcel photo.
5. **Step 3, check and book:** summary, pickup/delivery photo tiles, price
   breakdown, "No hidden charges", Request rider with total.
6. **Finding rider:** radar pulse on the map, honest status, cancel.
7. **Rider assigned / live tracking:** plate number large, rider name,
   rating, call/message, pickup code, receiver code explained, ETA as a
   range, timeline Accepted → Picked up → On the way → Delivered, share
   tracking, get help.
8. **Delivered:** success check, proof photos, receipt breakdown, star
   rating, Send another parcel, report a problem.

### Rider screens

1. **Available Requests:** category, recipient, pickup, drop-off, distance,
   pay, cash to collect, Reject / Accept. Online toggle.
2. **Active job:** one big action at a time (arrived → pickup code → deliver
   → receiver code → complete), call, navigate, problem button.
3. **Earnings, Bookings, Profile** (documents, bank account, support).

### Desktop dashboard

Admin sign-in gate, then sidebar: Overview KPI cards + needs-attention
list, Deliveries (status filter, search by ID/receiver/phone/address/
rider, detail panel with timeline/photos/cancel-with-reason), Riders
(filter/search, document view/approve/reject, approve/reject/suspend/
reinstate), Money (payout review after manual bank transfer, refunds waiting with
retry, manual cash remittance, COD owed), Price rules (naira forms, placeholder-default
badge), Incidents (honest empty state). No mock jobs/riders/wallet
figures, no admin create-delivery drawer, no fake fleet map.
Needs-attention reasons in plain words ("No rider yet · waiting 12 min").

### Every screen needs

Loading, empty, error, offline and permission-denied states. Design for
360px width, weak networks and low-end Android first. Status is never shown
by colour alone. Inline form errors say what to fix, next to the field.

## 10. No generated-looking output

**Interface**
- No gradients (onboarding photo scrim excepted), glows, glass effects,
  blobs, sparkle icons or emoji.
- No grid of identical feature cards, no tiny all-caps labels above
  headings, no fake stats or testimonials. Prototype figures are labelled
  as example data in code and, where a user could mistake them for real
  money, in the UI.
- No placeholder text such as "Lorem ipsum" or "John Doe". Use realistic
  Abuja data in seeds and mock data only.

**Copy**
- Short, plain, customer-friendly: "Where is it going?", "Who will pay?",
  "See price", "Musa is 6-9 mins away".
- No slogans such as "seamless", "elevate", "unlock" or "your journey,
  reimagined".
- Errors say what happened and what to do next.

**Code and repository**
- Comments explain why, never what. No banner comments or commented-out code.
- No mentions of AI tools in code, comments, commit messages or co-author lines.
- No unused files, speculative abstractions or auto-written extra documentation.
- Commits are small and plain: `add dispatch booking flow`.

## 11. Build order

Finish and test each phase before the next.

| Phase | Build | Done when |
|---|---|---|
| 1 | Design system, Logo A, PWA manifest/icons, customer + rider UI, desktop dashboard, mock data | Flow taps through end to end; lint, type-check and build pass |
| 2 | Wire UI to dispatch API, real quote rates, FCT boundary | Quote and delivery creation tested; outside-FCT rejected |
| 3 | OTP auth, roles, shop/rider onboarding, admin approval | Unapproved rider cannot go online |
| 4 | Matching, delivery lifecycle, codes | Two browsers complete a cash delivery |
| 5 | WebSocket tracking, photo proof | Live marker + required pickup/proof photos |
| 6 | Paystack, COD ledger, commission, payouts | Replayed webhook does not double credit (mocked Paystack; live test keys pending) |
| 7 | Admin dashboard (real data), rider document upload/approval, price-rule editing | Admin approves documents + rider; rider goes online; quote reflects saved rate (stub tests; live E2E pending owner run) |
| 8 | Launch hardening: EXIF stripping, IP/user rate limits, CORS + production boot refusals, FCT polygon + seed, refund retry | Stub/fake tests pass; live Redis/PostGIS/production boot still owner-verified |
| 9 | Ratings, share tracking, notifications (SMS/WhatsApp/push) | Alerts appear in admin |
| 10 | Service worker/offline, rider app wrapper, monitoring | Location updates with screen off |

## 12. Working rules

- State a short plan before each task. Change only what the task needs.
- Required tests: price math, state transitions, concurrent accept, webhook
  replay, permissions, FCT boundary, code verification.
- Before saying a task is done, run `ruff`, `mypy`, `pytest` for API changes
  and `npm run lint`, `npm run type-check`, `npm run build` for web changes.
  Report what failed or was not run.
- Ask when a business rule is missing. Do not guess prices, commissions or
  legal requirements. Prototype prices in mock data are examples only.
