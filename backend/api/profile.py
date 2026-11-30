from fastapi import APIRouter, Depends, File, UploadFile, status

from dependencies import get_current_user, get_profile_service
from schemas.profile import (
    CompleteProfileSetupRequest,
    ProfileSetupQuestionResponse,
    ProfileUpdateRequest,
    UserProfileResponse,
)
from schemas.user import UserResponse
from services.profile_service import ProfileService


router = APIRouter(
    prefix="/api/profile",
    tags=["Profile"],
)


@router.get(
    "",
    response_model=UserProfileResponse,
)
async def get_profile(
    current_user: UserResponse = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> UserProfileResponse:
    return await profile_service.get_profile(current_user.id)


@router.get(
    "/setup-questions",
    response_model=list[ProfileSetupQuestionResponse],
)
async def get_setup_questions(
    current_user: UserResponse = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> list[ProfileSetupQuestionResponse]:
    return await profile_service.get_setup_questions()


@router.post(
    "/setup",
    response_model=UserProfileResponse,
    status_code=status.HTTP_200_OK,
)
async def complete_profile_setup(
    request: CompleteProfileSetupRequest,
    current_user: UserResponse = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> UserProfileResponse:
    return await profile_service.complete_setup(
        user_id=current_user.id,
        request=request,
    )


@router.patch(
    "",
    response_model=UserProfileResponse,
)
async def update_profile(
    request: ProfileUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> UserProfileResponse:
    return await profile_service.update_profile(
        user_id=current_user.id,
        request=request,
    )


@router.post(
    "/avatar",
    response_model=UserProfileResponse,
)
async def upload_profile_picture(
    file: UploadFile = File(...),
    current_user: UserResponse = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> UserProfileResponse:
    return await profile_service.upload_avatar(
        user_id=current_user.id,
        file=file,
    )


@router.delete(
    "/avatar",
    response_model=UserProfileResponse,
)
async def delete_profile_picture(
    current_user: UserResponse = Depends(get_current_user),
    profile_service: ProfileService = Depends(get_profile_service),
) -> UserProfileResponse:
    return await profile_service.delete_avatar(current_user.id)