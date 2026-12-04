from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..db import get_db
from ..models import User
from ..security.deps import current_user, get_settings_dep
from ..services.quotas import usage

router = APIRouter(prefix="/api/me", tags=["account"])


@router.get("/usage")
async def my_usage(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> dict:
    return await usage(db, settings, user)
