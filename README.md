# RouteFlow Abuja

Ride-hailing platform for Abuja (FCT) only. Built with FastAPI backend and Next.js frontend.

## Stack

- **Backend**: Python 3.12+, FastAPI, SQLAlchemy 2 (async), PostgreSQL with PostGIS, Redis, ARQ
- **Frontend**: Next.js 14 App Router, TypeScript, Tailwind CSS, TanStack Query, Zustand
- **Services**: Termii (SMS), Paystack (payments), MapLibre/Google Maps, S3-compatible storage

## Structure

```
apps/
  api/          # FastAPI backend
    app/
      core/         # config, security, db, redis
      modules/      # auth, riders, drivers, pricing, trips, offers, payments, ratings, safety, admin
      workers/      # background jobs
      models/       # SQLAlchemy models
      migrations/   # Alembic migrations
  web/          # Next.js frontend
    src/
      app/rider/    # rider routes
      app/driver/   # driver routes
      app/admin/    # admin routes
      app/auth/     # authentication routes
      features/     # booking, trip, wallet, onboarding
      components/   # UI components
      lib/          # api client, map, money, socket, store
```

## Getting Started

### Prerequisites

- Docker and Docker Compose
- Node.js 20+ (for local frontend development)
- Python 3.12+ and Poetry (for local backend development)

### Quick Start with Docker

```bash
# Copy environment file
cp .env.example .env

# Edit .env with your API keys
# At minimum, you need: SECRET_KEY

# Start all services
docker-compose up --build
```

Services will be available at:
- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs

### Local Development

#### Backend

```bash
cd apps/api
poetry install
cp ../.env.example .env
# Edit .env
poetry run uvicorn app.main:app --reload
```

#### Frontend

```bash
cd apps/web
npm install
cp ../.env.example .env.local
# Edit .env.local
npm run dev
```

### Database Migrations

```bash
cd apps/api
poetry run alembic revision --autogenerate -m "description"
poetry run alembic upgrade head
```

## Configuration

Key environment variables (see `.env.example`):

| Variable | Description |
|----------|-------------|
| `SECRET_KEY` | JWT signing key (min 32 chars) |
| `DATABASE_URL` | PostgreSQL connection string |
| `REDIS_URL` | Redis connection string |
| `TERMII_API_KEY` | Termii SMS API key |
| `PAYSTACK_SECRET_KEY` | Paystack secret key |
| `PAYSTACK_PUBLIC_KEY` | Paystack public key |
| `PAYSTACK_WEBHOOK_SECRET` | Paystack webhook secret |
| `MAP_PROVIDER` | `maplibre` or `google` |
| `MAP_API_KEY` | Map provider API key |
| `MAP_STYLE_URL` | Custom map style URL |

## Features (v1)

- Phone OTP authentication (rider, driver, admin)
- Driver onboarding with document verification
- Map-first booking with place search
- FCT boundary enforcement
- Trip lifecycle: requested → offered → accepted → arrived → in_progress → completed
- Offer-your-fare mode (inDrive-style)
- Cash and Paystack card payments
- Driver commission and wallet
- Two-way ratings
- SOS alerts with 112 integration
- Trip sharing
- Admin panel for driver docs, live trips, fare rules, payouts

## Design System

Tokens defined in `apps/web/tailwind.config.ts`:

- **Colors**: surface, raised, text, muted, accent, danger (light/dark)
- **Typography**: Figtree font, sizes 13/15/17/22/28, weights 400/600/700
- **Spacing**: 4px base unit
- **Radius**: sheet 16px, buttons/inputs 10px
- **Shadows**: single sheet shadow
- **Touch targets**: minimum 48px

## Legal

- DRTS-FCT e-hailing operator license required
- Nigeria Data Protection Act 2023 compliance
- Driver documents: hackney permit, e-hailing plate, license, insurance, inspection

## License

Private - RouteFlow Abuja Technologies