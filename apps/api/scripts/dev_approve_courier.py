"""Approve a rider locally so the two-browser delivery flow can be tested.

Admin approval UI and document photo upload do not exist yet, so for local
development only:

    cd apps/api
    python -m scripts.dev_approve_courier --phone 08035550142

The rider must already have signed in as a rider in the app and finished
licence/vehicle onboarding (that creates the courier profile). This script
marks the profile approved and marks every required document approved,
creating clearly-labelled dev placeholder document rows for any that are
missing. It refuses to run when ENVIRONMENT=production. Production
approval stays with the admin API until the admin dashboard phase.
"""

import argparse
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import async_session_maker  # noqa: E402
from app.models import (  # noqa: E402
    CourierDocument,
    CourierProfile,
    CourierStatus,
    DocumentStatus,
    DocumentType,
    User,
    UserRole,
)
from app.modules.auth.phone import normalize_phone  # noqa: E402

REQUIRED_DOCUMENTS = [
    DocumentType.OPERATING_PERMIT,
    DocumentType.COURIER_ID,
    DocumentType.RIDING_LICENSE,
    DocumentType.VEHICLE_INSURANCE,
    DocumentType.VEHICLE_INSPECTION,
    DocumentType.PROFILE_PHOTO,
]

DEV_PLACEHOLDER_PATH = "dev-placeholder://approved-by-dev-script-not-a-real-document"


async def dev_approve_courier(phone: str) -> None:
    async with async_session_maker() as session:
        result = await session.execute(select(User).where(User.phone == phone))
        user = result.scalars().first()
        if not user:
            raise SystemExit(
                f"No account with phone {phone}. Sign in as a rider in the app first."
            )
        if user.role != UserRole.COURIER:
            raise SystemExit(
                f"{phone} is registered as a {user.role.value}, not a rider. "
                "Use a different phone number for the rider account."
            )

        result = await session.execute(
            select(CourierProfile).where(CourierProfile.user_id == user.id)
        )
        profile = result.scalars().first()
        if not profile:
            raise SystemExit(
                "This rider has no courier profile yet. Finish licence and "
                "vehicle onboarding in the app, then run this again."
            )

        profile.status = CourierStatus.APPROVED
        if profile.license_expiry < date.today():
            profile.license_expiry = date.today() + timedelta(days=365)
            print("Licence expiry was in the past; extended by a year for dev.")  # noqa: T201

        result = await session.execute(
            select(CourierDocument).where(CourierDocument.courier_id == profile.id)
        )
        documents = {doc.document_type: doc for doc in result.scalars().all()}
        created = 0
        for document_type in REQUIRED_DOCUMENTS:
            doc = documents.get(document_type)
            if doc is None:
                doc = CourierDocument(
                    courier_id=profile.id,
                    document_type=document_type,
                    file_path=DEV_PLACEHOLDER_PATH,
                )
                session.add(doc)
                created += 1
            doc.status = DocumentStatus.APPROVED
            doc.rejection_reason = None
            if doc.expiry_date is None or doc.expiry_date < date.today():
                doc.expiry_date = date.today() + timedelta(days=365)

        await session.commit()
        print(  # noqa: T201
            f"Approved rider {user.full_name or phone} ({phone}) for local testing. "
            f"{created} dev placeholder document(s) created. "
            "They can now go online in the rider app."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phone", required=True, help="Rider phone, e.g. 08035550142")
    args = parser.parse_args()

    settings = get_settings()
    if settings.environment == "production":
        parser.error(
            "Refusing to run in production. This approves a rider without "
            "checking real documents; use the admin approval flow instead."
        )

    phone = normalize_phone(args.phone)
    asyncio.run(dev_approve_courier(phone))


if __name__ == "__main__":
    main()
