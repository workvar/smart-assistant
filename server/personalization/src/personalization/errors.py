"""Exception type shared by every module in the package."""


class ProfileError(ValueError):
    """Raised when a profile is missing, malformed, or uses unknown keys."""
