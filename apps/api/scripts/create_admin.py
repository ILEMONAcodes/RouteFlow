"""Create or promote an admin user by phone number.

Admins cannot self-register through OTP, so an operator runs this once:

    cd apps/api
    python -m scripts.create_admin --phone 08035550142 --name "Ops Lead"

The admin then signs in at /dashboard with a phone OTP; admin OTP
works only for an existing active admin and never creates or promotes
an account. On hosts with no shell (Render free tier), set
BOOTSTRAP_ADMIN_PHONE/BOOTSTRAP_ADMIN_NAME instead — startup creates
the admin if the number is unused, but never promotes an existing
customer/courier like this script does. Refuses to run in production
unless --confirm-production is passed.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import async_session_maker  # noqa: E402
from app.models import User, UserRole  # noqa: E402
from app.modules.auth.phone import normalize_phone  # noqa: E402


async def create_admin(phone: str, name: str) -> None:
    async with async_session_maker() as session:
        result = await session.execute(select(User).where(User.phone == phone))
        user = result.scalars().first()
        if user:
            user.role = UserRole.ADMIN
            user.is_active = True
            user.is_verified = True
            if name:
                user.full_name = name
            action = "Promoted existing user to admin"
        else:
            user = User(
                phone=phone,
                full_name=name or "Admin",
                role=UserRole.ADMIN,
                is_active=True,
                is_verified=True,
            )
            session.add(user)
            action = "Created admin user"
        await session.commit()
        print(f"{action}: {phone}")  # noqa: T201


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phone", required=True, help="Nigerian phone, e.g. 08035550142")
    parser.add_argument("--name", default="", help="Full name for the admin account")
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
            "This creates a privileged account."
        )

    phone = normalize_phone(args.phone)
    asyncio.run(create_admin(phone, args.name.strip()))


if __name__ == "__main__":
    main()
