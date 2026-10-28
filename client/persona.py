"""Entry point to the shared personalization package.

Works without pip-installing it: the package that lives in
server/personalization is added to sys.path. Select a profile with the
PERSONA_PROFILE environment variable (default: maya-devi-university).
"""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "server" / "personalization" / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from personalization import (  # noqa: E402,F401
    context_block, dj_pattern, fallback_context, get_profile,
    match_quick_reply, quick_reply_patterns, system_prompt, system_rules,
)
