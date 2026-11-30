from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class VerifyEmailRequest(BaseModel):

    email: EmailStr

    otp: str = Field(
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
    )


class ResendVerificationOTPRequest(BaseModel):

    email: EmailStr


class ForgotPasswordRequest(BaseModel):

    email: EmailStr


class VerifyResetOTPRequest(BaseModel):

    email: EmailStr

    otp: str = Field(
        min_length=6,
        max_length=6,
        pattern=r"^\d{6}$",
    )


class ResetPasswordRequest(BaseModel):

    reset_token: str = Field(min_length=1)

    new_password: str = Field(
        min_length=8,
        max_length=128,
    )


class PasswordResetTokenResponse(BaseModel):

    reset_token: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"

class RequestDeleteAccountOTPRequest(BaseModel):
    email: EmailStr

class DeleteAccountRequest(BaseModel):
    otp: str = Field(..., pattern=r"^\d{6}$")