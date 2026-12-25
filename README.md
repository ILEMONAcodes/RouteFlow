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
| Customer PWA, rider mode, desktop dashboard | Customer + rider flows wired to the API; desktop dashboard is real admin data (overview, deliveries, riders/documents, money, price rules, incidents) behind admin sign-in |
| Backend (FastAPI) | Dispatch modules: deliveries, couriers, customers, quotes, auth |
| Frontend ↔ backend wiring | Live quotes, phone OTP auth, real delivery creation / rider accept / pickup + receiver codes, WebSocket live tracking + photo proof, with polling fallback |
| Auth | Phone OTP sign-in wired for customers/shops, riders, and existing admins (admin OTP never creates/promotes an account); guests can browse and get prices, sign-in is required to request a rider |
| Photo proof, live location | Wired: rider pickup + delivery photos are required gates; live rider marker over WebSocket with REST/polling fallback |
| Payments | Wired: Paystack card/transfer checkout + verify/webhook, COD goods cash, commission ledger, rider wallet/remittance/payout requests, refunds on cancel. Needs owner Paystack test keys to exercise live; dashboard Money view shows real payouts/COD owed |
| Service worker / offline PWA | Planned |

Signed-in customers book real deliveries and approved online riders accept
real jobs. Status and rider-location updates stream over an authenticated
WebSocket (`/v1/ws`); a safety poll runs every 5 seconds when the socket is
down and relaxes to 20 seconds while it is connected, and the rider screen
still polls available requests (the socket carries only the rider's own
active job). Rider location is shared only with that delivery's customer,
only while the delivery is active, and stops when it ends. A browser
cannot send location with the screen off, so riders must keep the app open
and online while delivering until the native wrapper exists. Pickup and receiver codes are only
ever shown to the customer who booked — the API never sends them to the
rider, who must ask for them in person. An unaccepted instant request
stays open for the matching window (15 minutes by default), then expires;
scheduled deliveries open to riders 60 minutes before pickup. The desktop
dashboard (`/dashboard`) is real admin data only — guests see an admin
sign-in, never example ops figures. Rider bookings/recent-delivery lists
in the PWA are still labelled prototype examples
(`apps/web/src/lib/mock/dispatch.ts`); the customer wallet, rider
earnings, and rider wallet are real ledger/payment figures for signed-in
users (guests see a sign-in prompt, never example money).
Prices come from
`POST /v1/pricing/quotes` when the backend is running; when it is not, the
booking flow falls back to clearly labelled example prices. The rates behind
the quote endpoint are placeholder examples matching the prototype until
the owner sets real rates in the dashboard **Price rules** view (bike/car/
van base, per-km, service fee, minimum; placeholder defaults are badged
as such). Saving creates the database rule and new quotes use it
immediately. Quote
distance is estimated road distance (straight line scaled by a road factor)
until a routing provider is wired in, and the FCT check uses a bundled
approximate FCT polygon (point-in-polygon on the server) until ops seeds
the authoritative boundary into PostGIS — see "Before public launch".
The map is a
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
`TERMII_API_KEY` and an approved `TERMII_SENDER_ID`.

Riders upload six required documents (operating permit, courier ID,
riding licence, vehicle insurance, vehicle inspection, profile photo;
JPEG/PNG/WebP/PDF, max 10MB, expiry date required for the dated papers)
during onboarding or from the rider Profile tab. Files are private
(server-generated storage keys, signed S3 URLs in production,
authenticated local endpoint in development; owner rider or admin only).
Replacing a required document resets it to waiting-for-review and takes
an approved rider offline until it is re-approved. The API refuses to
let a rider go online unless the account is approved and every required
document is approved and unexpired.

Admin accounts cannot self-register. Create one with the operator
script, then sign in at `/dashboard` with that phone number:

```bash
cd apps/api
python -m scripts.create_admin --phone 08035550142 --name "Ops Lead"
```

