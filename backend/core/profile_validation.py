from pathlib import Path

from core.exceptions import InvalidProfilePictureError


MAX_PROFILE_PICTURE_SIZE = 5 * 1024 * 1024  # 5 MB
ALLOWED_PROFILE_PICTURE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
ALLOWED_PROFILE_PICTURE_MIME_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
}


def validate_profile_picture(
    filename: str,
    mime_type: str | None,
    size: int,
) -> None:
    """Validate a profile picture before sending it to Cloudinary."""

    if not filename.strip():
        raise InvalidProfilePictureError("Profile picture filename is required.")

    if Path(filename).name != filename:
        raise InvalidProfilePictureError("Invalid profile picture filename.")

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_PROFILE_PICTURE_EXTENSIONS:
        raise InvalidProfilePictureError(
            "Only PNG, JPG, and JPEG profile pictures are supported."
        )

    if mime_type not in ALLOWED_PROFILE_PICTURE_MIME_TYPES:
        raise InvalidProfilePictureError(
            "Profile picture must use a PNG or JPEG MIME type."
        )

    if size <= 0:
        raise InvalidProfilePictureError("Profile picture cannot be empty.")

    if size > MAX_PROFILE_PICTURE_SIZE:
        raise InvalidProfilePictureError(
            "Profile picture exceeds the maximum allowed size of 5 MB."
        )