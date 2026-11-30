# Data and Storage

Everything the assistant learns lives under `server/data/` (or `[SERVER] data_dir`). The folder is gitignored. Back it up; see [Deployment and Operations](Deployment-and-Operations#backups).

```
server/data/
  knowledge.db            SQLite (WAL mode): documents and chunks
  knowledge.db-wal/-shm   SQLite write-ahead files (present while running)
  settings.json           runtime settings from the Settings page
  wake_samples/
    index.json            one entry per sample
    positive/<id>.wav
    negative/<id>.wav
    background/<id>.wav
  wake_models/
    <YYYYmmdd-HHMMSS>/
      <name>.onnx         trained openWakeWord classifier
      meta.json           id, name, phrases, created_at, metrics (incl. suggested threshold)
```

Other files the server reads but does not write:

| Path | Contents |
|------|----------|
| `server/config.ini` | Static configuration ([Configuration Files](Configuration-Files)) |
| `server/voices/` | Kokoro and Piper voice files from the setup script |
| `server/personalization/profiles/<name>/` | `profile.toml` and `knowledge.txt` |
| `server/admin-ui/dist/` | Built admin console |
| Hugging Face cache (`~/.cache/huggingface`) | Whisper models, downloaded on first start |
| Ollama model folder | Chat and embedding models |

## `knowledge.db`

```sql
CREATE TABLE documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    kind        TEXT NOT NULL,              -- pdf | text | note | profile
    filename    TEXT NOT NULL DEFAULT '',
    content     TEXT NOT NULL DEFAULT '',   -- extracted plain text
    status      TEXT NOT NULL DEFAULT 'processing',  -- processing | ready | failed
    error       TEXT NOT NULL DEFAULT '',
    enabled     INTEGER NOT NULL DEFAULT 1,
    pinned      INTEGER NOT NULL DEFAULT 0, -- pinned notes go into every answer
    chunk_count INTEGER NOT NULL DEFAULT 0,
    embedded    INTEGER NOT NULL DEFAULT 0, -- 1 once chunks have embeddings
    created_at  REAL NOT NULL,              -- Unix seconds
    updated_at  REAL NOT NULL
);
CREATE TABLE chunks (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id    INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord       INTEGER NOT NULL,
    text      TEXT NOT NULL,
    embedding BLOB                          -- float32 vector from the embedding model, or NULL
);
CREATE INDEX idx_chunks_doc ON chunks(doc_id);
```

The schema is created with `CREATE TABLE IF NOT EXISTS` on start-up (`server/app/knowledge/db.py`); there are no migrations. If you change it, add the column with a default or write a small migration in `Database.__init__`.

Useful queries (stop the server or use a read-only connection):

```bash
sqlite3 server/data/knowledge.db "SELECT id, kind, status, enabled, pinned, chunk_count, embedded, title FROM documents;"
sqlite3 server/data/knowledge.db "SELECT COUNT(*), SUM(embedding IS NULL) FROM chunks;"
```

If `embedded` is `0` after installing the embedding model, run the `reindexKnowledge` mutation (Knowledge page, Re-index).

## `settings.json`

The full `Settings` object from `server/app/settings.py`, grouped as `wake`, `audio`, `listen`, `barge_in`, `reply`, `device`. Unknown or out-of-range values in the file are ignored on load (a warning is logged). Delete the file to return to defaults. See [Settings Reference](Settings-Reference).

## Wake samples

`index.json` is a list of samples with `id`, `kind`, `source` (`device`, `browser`, `upload`), `file`, `accepted`, `duration_s`, `created_at`, `reasons`, `warnings`, `metrics`, `transcript`, `label`. WAV files are 16 kHz, 16-bit mono. Import a folder of existing recordings:

```bash
cd server
venv/bin/python -m app.tools.import_samples /path/to/wavs --kind positive
```

## Resetting

| To reset | Do (server stopped) |
|----------|---------------------|
| Knowledge, and re-seed from the profile | Delete `knowledge.db*` |
| Settings | Delete `settings.json` |
| Trained models | Delete folders under `wake_models/` (or use the Wake word page) |
| Everything | Delete `data/` |

## Privacy

Live microphone audio is kept only in a 12-second in-memory ring buffer per device. Nothing is written to disk except training samples you record on purpose, documents you upload, and settings. Transcripts appear in the in-memory event history (last 500 events), which is lost on restart.
