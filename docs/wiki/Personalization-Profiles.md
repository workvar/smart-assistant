# Personalization Profiles

A profile makes the assistant someone else: a hotel concierge called Sam, a clinic receptionist called Asha. It sets the name, organisation, wake phrases, language, the rules the language model follows, quick replies and fixed phrases.

Profiles live in `server/personalization/profiles/<name>/` and contain:

| File | Purpose |
|------|---------|
| `profile.toml` | Everything that differs from the package defaults |
| `knowledge.txt` | Starting knowledge, imported into the knowledge base the first time the server runs with an empty database |

Two profiles ship: `maya-devi-university` (the default) and `example-hotel`. Choose one with an environment variable when starting the server:

```bash
PERSONA_PROFILE=example-hotel ./scripts/run.sh
```

```powershell
$env:PERSONA_PROFILE = "example-hotel"; .\scripts\run.ps1
```

## Commands

Run from `server/`:

```bash
PYTHONPATH=personalization/src venv/bin/python -m personalization list
PYTHONPATH=personalization/src venv/bin/python -m personalization validate [profile]
PYTHONPATH=personalization/src venv/bin/python -m personalization show [profile]
PYTHONPATH=personalization/src venv/bin/python -m personalization new my-clinic --assistant Asha --org "City Clinic"
```

`new` creates a starting profile folder you can then edit.

## Sections

Only set what differs from `personalization/src/personalization/defaults.toml`. Lists replace the default; tables merge.

| Section | Keys | Used for |
|---------|------|----------|
| `[identity]` | `assistant_name`, `organization_name`, `organization_type`, `role`, `topics`, `alt_names` | Who the assistant is; `topics` is read out for "what can you do" |
| `[languages]` | `spoken` | Languages named in the rules and the unsupported-language reply |
| `[knowledge]` | `file`, `label`, `fallback_reply`, `fallback_context` | Seed file, the heading the knowledge appears under, the exact reply when the answer is unknown |
| `[prompt]` | `system_rules`, `abbreviations`, `vague_example`, `unsupported_reply`, `examples` | The language model's rules and worked examples |
| `[matching]` | `greeting_words` | Words recognised as a greeting quick reply |
| `[wake]` | `phrases`, `model_file`, `confusables` | Wake phrases (used for training and verification), the default model file name, sound-alikes used as training negatives |
| `[asr]` | `initial_prompt` | Vocabulary hint for Whisper (names, course titles) |
| `[service]` | `api_title`, `api_description` | Descriptive text |
| `[phrases]` | `unclear`, `unsupported_language`, `goodbye`, ... | Fixed spoken phrases |
| `[quick_replies]` | `hello`, `good_morning`, `how_are_you`, `who_are_you`, `what_can_you_do`, `thanks`, `bye`, `are_you_there`, ... | Instant answers to small talk |
| `[dj]` | `enabled`, `name`, `aliases` | Legacy music mode from v1; not used by v2 |

Text can use placeholders such as `{assistant_name}`, `{organization_name}`, `{organization_type}`, `{role}`, `{topics}`, `{languages_or}`, `{languages_and}`, `{context_label}`, `{fallback_reply}`, `{unsupported_reply}` and `{assistant_slug}`. Write `{{` and `}}` for literal braces.

## Example

```toml
[identity]
assistant_name = "Sam"
organization_name = "Harbour View Hotel"
organization_type = "hotel"
role = "concierge"
topics = "Check-in, rooms, dining, the spa and local directions."

[languages]
spoken = ["English"]

[wake]
phrases = ["Hello Sam", "Hi Sam"]
model_file = "hello_sam.onnx"

[wake.confusables]
sam = ["some", "sum", "psalm", "salm"]

[asr]
initial_prompt = "Harbour View Hotel. Check-in, check-out, breakfast, the spa, room service."

[quick_replies]
hello = "Hello! Welcome to Harbour View. How can I help?"
```

## After switching profile

1. Start the server with the new `PERSONA_PROFILE`.
2. If you want the new profile's starting knowledge, use a fresh `data_dir` (or delete the old documents on the Knowledge page and upload the new file).
3. Train a wake model for the new phrases on the Wake word page.