Admin OTP is existing-admin only: requesting a code for a missing,
customer, rider, or inactive number returns the same generic response
but sends no SMS and creates no usable code, so admin numbers cannot be
discovered through the sign-in form. OTP can never create or promote an
admin.

## What the app does

- **Customer flow** (`/`): onboarding, home with Instant and Schedule
  delivery cards, 3-step booking (route + vehicle → parcel details →
  price summary), optional parcel photo (uploads after booking; a photo
  failure never blocks the delivery), real delivery creation,
  finding-rider and live tracking screens (real rider marker when the
  rider is sharing location, an honest "waiting" note when not),
  pickup/receiver codes, delivered receipt with the real pickup and
  delivery photos. Rating saving and share tracking are not wired yet
  and say so in the UI.
- **Rider mode** (switch on the home screen): approved online riders poll
  real Available Requests (Accept is atomic; Reject just hides the request
  on that phone), share GPS while online (socket first, REST fallback),
  then arrive → pickup photo → pickup code → on my way → delivery photo
  → receiver code. Both photos are required: the API refuses pickup
  without a pickup photo and completion without a delivery photo.
  Dropping a job before pickup releases it to other riders. Guest and
  unapproved riders see labelled example requests and bookings; a
  signed-in rider's Earnings tab is the real wallet (earnings after
  commission, cash owed, remit online, payout requests), and the Profile
  tab is where documents are uploaded/replaced and approval status is
  refreshed.
- **Admin dashboard** (`/dashboard`): real-data overview (Africa/Lagos
  day; revenue = commission + service fees on deliveries completed
  today, GMV = delivered totals, COD owed = negative rider wallet
  balances), needs-attention list, delivery search/filter/detail with
  timeline and photos (pickup/receiver codes are never shown to admin),
  cancel with reason for requested/assigned jobs, rider approval with
  per-document view/approve/reject, suspend/reinstate, payout review
  (mark paid only after ops sends the manual bank transfer), manual cash
  remittance by rider phone/ID, price-rule editing, and incidents with
  an honest empty state. Admin actions are audit-logged. There is no
  admin create-delivery drawer and no live fleet map.

Every delivery has landmark-friendly pickup and drop-off, package type and
quantity, receiver name and phone, a gate/estate instruction, vehicle type,
an upfront price breakdown, a pickup code, a receiver code, and pickup +
delivery photo proof. The receiver code is shared only when the parcel
arrives. Photos are private: stored under random keys (never public
URLs), served by short-lived signed links from S3 in production or an
authenticated endpoint for local development storage, and only to the
customer who booked, the assigned rider, or an admin; rider documents
only to the owner rider or an admin. Client-supplied photo/document
paths are never trusted. Every uploaded image (parcel/pickup/proof photos
and rider documents, including the profile photo) is decoded and
re-encoded on the server before storage: EXIF orientation is applied to
the pixels, all metadata (EXIF/GPS/ICC/PNG text) is stripped, the longest
side is capped at 2048px, transparency is kept as PNG and everything else
becomes JPEG. Animated images keep only the first frame. PDFs pass
through unchanged — PDF metadata stripping is still a TODO, so do not
claim it.

## Stack

- **Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async),
  Alembic, PostgreSQL with PostGIS, Redis, ARQ
- **Frontend:** Next.js 14 App Router, TypeScript, Tailwind CSS, Phosphor icons
- **Services (behind interfaces):** Termii SMS OTP, Paystack checkout
  (card/bank transfer, refunds, remittance), S3-compatible photo
  storage (local disk in development); planned: maps/routing provider

## Structure

