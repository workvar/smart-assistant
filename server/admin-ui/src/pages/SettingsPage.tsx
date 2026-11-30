import { useEffect, useState } from "react";
import { gql } from "../api/client";
import { M_SETTINGS, Q_SETTINGS } from "../api/operations";
import type { SettingsPayload } from "../api/types";
import { SettingField } from "../components/SettingField";
import { useAction } from "../hooks/useAction";
import { useQuery } from "../hooks/useQuery";

const GROUPS: Record<string, { title: string; help: string }> = {
  wake: { title: "Wake word", help: "How sure the assistant must be before it wakes up." },
  audio: { title: "Microphone processing", help: "Noise reduction applied on the server." },
  listen: { title: "Listening", help: "When a request starts and ends." },
  barge_in: { title: "Interruptions", help: "Talking over the assistant while it speaks or thinks." },
  reply: { title: "Answers", help: "Length and style of what the assistant says." },
  device: { title: "Device", help: "Speaker and memory." },
};

type Values = SettingsPayload["values"];

export function SettingsPage() {
  const { data, error } = useQuery<{ settings: SettingsPayload }>(Q_SETTINGS);
  const [draft, setDraft] = useState<Values | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (data) setDraft(structuredClone(data.settings.values));
  }, [data]);

  const save = useAction(async () => {
    const res = await gql<{ updateSettings: SettingsPayload }>(M_SETTINGS, { patch: draft });
    setDraft(structuredClone(res.updateSettings.values));
    setSaved(true);
    window.setTimeout(() => setSaved(false), 2500);
  });

  if (!data || !draft) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;
  const set = (group: string, key: string, v: unknown) =>
    setDraft({ ...draft, [group]: { ...draft[group], [key]: v } });

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          <p>Changes apply to the next request; no restart needed.</p>
        </div>
        <div className="row">
          {save.error && <span className="error">{save.error}</span>}
          {saved && <span className="tag ok">Saved</span>}
          <button className="btn" onClick={() => setDraft(structuredClone(data.settings.values))}>Discard changes</button>
          <button className="btn primary" disabled={save.busy} onClick={() => void save.run()}>Save settings</button>
        </div>
      </header>
      <div className="split">
        {data.settings.schema.map(({ group, fields }) => (
          <section key={group} className="panel stack" aria-labelledby={`g-${group}`}>
            <div>
              <h2 id={`g-${group}`}>{GROUPS[group]?.title ?? group}</h2>
              <p className="small muted">{GROUPS[group]?.help}</p>
            </div>
            {fields
              .filter((f) => !(group === "wake" && f.key === "active_model"))
              .map((f) => (
                <SettingField key={f.key} field={f} value={draft[group]?.[f.key]} onChange={(v) => set(group, f.key, v)} />
              ))}
          </section>
        ))}
      </div>
    </>
  );
}
