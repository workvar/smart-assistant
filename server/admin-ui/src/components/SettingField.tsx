import type { SettingField as Field } from "../api/types";

export function SettingField({ field, value, onChange }: {
  field: Field;
  value: unknown;
  onChange: (v: unknown) => void;
}) {
  const id = `set-${field.key}`;
  if (field.type === "bool") {
    return (
      <label className="row" htmlFor={id}>
        <input id={id} type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
        <span>{field.label}</span>
        {field.help && <span className="small muted">{field.help}</span>}
      </label>
    );
  }
  if (field.options) {
    return (
      <label className="field" htmlFor={id}>
        <span>{field.label}</span>
        <select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)}>
          {field.options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      </label>
    );
  }
  if (field.type === "str") {
    return (
      <label className="field" htmlFor={id}>
        <span>{field.label}</span>
        <input id={id} type="text" value={String(value ?? "")} placeholder={field.help} onChange={(e) => onChange(e.target.value)} />
      </label>
    );
  }
  const step = field.type === "int" ? 1 : (field.max ?? 1) - (field.min ?? 0) > 10 ? 0.5 : 0.01;
  return (
    <label className="field" htmlFor={id}>
      <span>
        {field.label} <span className="muted small">{field.help}</span>
      </span>
      <div className="row">
        <input
          id={id}
          type="range"
          min={field.min ?? 0}
          max={field.max ?? 1}
          step={step}
          value={Number(value)}
          onChange={(e) => onChange(Number(e.target.value))}
          style={{ flex: 1 }}
        />
        <output htmlFor={id} style={{ minWidth: 56, textAlign: "right" }}>{Number(value)}</output>
      </div>
    </label>
  );
}