```
RouteFlow/
  apps/
    api/                  FastAPI backend
      app/
        core/             config, security, db, redis, events, storage,
                          images (EXIF strip), rate_limit
        models/           user, courier, delivery, pricing, payment, rating, safety
        modules/          auth, customers, couriers, deliveries, pricing,
                          live (WebSocket + location), files (local photos),
                          payments, ratings, safety, admin
      migrations/         Alembic — initial migration is the dispatch schema
    web/                  Next.js frontend
      src/
        app/              / customer + rider PWA, /dashboard,
                          /payment/callback (Paystack return + verify)
        features/dispatch/  DispatchApp (customer/rider), Dashboard
        components/       Logo, AbujaMap
        lib/              money (kobo), api (quote/auth/delivery/live/payments clients), mock prototype data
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
> the product is pre-launch (it now also includes the `photo_uploaded`
> delivery-event type, `deliveries.cod_amount_kobo`, the payments table
> shape for checkout attempts/remittances/refunds, a unique ledger-entry
> reference, and the `payouts` table). Existing local databases must be
> recreated before running `alembic upgrade head`; do not upgrade an old
> local database in place.

## Money model (payments, COD, commission, wallet)

All money is integer **kobo**. Balances come from an append-only ledger
(`ledger_entries`); corrections are reversal entries, never edits. For a
delivery: **T** = total (price estimate + service fee), **C** =
commission, **E = T − C** = rider earning, **G** = `cod_amount_kobo`,
the optional goods cash the rider collects for the sender/shop (separate
from the delivery fee, never merged into the price).

Commission is `COMMISSION_BPS` basis points (default `2000` = 20%, a
**placeholder — the owner has not set the final rate**), charged on the
price estimate **excluding** the service fee; the service fee is platform
revenue. Integer math, rounded half up to the nearest kobo.

| Case | What happens | Ledger on delivered |
|---|---|---|
| Card / transfer (sender pays in app) | Paystack collects **T** before riders can see or accept the job. Unpaid card jobs are hidden from Available Requests and cannot be accepted. | Rider `+E` (`delivery_earning`). Platform keeps C + service fee. No cash entries. |
| Cash on delivery, receiver pays | Rider collects **T + G** in cash at the door. | Rider `+E` and `−(T+G)` (`cash_collected`); net `−(C+G)` = exactly what the rider owes platform/shop. |
| Cash on delivery, sender pays | Rider collects fee **T** in cash at pickup and goods **G** from the receiver. | Same entries; net `−(C+G)`. |
| Remittance (rider owes) | Rider pays online via Paystack (`POST /v1/payments/remittance/initialize`) or cash at the office recorded by admin (`POST /v1/admin/remittances`). | `+amount` (`remittance` / `manual_remittance`), idempotent per reference. |
| Payout (platform owes rider) | Rider requests payout with bank details; amount is held immediately. Ops sends a manual bank transfer, then admin approves (`POST /v1/admin/payouts/{id}/approve`); reject returns the hold. No Paystack Transfers API yet. | `−amount` (`payout_hold`); reject adds `+amount` (`payout_reversal`). Approve moves no money in the ledger (hold already debited). |
| Refund | Customer cancels a **paid** card/transfer delivery before pickup: Paystack refund is requested, payment becomes `refund_pending`, webhook `refund.processed`/`refund.failed` settles the status. If the refund call fails, it stays `refund_pending` with an ops note and the cancel still succeeds. Unpaid attempts are abandoned with no refund call. Cancel after pickup stays refused. | No earning was credited before delivered, so normally no ledger entry. |

Wallet balance = sum of a rider's ledger entries. Positive = RouteFlow
owes the rider (withdrawable). Negative = rider owes (remit). A rider
whose balance is below `−COURIER_DEBT_LIMIT_KOBO` (default ₦20,000,
placeholder) cannot go online, list, or accept jobs; the error states
the amount owed. Earnings are credited **only on delivered**, never at
payment success, and settlement is idempotent: replayed webhooks,
verify + webhook both firing, or a double complete cannot double-credit
(deterministic ledger references + unique constraint). Payment success
requires Paystack `status=success` **and** exact amount, NGN currency,
and matching reference, checked server-side on both verify and webhook.
Webhooks are HMAC-SHA512 over the **raw body** with the secret key;
with no secret configured the webhook is rejected, never accepted.
With no `PAYSTACK_SECRET_KEY`, checkout/remittance return a plain 503
("Card payment is not ready yet. Choose cash on delivery for now.") and
no fake checkout or payment row is created. Delivery responses expose
`payment_status`: `unpaid | processing | paid | refund_pending |
refunded | failed | cod_due | cod_settled`.

### Test Paystack locally (test mode)

No live Paystack transaction has been run by the agent — there are no
keys in the repo. To test with your own **test** keys:

1. In the Paystack dashboard (test mode), copy the test secret/public
   keys into `.env` only (`PAYSTACK_SECRET_KEY=sk_test_…`,
   `PAYSTACK_PUBLIC_KEY=pk_test_…`). Never paste keys into chat or
   commit them. Keep `PUBLIC_WEB_URL=http://localhost:3000` locally.
