import { useState } from "react";
import { gql } from "../../api/client";
import { M_NOTE } from "../../api/operations";
import { useAction } from "../../hooks/useAction";

export function NoteForm({ onDone }: { onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [pinned, setPinned] = useState(false);
  const save = useAction(async () => {
    await gql(M_NOTE, { title, text, pinned });
    setTitle("");
    setText("");
    setPinned(false);
    onDone();
  });

  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault();
        void save.run();
      }}
    >
      <label className="field">
        <span>Title</span>
        <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Office hours" />
      </label>
      <label className="field">
        <span>What the assistant should know</span>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="The admissions office is open 9 am to 5 pm, Monday to Saturday, in Block A, room 12."
        />
      </label>
      <label className="row">
        <input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} />
        <span>Always include this in every answer (keep pinned notes short)</span>
      </label>
      <div className="row">
        <button className="btn primary" disabled={save.busy || !text.trim()}>Save note</button>
        {save.error && <span className="error">{save.error}</span>}
      </div>
    </form>
  );
}
