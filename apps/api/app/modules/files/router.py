"""Authenticated serving for locally stored photos and rider documents.

Only used in development (local storage). With S3 configured, responses
carry short-lived presigned URLs and this endpoint 404s. Every request
re-checks ownership: delivery photos for the customer who booked, the
assigned rider, or an admin; rider documents for the owner rider or an
admin only. Keys are random UUID paths and anything that is not a
well-formed photo/document key is rejected before touching disk, so
path traversal has nothing to traverse.
"""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import TokenData, get_current_user_token
from app.core.storage import is_document_key
from app.modules.couriers.documents import DocumentError
from app.modules.couriers.service import CourierService
from app.modules.deliveries.service import DeliveryError, DeliveryService

router = APIRouter(prefix="/files", tags=["files"])


def get_delivery_service(db: AsyncSession = Depends(get_db)) -> DeliveryService:
    return DeliveryService(db)


def get_courier_service(db: AsyncSession = Depends(get_db)) -> CourierService:
    return CourierService(db)


@router.get("/{key:path}")
async def get_file(
    key: str,
    token_data: TokenData = Depends(get_current_user_token),
    service: DeliveryService = Depends(get_delivery_service),
    courier_service: CourierService = Depends(get_courier_service),
) -> Response:
    try:
        if is_document_key(key):
            data, content_type = await courier_service.get_document_file(
                key, token_data.sub, token_data.role
            )
        else:
            data, content_type = await service.get_photo_file(
                key, token_data.sub, token_data.role
            )
    except (DeliveryError, DocumentError) as error:
        raise HTTPException(
            status_code=error.status_code, detail=str(error)
        ) from error
    return Response(
        content=data,
        media_type=content_type,
        headers={
            # Private photos/documents: never let a shared cache keep them.
            "Cache-Control": "private, no-store",
            "Content-Disposition": "inline",
        },
    )