2. Recreate the local database (schema changed, see Docker note above),
   then start the stack.
3. As a customer, book a sender-pays **card** delivery and add an email
   for the receipt if asked. You are redirected to Paystack checkout.
   Pay with Paystack's test card `4084 0840 8408 4081`, any future
   expiry, CVV `408` (PIN `0000` / OTP `123456` if asked; check
   Paystack's test-card docs if it declines).
4. Paystack returns you to `/payment/callback`, which verifies
   server-side and shows "Payment received"; the delivery then appears
   in the rider's Available Requests (it is hidden until paid). Complete
   the delivery and check the rider Earnings tab: earning = total −
   commission, credited only after delivery.
5. Also try: abandon checkout (tracking shows "Payment not completed"
   with Pay now / Cancel; riders never see it), cancel a paid delivery
   before pickup (refund pending), a COD booking with "Cash to collect
   for the shop" (rider wallet then owes commission + goods cash),
   Remit now from the rider wallet, and a payout request approved via
   the admin API after a manual transfer.
6. **Webhooks locally** need a public URL: expose the API with a tunnel
   (for example `ngrok http 8000`) and set the test webhook URL in the
   Paystack dashboard to `https://<tunnel>/v1/payments/webhooks/paystack`.
   Without a tunnel, the callback verify in step 4 covers the basic
   local flow; refund/remittance completion then also relies on verify
   or the tunnel webhook, so set the webhook up before production.

Ops process: riders remit COD cash online or at the office (admin
records manual remittances by rider phone/ID with a receipt reference in
the dashboard Money view); payout requests are checked against the
ledger, paid by manual bank transfer, then marked paid in the dashboard
(reject returns the hold with a note). Dashboard money figures are the
real ledger/payout figures.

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
2. Approve that rider. The real flow is: rider uploads all six documents
   (onboarding or Profile tab), admin reviews each document and approves
   the rider in `/dashboard` (see "Admin dashboard local test" below).
   For a quick local shortcut only, this dev script skips document
   review (refuses to run in production):

   ```bash
   cd apps/api
   python -m scripts.dev_approve_courier --phone 08035550142
   ```

   With Docker, run it inside the API container instead:
   `docker-compose exec api python -m scripts.dev_approve_courier --phone 08035550142`
3. Back in the rider browser, refresh and tap **Go online** and allow
   location. Keep this tab open and in front — the browser stops sending
   location when the screen is off or the tab is backgrounded for long.
   To fake a moving rider on desktop, use Chrome DevTools → Sensors →
   Geolocation override and change the coordinates; use Abuja coordinates
   (for example 9.070, 7.465 for Wuse) or the server will reject them as
   outside the FCT. You should see “No requests right now” and a “Live”
   note.
4. **Customer browser**: sign in with the other phone number, book an
   instant delivery (for example Wuse Market → Gwarimpa Estate gate, bike),
   optionally add a parcel photo in step 2. For the simplest local test
   choose **Receiver pays → Cash on delivery** (no Paystack keys needed),
   optionally add "Cash to collect for the shop", and tap **Request
   rider**. The finding screen is live — no fake rider. (Sender-pays
   card/transfer needs Paystack test keys — see Money model above; an
   unpaid card delivery will not appear for the rider.)
5. The request appears in the rider browser within a few seconds. Tap
   **Accept**. The customer screen shows “Live”, the rider name/plate,
   the pickup + receiver codes, and the rider marker once location
   arrives (change the DevTools geolocation to watch it glide). The
   rider never sees the codes in the app.
6. Rider: **I have arrived**, **Take pickup photo** (any JPEG/PNG/WebP;
   on desktop this opens a file picker), then enter the pickup code from
   the customer screen — Confirm stays disabled until the photo is
   saved — then **I am on my way**. The customer timeline updates live;
   stop the API's WebSocket path or go offline in DevTools to watch the
   “Reconnecting…” state and polling fallback.
7. Rider: **Take delivery photo**, collect the cash shown on the job
   (fee + any shop cash) **before** asking for the receiver code, enter
   the receiver code from the customer screen, and tap **Complete
   delivery**. The customer sees the delivered receipt with the server
   total, payment status, cash collected, and both real photos. The
   rider Earnings tab now shows the earning and, for COD, the amount
   owed (commission + shop cash) with a Remit now button.

Things worth trying: wrong codes (attempts are limited when Redis is
running), rider dropping the job before pickup (it returns to available
requests), customer cancelling while finding a rider, and booking with the
API stopped (plain error with retry, never a fake booking).

## Admin dashboard local test (documents → approval → price change)

No schema change was needed for the admin/document phase (document rows
store the private storage key in the existing `file_path` column), so an
existing database on the current initial migration does not need
recreating for this phase.

1. Start the stack (Docker above, or Postgres + Redis + API + web).
2. Create the admin (once), using a phone number that is not already a
   customer/rider account:

   ```bash
   cd apps/api
   python -m scripts.create_admin --phone 08035550142 --name "Ops Lead"
   # Docker: docker-compose exec api python -m scripts.create_admin --phone 08035550142 --name "Ops Lead"
   ```

3. Open http://localhost:3000/dashboard, enter the admin phone number,
   and enter the OTP code from the API console in development
   (`docker-compose logs -f api`). A customer/rider number gets the same
   "if this belongs to an admin account" message but no code is sent.
4. In another browser/private window, open http://localhost:3000, choose
   "I am a rider", sign in with a different number, finish rider details,
   then upload all six documents (photo or PDF; add expiry dates where
   asked). Each one shows "Waiting for review".
5. Back in the dashboard, open **Riders → Pending**, select the rider,
   **View** each document, and **Approve** it (or reject with a reason
   and watch the rider see that reason after Refresh in the Profile
   tab). When all six are approved, **Approve rider** becomes available.
6. In the rider browser, open the Profile tab, tap **Refresh** (status
   becomes approved/ready), then **Go online** and allow location.
7. In the dashboard **Price rules** view, change the bike base price and
   save. Book a new customer delivery (or re-open the booking price
   step): the quote uses the new rate. Until you save, the badge says
   "Placeholder example" — those are not final business rates.
8. Optional money check: complete a COD delivery, then in **Money**
   record a cash remittance by the rider's phone number with a receipt
   reference and watch COD owed fall. Payouts appear there after a rider
   requests one from Earnings; only mark paid after sending the bank
   transfer yourself.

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
POST /v1/deliveries/{id}/photos  (multipart: kind=parcel|pickup|proof)
WS   /v1/ws                      (auth first message, then subscribe/location)
POST /v1/couriers/location       (REST fallback for rider location)
GET  /v1/files/{key}             (local-dev photos/documents; S3 uses signed URLs)
POST /v1/couriers/documents      (multipart rider document upload)
GET  /v1/couriers/me/documents   (own document statuses)
POST /v1/payments/initialize     GET  /v1/payments/verify/{reference}
POST /v1/payments/remittance/initialize
GET  /v1/payments/wallet         GET  /v1/payments/wallet/entries
POST /v1/payments/payouts        GET  /v1/payments/payouts
POST /v1/payments/webhooks/paystack  (raw-body HMAC-SHA512 signature)
GET  /v1/couriers/earnings       (real ledger totals)
GET  /v1/admin/overview          (Lagos-day KPIs, needs-attention counts)
GET  /v1/admin/couriers          GET  /v1/admin/couriers/{id}
POST /v1/admin/couriers/{id}/approve|reject|suspend|reinstate
PUT  /v1/admin/couriers/documents/{id}  (approve/reject, reason on reject)
GET  /v1/admin/deliveries        GET  /v1/admin/deliveries/{id}
POST /v1/admin/deliveries/{id}/cancel   (requested/assigned, with reason)
GET  /v1/admin/payouts           POST /v1/admin/payouts/{id}/approve|reject
POST /v1/admin/remittances       (manual cash remittance by phone/ID)
GET  /v1/admin/price-rules       PUT  /v1/admin/price-rules/{vehicle_type}
GET  /v1/admin/incidents
/v1/customers   /v1/ratings      /v1/safety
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
- Upfront price with a clear breakdown and no hidden charges. The sender
  can pay by card (Paystack), transfer, or cash; the receiver pays cash on
  delivery in v1 (no receiver account/payment link yet).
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

1. ✅ Dispatch PWA, rider mode, desktop dashboard
2. ✅ Repo cleanup and backend rename to dispatch
3. 🚧 Wire the UI to the backend: quote API wired with offline fallback; still to do — real quote rates set by the owner, authoritative FCT polygon seeded by ops
4. ✅ Phone OTP auth, shop/rider onboarding, admin approval state
5. ✅ Real delivery creation, rider accept, pickup/receiver codes
6. ✅ WebSocket live tracking + photo proof (polling/REST fallback)
7. ✅ Paystack payments, cash-on-delivery ledger, commission, payouts
   (manual ops payout; live test needs owner Paystack test keys)
8. ✅ Admin dashboard (real data) + rider document upload/approval,
   price-rule editing, audit-logged admin actions
9. ✅ Launch hardening: EXIF stripping, IP/user rate limits, explicit CORS
   + production boot refusals, approximate FCT polygon + seed script,
   admin refund retry
10. Ratings, share tracking, notifications (including rider approval and
    receiver-code messages)
11. Service worker/offline support; rider app wrapper for background location

A browser cannot reliably send location while the screen is off, so before
real riders rely on it, the rider app needs a Capacitor/native wrapper with
background location.

## Deploy (staging)

One-click staging on Render, no local Docker: create a Render account,
**New → Blueprint**, connect this repo, fill the prompted variables.
[`render.yaml`](render.yaml) creates the web app, API, Postgres, and
Redis on free plans in Frankfurt; [`DEPLOY.md`](DEPLOY.md) has the
variable table, first sign-in steps (OTP codes are read from the API
logs in staging — no SMS yet), a test checklist, and troubleshooting.

Staging is a test deployment, not production: free services sleep
after ~15 minutes idle, the free Postgres is deleted after 30 days
(+14 grace), uploads on local disk vanish on redeploy until S3/R2 is
configured, and anyone with API log access can read OTP codes. The
first admin is created from `BOOTSTRAP_ADMIN_PHONE`/`BOOTSTRAP_ADMIN_NAME`
on first boot (free tier has no shell); delete those variables after
the first dashboard sign-in.

## Before public launch

### Configuration that must be set (API `.env` / deployment secrets)

| Variable | Production requirement |
|---|---|
| `ENVIRONMENT` | `production` |
| `SECRET_KEY` | Unique random value, at least 32 characters. Missing, short, or placeholder/example values refuse to boot. |
| `CORS_ORIGINS` | Comma-separated explicit web origins, e.g. `https://app.example.com`. Unset or `*` refuses to boot (credentialed requests are allowed, so wildcards are never accepted). Development defaults to `http://localhost:3000` + `http://127.0.0.1:3000`. |
| `DATABASE_URL` | Real credentials. Detectable default/example passwords (including the `.env.example` ones) refuse to boot. |
| `PUBLIC_WEB_URL` | Public https origin of the web app; Paystack returns browsers to `PUBLIC_WEB_URL/payment/callback`. Must match an origin in `CORS_ORIGINS`. |
| `NEXT_PUBLIC_API_URL` (web app) | Public https origin of the API. Pairing: web origin = `PUBLIC_WEB_URL` = a `CORS_ORIGINS` entry; API origin = `NEXT_PUBLIC_API_URL`. |
| `REDIS_URL` | Required in production for rate limits across instances, live events, refresh-token revocation, and code attempt limits. Without Redis, rate limiting degrades to per-instance counters. |
| `TERMII_API_KEY` / `TERMII_SENDER_ID` | Real SMS. Missing key only warns at boot; OTP requests then fail plainly (codes are never printed in production). |
| `PAYSTACK_SECRET_KEY` | Card/transfer checkout, remittance, refunds, webhook verification. Missing key only warns at boot; checkout fails plainly and COD still works. |
| `S3_ACCESS_KEY` + `S3_SECRET_KEY` (+ `S3_BUCKET`/`S3_REGION`, `S3_ENDPOINT` if S3-compatible) | **Private** bucket for photos/documents. Missing keys only warn at boot; uploads are then refused in production rather than written to local disk. |
| `TRUST_PROXY` | Leave `false` unless the API sits behind a trusted reverse proxy that overwrites `X-Forwarded-For`. When `true`, the first forwarded entry is the client IP for rate limits — enabling it with no proxy lets clients spoof that header and dodge IP limits. TLS/HSTS termination is the proxy's job (the API sends HSTS only in production with an https `PUBLIC_WEB_URL`). |

Secrets live only in `.env` or the deployment secret store — never in
chat, commits, or logs. The API never logs secret values; boot refusals
name the setting, not its value.

### Rate limits (defaults, overridable by env)

Fixed-window counters in Redis, keyed by client IP (plus user where
noted), returning `429` with `Retry-After` and "Too many requests. Wait a
bit and try again.": OTP request 10/hour/IP (`RATE_LIMIT_OTP_REQUEST_PER_HOUR`,
on top of the per-phone caps), OTP verify 30/hour/IP, quotes 60/minute/IP,
payment + remittance initialize 20/hour/user+IP, photo/document upload
30/hour/user+IP, admin mutations 120/minute/user+IP. The Paystack webhook
is signature-verified and only flood-capped at 600/minute/IP.

