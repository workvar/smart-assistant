# personalization

A small, dependency-free Python package (Python 3.9+, plus `tomli` below 3.11) that turns a TOML **profile** into everything that makes the assistant belong to one organization: its name, the wake phrases and wake model file, the LLM system rules, quick replies, spoken phrases, the Whisper vocabulary prompt and the seed knowledge file.

The server imports it straight from `personalization/src` (it adds that folder to `sys.path`), so no separate install is needed. Full guide: [Personalization Profiles](https://github.com/workvar/smart-assistant/wiki/Personalization-Profiles).

## Layout

```
personalization/
  pyproject.toml
  src/personalization/
    defaults.toml     every key with its default; profiles override only what differs
    loader.py         load, deep-merge with defaults, render {placeholders}, validate
    schema.py         typed view of a rendered profile (Identity, Wake, Prompt, ...)
    paths.py          find profiles/, resolve PERSONA_PROFILE
    prompt.py         system rules and the knowledge context block for the LLM
    patterns.py       quick-reply regexes built from the assistant's name
    render.py         placeholder rendering helpers
    cli.py            list / validate / show / new
  profiles/
    maya-devi-university/   profile.toml + knowledge.txt (default)
    example-hotel/          template used by "new"
```

## Choosing a profile

```bash
PERSONA_PROFILE=example-hotel ./scripts/run.sh        # name, folder or path to profile.toml
PERSONA_PROFILES_DIR=/srv/profiles ./scripts/run.sh   # profiles kept outside the repo
```

Default: `maya-devi-university`. On Windows: `$env:PERSONA_PROFILE = "example-hotel"; .\scripts\run.ps1`.

## Command line

Run from `server/`:

```bash
PYTHONPATH=personalization/src venv/bin/python -m personalization list
PYTHONPATH=personalization/src venv/bin/python -m personalization validate example-hotel
PYTHONPATH=personalization/src venv/bin/python -m personalization show          # rendered system rules and phrases
PYTHONPATH=personalization/src venv/bin/python -m personalization new my-shop --assistant Sam --org "Sam's Shop"
```

## Profile sections

| Section | Key items |
|---------|-----------|
| `[identity]` | `assistant_name`, `organization_name`, `organization_type`, `role`, `topics`, `alt_names` |
| `[languages]` | `spoken` list, used in the prompt and the unsupported-language reply |
| `[knowledge]` | `file` (seed knowledge, imported once into an empty database), `label`, `fallback_reply` |
| `[prompt]` | `system_rules`, `examples`, `abbreviations`, `vague_example`, `unsupported_reply` |
| `[wake]` | `phrases`, `model_file`, `confusables` (sound-alike words used for verification and hard negatives) |
| `[asr]` | `initial_prompt`, vocabulary that biases Whisper |
| `[phrases]`, `[quick_replies]` | Fixed spoken lines and canned answers to greetings and small talk |
| `[matching]`, `[dj]`, `[service]` | Greeting words; legacy DJ mode and API titles (not used by v2 server features) |

Placeholders such as `{assistant_name}` and `{organization_name}` work in any text. Tables merge with the defaults; lists replace them.

## After changing a profile

- Restart the server; the profile is read once at start.
- Changing `wake.phrases` needs a newly trained wake model.
- `knowledge.txt` is imported only when the knowledge database is empty. Afterwards, manage knowledge in the admin console, or delete `data/knowledge.db` to re-seed.
