#!/bin/bash
# Publish docs/wiki/ to the GitHub wiki of this repository.
#
# GitHub wikis are a separate git repository (<repo>.wiki.git). Create the
# first page once in the browser (repo, Wiki tab, "Create the first page",
# save anything) so that repository exists, then run:
#
#   bash docs/publish-wiki.sh            # uses the origin remote
#   bash docs/publish-wiki.sh <wiki-url> # or an explicit wiki git URL
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/docs/wiki"
ORIGIN="$(git -C "$ROOT" remote get-url origin)"
WIKI_URL="${1:-${ORIGIN%.git}.wiki.git}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Cloning $WIKI_URL"
git clone --quiet "$WIKI_URL" "$TMP/wiki"
# Mirror: remove pages that no longer exist in docs/wiki, then copy.
find "$TMP/wiki" -maxdepth 1 -name '*.md' -delete
cp "$SRC"/*.md "$TMP/wiki/"
cd "$TMP/wiki"
git add -A
if git diff --cached --quiet; then
    echo "Wiki already up to date."
    exit 0
fi
git commit --quiet -m "Update wiki from docs/wiki ($(git -C "$ROOT" rev-parse --short HEAD))"
git push --quiet
echo "Published $(ls "$SRC"/*.md | wc -l | tr -d ' ') pages."
