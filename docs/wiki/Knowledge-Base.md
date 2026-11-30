# Knowledge Base

The assistant answers only from what you give it. Everything lives in a SQLite database at `server/data/knowledge.db` and is managed on the Knowledge page of the admin console.

## Adding knowledge

| Way | Good for |
|-----|----------|
| Upload a file | Prospectus, fee structure, timetable, FAQ document |
| Write a note | Short facts, corrections, anything not in a document |
| Pinned note | Facts every answer may need: opening hours, the office location, today's announcement |
| Profile knowledge file | Imported automatically the first time the server starts with an empty database |

Supported files: `.pdf`, `.docx`, `.txt`, `.md`, `.markdown`, `.csv`, `.html`, up to 25 MB each. Scanned PDFs have no text layer; run them through OCR first. If a file cannot be read, the upload reports why and the rest of the batch still goes through.

## What happens to a document

```mermaid
flowchart LR
    F[File or note] --> X[Extract text<br/>pypdf, python-docx]
    X --> C[Split into passages<br/>about 700 characters]
    C --> E[Embed each passage<br/>Ollama nomic-embed-text]
    E --> DB[(knowledge.db)]
```

1. **Extract:** text is pulled out and tidied (line endings, hyphenated line breaks, repeated blank lines).
2. **Split:** paragraphs stay whole where possible, small ones merge, long ones split on sentence boundaries. A short heading line (for example "Hostel fees") is carried into the passages under it, so they keep their topic.
3. **Embed:** each passage, prefixed with the document title, is turned into a vector by the embedding model. If the model is missing, the document is still stored and searched by keywords ("Ready, keyword search only").

Indexing runs in the background; the document shows "Indexing" until it finishes.

## How a question finds its answer

For every question the assistant:

1. Embeds the question.
2. Scores every enabled passage with a mix of **meaning** (cosine similarity of embeddings, 70%) and **keywords** (TF-IDF overlap, 30%). Keywords rescue exact names and numbers such as "B Tech" or "room 204" that embeddings blur.
3. Takes the best passages (Settings, Answers, Knowledge chunks per answer, default 3), ignoring very weak matches.
4. Adds every enabled **pinned** note.
5. Sends them to the language model with the question.

The profile's rules tell the model to answer only from that context and to give the profile's fallback reply ("I am sorry, I can't help you with that.") when the context does not cover the question.

## Writing knowledge that answers well

- One topic per paragraph, with a heading line above related paragraphs.
- Write facts as plain sentences: "The hostel fee is 50,000 rupees per year, including meals."
- Include the words visitors use: "canteen" and "mess", "fees" and "charges".
- Keep pinned notes short; they are sent with every question and slow every answer a little.
- Use "Try a question" after each change. If the wrong passage wins, add a clearer note or turn off the misleading document.

## Embeddings

Install the embedding model once on the server:

```bash
ollama pull nomic-embed-text
```

Then press **Re-index everything** on the Knowledge page. Use a different model by setting `[RAG] embed_model` in `config.ini` and re-indexing.

## API

All of this is available through GraphQL: `documents`, `uploadDocuments`, `createNote`, `updateDocument`, `deleteDocument`, `reindexKnowledge`, `askText`. See [GraphQL API](GraphQL-API#knowledge).