### Service area

The bundled FCT polygon (`apps/api/app/modules/pricing/calc.py`) is an
**approximate operational boundary, not a survey boundary**. Before
launch, ops must replace it with the authoritative FCT polygon: update
`FCT_POLYGON` (or the database row) and seed PostGIS with
`cd apps/api && python -m scripts.seed_service_area`
(`--confirm-production` required in production; idempotent — one active
`FCT` row). Until a row is seeded, the same bundled polygon is checked in
code. Outside either way: "We only operate within Abuja (FCT)."

### Uploads, refunds, and remaining checks

- Uploaded images are re-encoded server-side (EXIF/GPS/ICC/text stripped,
  orientation applied, 2048px cap, 40MP decompression-bomb guard);
  PDFs are stored unchanged, so PDF metadata stripping remains a TODO.
- A cancelled paid delivery whose Paystack refund did not finish appears
  in the dashboard **Money → Refunds waiting** with a Retry button
  (`POST /v1/admin/payments/{id}/retry-refund`, audit-logged, safe to
  repeat). There is still no refund outbox; the retry queue is the
  recovery path.
- Confirm current FCT requirements for dispatch/courier operators and
  rider documents (licence, vehicle papers, insurance) with the relevant
  authorities; store each document with an expiry date. A rider goes
  online only when approved and no document is expired.
- Nigeria Data Protection Act 2023: consent, privacy notice, limited
  retention, account deletion.
- Set real price rates (dashboard Price rules), commission
  (`COMMISSION_BPS`), and the COD debt limit — current values are
  placeholders. Run the live checks that stub tests cannot: two-browser
  delivery, real Postgres/PostGIS + Redis, device GPS/camera, Paystack
  test transaction + webhook, admin document approval.

## License

Private — RouteFlow Abuja Technologies
