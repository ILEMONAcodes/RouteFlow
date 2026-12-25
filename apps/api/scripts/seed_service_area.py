"""Seed/update the FCT service-area polygon in PostGIS.

The bundled polygon (app/modules/pricing/calc.py) is an approximate
operational boundary, not a survey boundary. Replace it with the
authoritative FCT polygon before launch — either update FCT_POLYGON and
re-run this script, or update the service_area row directly.

    cd apps/api
    python -m scripts.seed_service_area

Idempotent: re-running updates the single active "FCT" row in place and
deactivates any other service-area rows so the quote check is unambiguous.
Refuses to run in production unless --confirm-production is passed.
On hosts with no shell, set SEED_FCT_POLYGON=true instead and the API
runs the same logic on startup (see app/core/bootstrap.py).
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.bootstrap import seed_service_area  # noqa: E402,F401
from app.core.config import get_settings  # noqa: E402
from app.core.db import async_session_maker  # noqa: E402


async def _run() -> None:
    async with async_session_maker() as session:
        summary = await seed_service_area(session)
        await session.commit()
        print(summary)  # noqa: T201


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--confirm-production",
        action="store_true",
        help="Required when ENVIRONMENT=production",
    )
    args = parser.parse_args()
    settings = get_settings()
    if settings.environment == "production" and not args.confirm_production:
        parser.error(
            "Refusing to run in production without --confirm-production. "
            "This changes the delivery service boundary."
        )
    asyncio.run(_run())


if __name__ == "__main__":
    main()
