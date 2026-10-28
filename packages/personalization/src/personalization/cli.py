"""Command line helpers: list, validate, show, new.

    python -m personalization list
    python -m personalization validate [profile]
    python -m personalization show [profile]
    python -m personalization new my-shop --assistant Sam --org "Sam's Shop"
"""

from __future__ import annotations

import argparse
import shutil
import sys
from typing import List, Optional

from .errors import ProfileError
from .loader import load_profile
from .paths import PROFILE_FILE, find_profiles_dir

TEMPLATE = "example-hotel"


def _list() -> int:
    for entry in sorted(find_profiles_dir().iterdir()):
        if (entry / PROFILE_FILE).is_file():
            print(entry.name)
    return 0


def _validate(name: Optional[str]) -> int:
    profile = load_profile(name)
    print(f"OK: {profile.name} ({profile.identity.assistant_name} at "
          f"{profile.identity.organization_name})")
    if not profile.knowledge_path.is_file():
        print(f"WARNING: knowledge file missing: {profile.knowledge_path}")
    return 0


def _show(name: Optional[str]) -> int:
    profile = load_profile(name)
    print(profile.prompt.system_rules)
    print("\n--- phrases ---")
    for key, value in profile.phrases.items():
        print(f"{key}: {value}")
    return 0


def _new(name: str, assistant: str, org: str) -> int:
    root = find_profiles_dir()
    target = root / name
    if target.exists():
        raise ProfileError(f"{target} already exists")
    shutil.copytree(root / TEMPLATE, target)
    text = (target / PROFILE_FILE).read_text(encoding="utf-8")
    template = load_profile(TEMPLATE).identity
    text = text.replace(template.assistant_name, assistant)
    text = text.replace(template.organization_name, org)
    (target / PROFILE_FILE).write_text(text, encoding="utf-8")
    print(f"Created {target}. Edit {PROFILE_FILE} and knowledge.txt, then run:")
    print(f"  PERSONA_PROFILE={name} python -m personalization validate")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="personalization")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for cmd in ("validate", "show"):
        sub.add_parser(cmd).add_argument("profile", nargs="?")
    new = sub.add_parser("new")
    new.add_argument("name")
    new.add_argument("--assistant", required=True)
    new.add_argument("--org", required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "list":
            return _list()
        if args.cmd == "validate":
            return _validate(args.profile)
        if args.cmd == "show":
            return _show(args.profile)
        return _new(args.name, args.assistant, args.org)
    except ProfileError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
