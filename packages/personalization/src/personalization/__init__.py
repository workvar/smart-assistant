"""Profile-driven personalization shared by the server and device client.

Typical use:

    from personalization import get_profile
    profile = get_profile()           # honours $PERSONA_PROFILE
    profile.identity.assistant_name
"""

from .errors import ProfileError
from .loader import get_profile, load_profile, reload_profile
from .patterns import dj_pattern, match_quick_reply, quick_reply_patterns
from .prompt import context_block, fallback_context, system_prompt, system_rules
from .schema import Profile

__all__ = [
    "Profile", "ProfileError", "get_profile", "load_profile",
    "reload_profile", "quick_reply_patterns", "match_quick_reply",
    "dj_pattern", "system_rules", "fallback_context", "context_block",
    "system_prompt",
]
