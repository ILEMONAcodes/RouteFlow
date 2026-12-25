from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.security import get_current_user_token, get_refresh_token_from_cookie
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import OTPRequest, OTPVerify, TokenResponse, UserProfile
from app.modules.auth.service import AuthError, AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def get_auth_service(db: AsyncSession = Depends(get_db)) -> AuthService:
    return AuthService(db)


def get_auth_repo(db: AsyncSession = Depends(get_db)) -> AuthRepository:
    return AuthRepository(db)


def _http_error(exc: ValueError) -> HTTPException:
    return HTTPException(
        status_code=getattr(exc, "status_code", status.HTTP_400_BAD_REQUEST),
        detail=str(exc),
    )


@router.post("/otp/request", status_code=status.HTTP_204_NO_CONTENT)
async def request_otp(data: OTPRequest, service: AuthService = Depends(get_auth_service)):
    try:
        await service.request_otp(data)
    except ValueError as e:
        raise _http_error(e) from e


@router.post("/otp/verify", response_model=TokenResponse)
async def verify_otp(
    data: OTPVerify,
    response: Response,
    service: AuthService = Depends(get_auth_service),
):
    try:
        return await service.verify_otp(data, response)
    except ValueError as e:
        raise _http_error(e) from e


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    response: Response,
    request: Request,
    service: AuthService = Depends(get_auth_service),
):
    token = get_refresh_token_from_cookie(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired. Please sign in again.",
        )
    try:
        return await service.refresh_token(token, response)
    except AuthError as e:
        raise _http_error(e) from e


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
):
    await service.logout(response, get_refresh_token_from_cookie(request))


@router.get("/me", response_model=UserProfile)
async def get_me(
    token_data=Depends(get_current_user_token),
    repo: AuthRepository = Depends(get_auth_repo),
):
    user = await repo.get_user_by_id(token_data.sub)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return UserProfile(
        id=str(user.id),
        phone=user.phone,
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
        is_verified=user.is_verified,
        created_at=user.created_at.isoformat(),
    )
