from fastapi import APIRouter, Depends

from dependencies import get_current_user
from schemas.user import UserResponse


router = APIRouter(
    prefix="/api",
    tags=["Users"],
)


@router.get(
    "/me",
    response_model=UserResponse,
)
async def get_me(
    current_user: UserResponse = Depends(get_current_user),
) -> UserResponse:

    return current_user