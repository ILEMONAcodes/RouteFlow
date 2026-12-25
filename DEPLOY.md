# Deploy RouteFlow staging on Render

No local Docker. You create a free Render account, point it at this
repo, fill in a few variables, and Render builds everything from
[`render.yaml`](render.yaml): the web app, the API, a Postgres
database, and Redis.

This is a **test deployment**, not production. Read
[Free-tier limits](#free-tier-limits-read-this) before putting any
real customer, rider, or money near it.

## 1. Create the Blueprint

1. Go to [render.com](https://render.com) and sign up with GitHub
   (use the account that owns `ILEMONAcodes/RouteFlow`).
2. In the Render dashboard: **New → Blueprint**.
3. Connect the `ILEMONAcodes/RouteFlow` repository and select the
   `main` branch. Render reads `render.yaml` and shows four things it
   will create:
   - `routeflow-web` — the customer/rider app + admin dashboard
   - `routeflow-api` — the FastAPI backend
   - `routeflow-db` — Postgres
   - `routeflow-redis` — Redis (Key Value)
4. Render prompts for the variables marked `sync: false`. Fill them
   from the table below, then **Apply** / **Deploy Blueprint**.

Expected URLs (service name + `.onrender.com`):

- Web: `https://routeflow-web.onrender.com`
- API: `https://routeflow-api.onrender.com`

**If a name is already taken**, Render adds a suffix, e.g.
`routeflow-web-a1b2.onrender.com`. Then every URL variable below must
use your **actual** URLs from the dashboard. If you only notice after
the first deploy, fix the variables (service → **Environment**) and
redeploy — for the web service use **Manual Deploy → Clear build
cache & deploy**, because `NEXT_PUBLIC_API_URL` is baked into the web
build.

## 2. Variables to fill in

On `routeflow-web`:

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | `https://routeflow-api.onrender.com` — bare API origin, **no `/v1` suffix** (the web code appends `/v1/...` itself), no trailing slash |

On `routeflow-api`:

| Variable | Value |
|---|---|
| `CORS_ORIGINS` | `https://routeflow-web.onrender.com` — web origin only, no trailing slash. The API refuses to boot in staging without it |
| `PUBLIC_WEB_URL` | `https://routeflow-web.onrender.com` — same web origin |
| `BOOTSTRAP_ADMIN_PHONE` | Your Nigerian number, e.g. `08035550142`. Creates your admin account on first boot (free tier has no shell). Use a number you will **not** also use as customer/rider — an existing customer/rider account is never promoted |
| `BOOTSTRAP_ADMIN_NAME` | Your name, e.g. `Solomon` |
| `TERMII_API_KEY` | Leave blank for now. OTP codes print to the API Logs instead |
| `PAYSTACK_SECRET_KEY` / `PAYSTACK_PUBLIC_KEY` | Leave blank for now, or paste Paystack **test** keys (`sk_test_...` / `pk_test_...`). Never paste keys into chat or commits — only into Render |
| `S3_*` (5 variables) | Leave blank for now. Photos/documents use local disk until you set these |

Everything else (database/Redis URLs, `SECRET_KEY`, `ENVIRONMENT`,
cookie and proxy settings, FCT polygon seed) is set by the Blueprint.

## 3. First deploy and sign-in

1. Wait for all four services to show **Live**. First builds take a
   few minutes. The API runs database migrations on start
   (`alembic upgrade head`).
2. Open `https://routeflow-web.onrender.com`. If it is slow the first
   time (up to about a minute), that is the free service waking up.
3. Sign in as a customer with any Nigerian number. No SMS is sent in
   staging: open `routeflow-api` → **Logs** in Render and find the
   line `[DEV] OTP for +234...: 123456`. Enter that code.
   **Anyone with access to those logs can sign in as any number** —
   another reason this is test data only.
4. Sign in as admin: open `https://routeflow-web.onrender.com/dashboard`,
   enter the `BOOTSTRAP_ADMIN_PHONE` number, and read its OTP from the
   API Logs the same way.
5. Once admin sign-in works, **delete `BOOTSTRAP_ADMIN_PHONE` and
   `BOOTSTRAP_ADMIN_NAME`** from `routeflow-api` → Environment. The
   admin account stays; the bootstrap door closes.

Use different numbers for customer, rider, and admin (three browser
profiles or private windows help).

## 4. Test checklist

- [ ] Quote: Wuse → Gwarimpa by bike shows a live price (placeholder
      rates until you set real ones in Dashboard → Price rules)
- [ ] Book a cash-on-delivery delivery as customer
- [ ] Rider: sign up with a second number, upload the six documents
      (any clear photo/PDF for testing, expiry dates in the future)
- [ ] Admin: Dashboard → Riders → approve each document → Approve rider
- [ ] Rider goes online, sees the request, accepts
- [ ] Customer sees live tracking; rider keeps the app open
- [ ] Pickup: rider enters the customer's pickup code + pickup photo
- [ ] Delivery: receiver code + proof photo → Delivered
- [ ] Wallet/earnings show the commission split; COD amount owed
      shows for the rider; record a manual remittance in
      Dashboard → Money
- [ ] Refresh the page while signed in — you stay signed in
      (this proves the cross-site cookie settings)

When you are ready for card payments, add Paystack **test** keys to
`routeflow-api` Environment, redeploy the API, and register this
webhook URL in the Paystack dashboard (Settings → API Keys &
Webhooks):

```
https://routeflow-api.onrender.com/v1/payments/webhooks/paystack
```

Test card: `4084 0840 8408 4081`, any future expiry, CVV `408`
(PIN `0000`, OTP `123456` if asked).

## Free-tier limits (read this)

- **Sleep:** free web services sleep after ~15 minutes without
  traffic. The next visitor waits about a minute. Both web and API
  sleep, so the first quote/sign-in after a quiet period is slow.
- **Hours:** 750 free instance hours per month, shared across your
  whole Render account. Two always-awake services would use that up;
  sleeping is what keeps staging free.
- **Database expiry:** the free Postgres (1 GB) **expires 30 days
  after creation**, with a 14-day grace period to upgrade, then it is
  deleted with all data. Do not store anything you need to keep.
  Note the creation date; if staging is still useful near day 30,
  upgrade the database or redeploy fresh and re-run the checklist.
- **Redis:** free Key Value is 25 MB, in-memory only. Restarts clear
  OTPs, rate-limit counters, and live-event plumbing. Harmless for
  testing.
- **Uploads:** without S3/R2 keys, photos and rider documents sit on
  the API service's local disk and are **lost on every restart or
  redeploy** (the database rows remain, the files do not). Expect
  broken document/photo previews after a redeploy until you configure
  a private S3/R2 bucket.
- **OTP in logs:** without Termii keys, sign-in codes are printed to
  the API Logs. Test numbers and test data only.
- **Region:** Frankfurt is Render's closest region to Nigeria, so
  requests are slower than a Lagos-hosted server would be. Fine for
  testing; keep it in mind for production hosting choices.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Browser console shows CORS errors; quotes fall back to example prices | `CORS_ORIGINS` on `routeflow-api` must be the exact web origin (`https://routeflow-web.onrender.com`, no trailing slash, no path). Fix it and redeploy the API. Also confirm the service name did not get a suffix |
| Signed out again after every page refresh | Refresh cookie blocked cross-site. `COOKIE_SAMESITE` must be `none` on the API (Blueprint sets it) and both URLs must be `https://`. If you changed it, set it back and redeploy the API |
| Prices always labelled example / sign-in says could not reach RouteFlow | `NEXT_PUBLIC_API_URL` wrong or baked from an earlier build. It must be the bare API origin with no `/v1`. Fix it on `routeflow-web`, then **Manual Deploy → Clear build cache & deploy** |
| OTP never arrives by SMS | Expected in staging without Termii keys. Read the code from `routeflow-api` → Logs (`[DEV] OTP for ...`) |
| Admin sign-in says code sent but nothing in logs / cannot sign in | The number must be the bootstrap admin. Check API Logs for `bootstrap admin:` lines — created, already admin, refused to promote an existing customer/rider, or invalid number. Fix `BOOTSTRAP_ADMIN_PHONE` (a fresh number not used as customer/rider) and redeploy the API |
| First load takes ~1 minute, or a 502 that works on retry | Free service waking from sleep. Wait and retry. If it never wakes, check the service Logs for a crash |
| API deploy fails at start; logs mention alembic/migration/PostGIS | Open `routeflow-api` Logs and read the migration error. Confirm `routeflow-db` is Live and `DATABASE_URL` came from the Blueprint (do not paste your own). The initial migration creates the `postgis` and `uuid-ossp` extensions; if Render rejects an extension, that log line says so |
| API refuses to boot: `CORS_ORIGINS is not set` or `SECRET_KEY is missing or shorter` | Fill `CORS_ORIGINS` with the web origin. For `SECRET_KEY`, replace the generated value in Environment with your own long random string (32+ characters) |
| Document/photo previews broken after a redeploy | Local-disk uploads were wiped. Expected on free staging until S3/R2 keys are set; re-upload to continue testing |

## Going production later

Staging proves the flow. Before real customers/riders/money:

1. **Paid, always-on services:** upgrade `routeflow-api` and
   `routeflow-web` off free (no sleep), and the Postgres to a paid
   plan (no 30-day deletion) with backups. Paid Key Value if you want
   Redis to survive restarts. Rough floor on Render is on the order
   of **US$25–35/month** for small paid web + database + Redis —
   approximate; check Render's pricing page for current numbers.
2. **`ENVIRONMENT=production`** on the API. Boot then refuses weak
   secrets, wildcard/missing CORS, and default DB passwords; OTP
   codes are never printed; uploads without S3 are refused.
3. **Termii:** real `TERMII_API_KEY` + approved sender ID, so OTPs
   arrive by SMS.
4. **Paystack live keys** + webhook URL on the production API domain.
5. **Private S3/R2 bucket:** set all `S3_*` variables so photos and
   documents survive deploys.
6. **Custom domains** for web and API. If both end up on the same
   site (e.g. `app.example.com` + `api.example.com`),
   `COOKIE_SAMESITE` can go back to `lax`. Update `CORS_ORIGINS`,
   `PUBLIC_WEB_URL`, and `NEXT_PUBLIC_API_URL` (cache-clearing web
   redeploy) to the real domains.
7. **Real business values:** price rates (Dashboard → Price rules),
   `COMMISSION_BPS`, `COURIER_DEBT_LIMIT_KOBO` — current values are
   placeholders.
8. **Authoritative FCT boundary** replacing the bundled approximate
   polygon, plus the legal/operator checks in the README
   ("Before public launch").
9. Remove `BOOTSTRAP_ADMIN_*` if still present, and rotate
   `SECRET_KEY` if it was ever shared.
