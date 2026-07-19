import { FormEvent, useEffect, useRef, useState } from "react";
import { LngLat, Place, parseLatLon, searchPlaces } from "./api";

interface Props {
  label: string;
  color: string;
  point: LngLat | null;
  name: string | null;
  picking: boolean;
  onTogglePick: () => void;
  onSet: (p: LngLat, name: string | null) => void;
  onClear: () => void;
}

const coordText = (p: LngLat) => `${p[1].toFixed(5)}, ${p[0].toFixed(5)}`;

export default function PointField({ label, color, point, name, picking, onTogglePick, onSet, onClear }: Props) {
  const shown = point ? name ?? coordText(point) : "";
  const [text, setText] = useState(shown);
  const [results, setResults] = useState<Place[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const latestSearch = useRef(0);

  const reset = () => {
    latestSearch.current++;
    setResults([]);
    setMessage(null);
    setBusy(false);
  };

  // Follow changes made elsewhere: map clicks, marker drags, swap, clear.
  useEffect(() => {
    setText(shown);
    reset();
  }, [shown]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    // Re-submitting the current value would only spend another Google call.
    if (!q || q === shown) return;
    reset();

    const parsed = parseLatLon(q);
    if (parsed === "invalid") {
      setMessage("Those coordinates are out of range. Use latitude, longitude, like 51.045, -114.057.");
      return;
    }
    if (parsed) {
      onSet(parsed, null);
      return;
    }

    const id = latestSearch.current;
    setBusy(true);
    try {
      const found = await searchPlaces(q);
      if (id !== latestSearch.current) return;
      if (found.length === 1) {
        setText(found[0].label); // the label may match the current one, so no update would arrive
        onSet(found[0].point, found[0].label);
      } else if (found.length > 1) setResults(found);
      else setMessage("No match in Calgary. Try adding a street or area, or set it on the map.");
    } catch {
      if (id === latestSearch.current) setMessage("Place search is unavailable right now. You can still set this point on the map.");
    } finally {
      if (id === latestSearch.current) setBusy(false);
    }
  };

  return (
    <div className="point">
      <form className="point-row" onSubmit={submit}>
        <span className="point-name">
          <span className="point-dot" style={{ background: color }} />
          {label}
        </span>
        <span className="point-input">
          <input
            aria-label={`${label} location`}
            placeholder="Address, place, or lat, lon"
            value={text}
            onChange={(e) => {
              reset();
              setText(e.target.value);
            }}
          />
          {(point || text) && (
            <button
              type="button"
              className="point-clear"
              aria-label={`Clear ${label.toLowerCase()}`}
              onClick={() => {
                setText("");
                reset();
                onClear();
              }}
            >
              ×
            </button>
          )}
        </span>
        <button type="submit" disabled={busy || !text.trim() || text.trim() === shown}>{busy ? "…" : "Go"}</button>
        <button type="button" className={picking ? "on" : ""} aria-pressed={picking} onClick={onTogglePick}>Map</button>
      </form>
      {message && <p className="point-message">{message}</p>}
      {results.length > 0 && (
        <ul className="point-results">
          {results.map((r, i) => (
            <li key={i}>
              <button type="button" onClick={() => onSet(r.point, r.label)}>{r.label}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
