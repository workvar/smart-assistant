import { levelToUnit } from "../StateOrb";

export function LevelMeter({ db, label }: { db: number; label: string }) {
  const unit = levelToUnit(db);
  return (
    <div className="stack" style={{ gap: 4 }}>
      <div
        className="meter"
        data-hot={db > -3}
        role="meter"
        aria-label={label}
        aria-valuemin={-70}
        aria-valuemax={0}
        aria-valuenow={Math.round(db)}
      >
        <i style={{ width: `${unit * 100}%` }} />
      </div>
      <span className="small muted">{label}: {db <= -99 ? "silent" : `${Math.round(db)} dB`}{db > -3 ? ", too loud" : ""}</span>
    </div>
  );
}
