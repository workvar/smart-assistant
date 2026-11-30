import { useState } from "react";
import { gql } from "../../api/client";
import { M_ASK } from "../../api/operations";
import type { AskResult } from "../../api/types";
import { useAction } from "../../hooks/useAction";

/** Type a question and see the answer plus which passages it used. */
export function AskBox() {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AskResult | null>(null);
  const ask = useAction(async (q: string) => {
    setResult((await gql<{ askText: AskResult }>(M_ASK, { q })).askText);
  });

  return (
    <div className="stack">
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          if (question.trim()) void ask.run(question.trim());
        }}
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="What are the hostel fees?"
          aria-label="Question"
          style={{ flex: 1, minWidth: 200 }}
        />
        <button className="btn primary" disabled={ask.busy || !question.trim()}>{ask.busy ? "Asking…" : "Ask"}</button>
      </form>
      {ask.error && <p className="error">{ask.error}</p>}
      {result && (
        <div className="stack">
          <p style={{ fontSize: "var(--step-1)" }}>{result.answer}</p>
          <p className="small muted">
            {result.latencyMs} ms, {result.hits.length} passage{result.hits.length === 1 ? "" : "s"} used
            {result.pinned ? `, plus ${result.pinned} pinned note${result.pinned > 1 ? "s" : ""}` : ""}
          </p>
          {result.hits.map((h, i) => (
            <details key={i} className="small">
              <summary>{h.title} (match {Math.round(h.score * 100)}%)</summary>
              <p style={{ whiteSpace: "pre-wrap", marginTop: 6 }}>{h.text}</p>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}
