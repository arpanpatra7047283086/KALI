from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ProfileQuestionOption(BaseModel):
    id: str
    label: str


class ProfileSetupQuestionResponse(BaseModel):
    key: str
    prompt: str
    type: Literal["mcq"]
    options: list[ProfileQuestionOption]
    required: bool = True
    order: int
    version: int


class ProfileAnswerRequest(BaseModel):
    question_key: str = Field(..., min_length=1, max_length=80)
    option_key: str = Field(..., min_length=1, max_length=80)


class CompleteProfileSetupRequest(BaseModel):
    answers: list[ProfileAnswerRequest] = Field(..., min_length=1)


class ProfileAnswer(BaseModel):
    question_key: str
    option_key: str
    answered_at: datetime


class ProfilePictureResponse(BaseModel):
    provider: Literal["cloudinary"]
    public_id: str
    secure_url: str
    format: str
    width: int
    height: int
    size: int
    uploaded_at: datetime


class UserPreferences(BaseModel):
    response_tone: str = "clear_thoughtful"
    response_detail: str = "balanced"
    memory_enabled: bool = True
    personalization_enabled: bool = True
    custom_instructions: str | None = None


class UserPreferencesUpdate(BaseModel):
    response_tone: str | None = None
    response_detail: str | None = None
    memory_enabled: bool | None = None
    personalization_enabled: bool | None = None
    custom_instructions: str | None = None


class ProfileUpdateRequest(BaseModel):
    role: str | None = Field(default=None, max_length=80)
    experience_level: str | None = Field(default=None, max_length=80)
    work_style: str | None = Field(default=None, max_length=80)
    primary_goal: str | None = Field(default=None, max_length=120)
    preferred_answer_style: str | None = Field(default=None, max_length=80)
    preferences: UserPreferencesUpdate | None = None


class ProfileOnboarding(BaseModel):
    status: Literal["pending", "completed"] = "pending"
    version: int = 1
    completed_at: datetime | None = None
    answers: list[ProfileAnswer] = Field(default_factory=list)


class UserProfileResponse(BaseModel):
    avatar: ProfilePictureResponse | None = None
    role: str | None = None
    experience_level: str | None = None
    work_style: str | None = None
    primary_goal: str | None = None
    preferred_answer_style: str | None = None
    preferences: UserPreferences = Field(default_factory=UserPreferences)
    onboarding: ProfileOnboarding = Field(default_factory=ProfileOnboarding)


def default_user_profile() -> dict[str, Any]:
    return {
        "avatar": None,
        "role": None,
        "experience_level": None,
        "work_style": None,
        "primary_goal": None,
        "preferred_answer_style": None,
        "preferences": {
            "response_tone": "clear_thoughtful",
            "response_detail": "balanced",
            "memory_enabled": True,
            "personalization_enabled": True,
            "custom_instructions": None,
        },
        "onboarding": {
            "status": "pending",
            "version": 1,
            "completed_at": None,
            "answers": [],
        },
    }