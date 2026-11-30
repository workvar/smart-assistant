# Contributing

Thanks for helping. This page is the checklist for any change, from a typo to a new feature.

## Workflow

Server, admin console and docs changes go to [mayaai-server](https://github.com/workvar/mayaai-server); device changes to [mayaai-client](https://github.com/workvar/mayaai-client). A protocol change needs a pull request in both.

1. Create a branch from `main`: `git checkout -b fix/short-description`.
2. Make the change, keeping modules small and single-purpose (see [Development Guide](Development-Guide#code-conventions)).
3. Run the tests that cover what you touched (all three suites if unsure):
   ```bash
   cd server && venv/bin/python -m pytest
   cd client && venv/bin/python -m pytest tests
   cd server/admin-ui && npm test && npm run typecheck
   ```
4. Update the docs in the same change: the wiki source in `docs/wiki/`, the README of the part you changed, and `docs/schema.graphql` if the API changed.
5. Commit with a conventional prefix, as the history does: `feat:`, `fix:`, `docs:`, `chore:`, `test:`, `refactor:`.
6. Open a pull request describing what changed, why, and how you tested it (include the Live page timeline or logs for behaviour changes).

## What to include

| Change | Also update |
|--------|-------------|
| New or changed setting | `server/app/settings.py` metadata, [Settings Reference](Settings-Reference) |
| New event | `admin-ui/src/lib/describe.ts`, [Events Reference](Events-Reference) |
| GraphQL change | `api/types.py`, resolvers, `admin-ui/src/api/{operations,types}.ts`, `docs/schema.graphql`, [GraphQL Schema](GraphQL-Schema), a test in `test_api.py` |
| Device protocol change | Both `protocol.py` files, both handlers, [Device Protocol](Device-Protocol), `test_device_flow.py` and `client/tests/test_device.py` |
| New dependency | `requirements.txt` or `package.json`, and [System Requirements](System-Requirements) if it needs a system package |
| Behaviour visible to operators | [Changelog](Changelog) |

## Never commit

`venv/`, `node_modules/`, `admin-ui/dist/`, `server/voices/`, `server/data/`, `wake_word_samples*/`, `voice_cache/`, `*.onnx` model binaries other than tiny fixtures, `config.ini` (commit `config.ini.example` / `config.example.ini` changes instead), `.env` files and `.claude/` settings. The `.gitignore` files cover these; do not force-add them.

## Reporting a bug

Include:

- What you said or did, what you expected, what happened.
- Server version (`/health`), OS, Python version, whether a GPU is used.
- The relevant events from the Live page (or the `events` query) and the server log around that time.
- For device issues: `journalctl -u smart-assistant-client` output and `./scripts/run.sh --list-devices`.

## Wiki

Edit pages in `docs/wiki/` (not in the GitHub web editor, or your changes will be overwritten). Page links use the bare page name, e.g. `[Testing](Testing)`. Publish with `bash docs/publish-wiki.sh` from a machine that can push to the repository.
