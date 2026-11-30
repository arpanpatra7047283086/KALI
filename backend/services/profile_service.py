import logging
from asyncio import to_thread
from datetime import datetime, timezone
from typing import Any

from fastapi import UploadFile

from core.exceptions import (
    InvalidProfileSetupError,
    InvalidTokenError,
    ProfileSetupAlreadyCompletedError,
)
from core.profile_validation import validate_profile_picture
from repositories.profile_question_repository import ProfileQuestionRepository
from repositories.user_repository import UserRepository
from schemas.profile import (
    CompleteProfileSetupRequest,
    ProfileSetupQuestionResponse,
    ProfileUpdateRequest,
    UserProfileResponse,
)
from services.cloudinary_service import CloudinaryService


logger = logging.getLogger(__name__)


_PROFILE_ANSWER_FIELDS = {
    "role",
    "experience_level",
    "work_style",
    "primary_goal",
    "preferred_answer_style",
}


class ProfileService:
    def __init__(
        self,
        user_repository: UserRepository,
        question_repository: ProfileQuestionRepository,
        cloudinary_service: CloudinaryService,
    ) -> None:
        self.user_repository = user_repository
        self.question_repository = question_repository
        self.cloudinary_service = cloudinary_service

    async def get_profile(self, user_id: str) -> UserProfileResponse:
        profile = await self.user_repository.get_profile(user_id)

        if profile is None:
            raise InvalidTokenError()

        return UserProfileResponse.model_validate(profile)

    async def get_setup_questions(
        self,
    ) -> list[ProfileSetupQuestionResponse]:
        questions = await self.question_repository.list_active()
        return [
            ProfileSetupQuestionResponse.model_validate(question)
            for question in questions
        ]

    async def complete_setup(
        self,
        user_id: str,
        request: CompleteProfileSetupRequest,
    ) -> UserProfileResponse:
        profile = await self.user_repository.get_profile(user_id)

        if profile is None:
            raise InvalidTokenError()

        onboarding = profile.get("onboarding") or {}

        if onboarding.get("status") == "completed":
            raise ProfileSetupAlreadyCompletedError()

        submitted = {
            answer.question_key: answer.option_key
            for answer in request.answers
        }

        if len(submitted) != len(request.answers):
            raise InvalidProfileSetupError(
                "Each setup question can only be answered once."
            )

        questions = await self.question_repository.list_active()
        question_by_key = {question["key"]: question for question in questions}
        required_keys = {
            question["key"]
            for question in questions
            if question.get("required", True)
        }

        missing_keys = required_keys - submitted.keys()
        unknown_keys = submitted.keys() - question_by_key.keys()

        if missing_keys:
            raise InvalidProfileSetupError(
                "All required setup questions must be answered."
            )

        if unknown_keys:
            raise InvalidProfileSetupError(
                "One or more setup questions are invalid."
            )

        now = datetime.now(timezone.utc)
        stored_answers: list[dict[str, Any]] = []

        for question_key, option_key in submitted.items():
            question = question_by_key[question_key]
            valid_options = {
                option["id"] for option in question.get("options", [])
            }

            if option_key not in valid_options:
                raise InvalidProfileSetupError(
                    f"Invalid option for setup question '{question_key}'."
                )

            stored_answers.append(
                {
                    "question_key": question_key,
                    "option_key": option_key,
                    "answered_at": now,
                }
            )

            if question_key in _PROFILE_ANSWER_FIELDS:
                profile[question_key] = option_key

        profile["onboarding"] = {
            "status": "completed",
            "version": max(
                question.get("version", 1)
                for question in questions
            ),
            "completed_at": now,
            "answers": stored_answers,
        }

        updated_user = await self.user_repository.update_profile(
            user_id=user_id,
            profile=profile,
        )

        if updated_user is None:
            raise InvalidTokenError()

        return UserProfileResponse.model_validate(profile)

    async def update_profile(
        self,
        user_id: str,
        request: ProfileUpdateRequest,
    ) -> UserProfileResponse:
        profile = await self.user_repository.get_profile(user_id)

        if profile is None:
            raise InvalidTokenError()

        updates = request.model_dump(exclude_unset=True)
        preferences = updates.pop("preferences", None)

        question_keys = [
            key for key in updates
            if key in _PROFILE_ANSWER_FIELDS
            and updates[key] is not None
        ]

        if question_keys:
            questions = await self.question_repository.get_active_by_keys(
                question_keys
            )
            question_by_key = {question["key"]: question for question in questions}

            for key in question_keys:
                question = question_by_key.get(key)
                valid_options = {
                    option["id"]
                    for option in (question or {}).get("options", [])
                }

                if question is None or updates[key] not in valid_options:
                    raise InvalidProfileSetupError(
                        f"Invalid profile option for '{key}'."
                    )

        for key, value in updates.items():
            profile[key] = value

        if preferences is not None:
            current_preferences = profile.get("preferences") or {}
            current_preferences.update(preferences)
            profile["preferences"] = current_preferences

        updated_user = await self.user_repository.update_profile(
            user_id=user_id,
            profile=profile,
        )

        if updated_user is None:
            raise InvalidTokenError()

        return UserProfileResponse.model_validate(profile)

    async def upload_avatar(
        self,
        user_id: str,
        file: UploadFile,
    ) -> UserProfileResponse:
        filename = file.filename or ""
        mime_type = file.content_type

        file.file.seek(0, 2)
        file_size = file.file.tell()
        file.file.seek(0)

        validate_profile_picture(
            filename=filename,
            mime_type=mime_type,
            size=file_size,
        )

        profile = await self.user_repository.get_profile(user_id)

        if profile is None:
            raise InvalidTokenError()

        uploaded = await to_thread(
            self.cloudinary_service.upload_avatar,
            file.file,
            filename,
            mime_type or "",
            user_id,
        )

        avatar = {
            "provider": "cloudinary",
            "public_id": uploaded["public_id"],
            "secure_url": uploaded["secure_url"],
            "format": uploaded.get("format") or "unknown",
            "width": int(uploaded.get("width") or 0),
            "height": int(uploaded.get("height") or 0),
            "size": int(uploaded.get("bytes") or file_size),
            "uploaded_at": datetime.now(timezone.utc),
        }

        previous_avatar = profile.get("avatar")
        profile["avatar"] = avatar

        try:
            updated_user = await self.user_repository.update_profile(
                user_id=user_id,
                profile=profile,
            )

            if updated_user is None:
                raise InvalidTokenError()

        except Exception:
            await to_thread(
                self.cloudinary_service.delete_avatar,
                avatar["public_id"],
            )
            raise

        if previous_avatar and previous_avatar.get("public_id"):
            try:
                await to_thread(
                    self.cloudinary_service.delete_avatar,
                    previous_avatar["public_id"],
                )
            except Exception:
                logger.exception("Failed to delete the previous profile picture.")

        return UserProfileResponse.model_validate(profile)

    async def delete_avatar(self, user_id: str) -> UserProfileResponse:
        profile = await self.user_repository.get_profile(user_id)

        if profile is None:
            raise InvalidTokenError()

        previous_avatar = profile.get("avatar")
        profile["avatar"] = None

        updated_user = await self.user_repository.update_profile(
            user_id=user_id,
            profile=profile,
        )

        if updated_user is None:
            raise InvalidTokenError()

        if previous_avatar and previous_avatar.get("public_id"):
            try:
                deleted = await to_thread(
                    self.cloudinary_service.delete_avatar,
                    previous_avatar["public_id"],
                )
            except Exception:
                logger.exception("Profile picture cleanup failed after profile update.")
                deleted = False

            if not deleted:
                logger.warning("Profile picture cleanup failed after profile update.")

        return UserProfileResponse.model_validate(profile)