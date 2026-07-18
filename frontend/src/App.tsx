import { useEffect, useState } from "react";
import MapView from "./MapView";
import PointField from "./PointField";
import { api, Assessment, CompareResult, Crossing, Health, LngLat, RouteOption, Summary } from "./api";
import { INFRA_LABELS, LTS_COLORS, LTS_LABELS, MARKER_COLORS, km, mins } from "./lts";

type Which = "origin" | "dest";
type Better = "lower" | "higher" | null;
type Side = { summary: Summary; assessment?: Assessment };
interface Row { label: string; get: (s: Side) => number | null | undefined; fmt: (v: number) => string; better: Better }

const pct = (v: number) => `${v}%`;
const INDEPENDENT_ROWS: Row[] = [
  { label: "Comfortable (City data only)", get: (s) => s.assessment?.independent?.comfortable_pct, fmt: pct, better: "higher" },
  { label: "Comfortable (incl. unrecorded paths)", get: (s) => s.assessment?.independent?.comfortable_with_paths_pct, fmt: pct, better: "higher" },
  { label: "On busy roads (City data)", get: (s) => s.assessment?.independent?.busy_m, fmt: km, better: "lower" },
  { label: "Not rated by the City", get: (s) => s.assessment?.independent?.not_rated_pct, fmt: pct, better: null },
  { label: "Unsignalled busy crossings", get: (s) => s.assessment?.crossings.busy_unsignalled, fmt: String, better: "lower" },
  { label: "Distance", get: (s) => s.summary.distance_m, fmt: km, better: "lower" },
];
const OWN_SCALE_ROWS: Row[] = [
  { label: "Low-stress share", get: (s) => s.summary.low_stress_pct, fmt: pct, better: "higher" },
  { label: "On high-stress roads", get: (s) => s.summary.high_stress_m, fmt: km, better: "lower" },
  { label: "On LTS 4 roads", get: (s) => s.summary.lts4_m, fmt: km, better: "lower" },
  { label: "Longest stressful stretch", get: (s) => s.summary.longest_high_stress_m, fmt: km, better: "lower" },
  { label: "Network gaps", get: (s) => s.summary.network_gaps, fmt: String, better: "lower" },
  { label: "Worst stress, streets or crossings", get: (s) => s.assessment?.worst_lts, fmt: (v) => `LTS ${v}`, better: "lower" },
];

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [origin, setOrigin] = useState<LngLat | null>(null);
  const [dest, setDest] = useState<LngLat | null>(null);
  const [originName, setOriginName] = useState<string | null>(null);
  const [destName, setDestName] = useState<string | null>(null);
  const [picking, setPicking] = useState<Which | null>(null);
  const [focus, setFocus] = useState<LngLat | null>(null);
  const [profile, setProfile] = useState("comfortable");
  const [result, setResult] = useState<CompareResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showNetwork, setShowNetwork] = useState(false);

  useEffect(() => {
    api.health().then(setHealth).catch((e) => setError(`API unreachable: ${e.message}`));
  }, []);

  useEffect(() => {
    if (!origin || !dest) {
      setResult(null);
      return;
    }
    let alive = true;
    setLoading(true);
    setError(null);
    api
      .compare(origin, dest, profile)
      .then((r) => alive && setResult(r))
      .catch((e) => alive && (setError(e.message), setResult(null)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [origin, dest, profile]);

  const setPoint = (which: Which, p: LngLat | null, name: string | null = null) => {
    if (which === "origin") {
      setOrigin(p);
      setOriginName(name);
    } else {
      setDest(p);
      setDestName(name);
    }
  };

  const pick = (p: LngLat) => {
    const target = picking ?? (!origin ? "origin" : !dest ? "dest" : null);
    setPicking(null);
    if (target) {
      setPoint(target, p);
    } else {
      setPoint("origin", p);
      setPoint("dest", null);
    }
  };

  const swap = () => {
    setOrigin(dest);
    setOriginName(destName);
    setDest(origin);
    setDestName(originName);
  };

  const clearAll = () => {
    setPoint("origin", null);
    setPoint("dest", null);
    setPicking(null);
  };

  const fieldProps = (which: Which) => ({
    picking: picking === which,
    onTogglePick: () => setPicking(picking === which ? null : which),
    onSet: (p: LngLat, name: string | null) => {
      setPoint(which, p, name);
      setPicking(null);
      // With both ends set, the finished route reframes the map instead.
      if (!(which === "origin" ? dest : origin)) setFocus(p);
    },
    onClear: () => setPoint(which, null),
  });

  const extName = result?.external.provider === "google" ? "Google" : "Mock";
  const hint = picking
    ? `Click the map to set your ${picking === "origin" ? "start" : "end"}`
    : !origin
      ? "Enter your start above or tap the map"
      : !dest
        ? "Now enter your end or tap the map"
        : null;

  return (
    <div className="app">
      <MapView
        origin={origin}
        dest={dest}
        result={result}
        showNetwork={showNetwork}
        picking={picking !== null}
        focus={focus}
        onPick={pick}
        onDrag={(w, p) => setPoint(w, p)}
      />

      <aside className="panel">
        <header>
          <h1>Ride Calgary</h1>
          <p className="sub">Low-stress bike routes, compared with Google Maps</p>
        </header>

        {health && !health.graph_loaded && <div className="banner warn">No street network loaded yet. {health.error}</div>}

        <div className="controls">
          <div className="points">
            <PointField label="Start" color={MARKER_COLORS.origin} point={origin} name={originName} {...fieldProps("origin")} />
            <PointField label="End" color={MARKER_COLORS.dest} point={dest} name={destName} {...fieldProps("dest")} />
          </div>
          <label>
            Route style
            <select value={profile} onChange={(e) => setProfile(e.target.value)}>
              {Object.entries(health?.profiles ?? { comfortable: "Comfortable (all ages)" }).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </select>
          </label>
          <div className="buttons">
            <button disabled={!origin || !dest} onClick={swap}>Swap</button>
            <button disabled={!origin && !dest} onClick={clearAll}>Clear</button>
          </div>
          <label className="check">
            <input type="checkbox" checked={showNetwork} onChange={(e) => setShowNetwork(e.target.checked)} />
            Show street stress map (zoom in)
          </label>
        </div>

        {hint && <p className="hint">{hint}</p>}
        {loading && <p className="hint">Finding routes…</p>}
        {error && <div className="banner error">{error}</div>}

        {result && (
          <>
            {result.external.note && <div className="banner warn">{result.external.note}</div>}
            <table className="compare">
              <thead>
                <tr><th></th><th className="ours">Ride Calgary</th><th>{extName}</th></tr>
              </thead>
              <tbody>
                <tr className="group"><th colSpan={3}>Independent of our stress scale</th></tr>
                {INDEPENDENT_ROWS.map((row) => <CompareRow key={row.label} row={row} ours={result.ours} theirs={result.external} />)}
                <tr className="group"><th colSpan={3}>On the scale this router optimises</th></tr>
                {OWN_SCALE_ROWS.map((row) => <CompareRow key={row.label} row={row} ours={result.ours} theirs={result.external} />)}
              </tbody>
            </table>
            <p className="small">
              Flat-riding estimate for Ride Calgary: {mins(result.ours.summary.duration_s)}. Not compared with Google, whose times include hills and stops.
            </p>
            {result.external.summary.unmatched_pct > 5 && (
              <p className="small">{result.external.summary.unmatched_pct}% of the {extName} route uses streets our map doesn't know.</p>
            )}
            {!result.external.coordinates && (
              <p className="small">{extName} route is scored but not drawn (Google terms). Set SHOW_GOOGLE_GEOMETRY to draw it.</p>
            )}

            <StressBar s={result.ours.summary} label="Ride Calgary" />
            <StressBar s={result.external.summary} label={extName} />
            <GoogleOptions options={result.external.options} />
            <Crossings title="Ride Calgary's busy crossings" items={result.ours.assessment?.crossings.items} onShow={setFocus} />
            <Crossings title={`${extName}'s busy crossings`} items={result.external.assessment?.crossings.items} onShow={setFocus} />

            <h2>Directions</h2>
            <ol className="steps">
              {result.ours.steps.map((st, i) => (
                <li key={i}>
                  <span className="dot" style={{ background: LTS_COLORS[st.lts] }} />
                  <span className="name">{st.name}</span>
                  <span className="meta">{INFRA_LABELS[st.infra] ?? st.infra} · {km(st.length_m)}</span>
                </li>
              ))}
            </ol>
          </>
        )}

        <Legend />
      </aside>
    </div>
  );
}

function StressBar({ s, label }: { s: Summary; label: string }) {
  const total = Object.values(s.by_lts_m).reduce((a, b) => a + b, 0) + s.unmatched_m || 1;
  return (
    <div className="stressbar">
      <div className="lbl">{label}</div>
      <div className="bar">
        {(["1", "2", "3", "4"] as const).map((k) => (
          <div key={k} title={`LTS ${k}: ${km(s.by_lts_m[k])}`} style={{ width: `${(100 * s.by_lts_m[k]) / total}%`, background: LTS_COLORS[+k] }} />
        ))}
        {s.unmatched_m > 0 && <div title={`Unknown: ${km(s.unmatched_m)}`} style={{ width: `${(100 * s.unmatched_m) / total}%`, background: "#ccc" }} />}
      </div>
    </div>
  );
}

function CompareRow({ row, ours, theirs }: { row: Row; ours: Side; theirs: Side }) {
  const a = row.get(ours);
  const b = row.get(theirs);
  const known = row.better !== null && a != null && b != null && a !== b;
  const win = known && (row.better === "lower" ? a! < b! : a! > b!);
  const lose = known && !win;
  return (
    <tr>
      <td>{row.label}</td>
      <td className={win ? "win" : lose ? "lose" : ""}>{a == null ? "–" : row.fmt(a)}</td>
      <td className={lose ? "win" : win ? "lose" : ""}>{b == null ? "–" : row.fmt(b)}</td>
    </tr>
  );
}

const CONTROL_LABELS: Record<string, string> = {
  beacon: "flashing beacon",
  marked: "marked, no signal",
  none: "unmarked",
  unknown: "control not mapped",
};

function Crossings({ title, items, onShow }: { title: string; items?: Crossing[]; onShow: (p: LngLat) => void }) {
  if (!items?.length) return null;
  return (
    <div className="crossings">
      <h2>{title}</h2>
      <ul>
        {items.map((c, i) => (
          <li key={i}>
            <button type="button" onClick={() => onShow([c.lon, c.lat])}>{c.road}</button>
            <span className="meta">LTS {c.lts} · {CONTROL_LABELS[c.control] ?? c.control}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function GoogleOptions({ options }: { options?: RouteOption[] }) {
  if (!options || options.length < 2) return null;
  return (
    <div className="options">
      <h2>Google's {options.length} routes</h2>
      <p className="small">Ride Calgary is compared with Google's most comfortable option. Times are Google's own.</p>
      <table>
        <thead>
          <tr><th></th><th>Distance</th><th>Time</th><th>Comfortable</th><th>Busy crossings</th></tr>
        </thead>
        <tbody>
          {options.map((o, i) => (
            <tr key={i} className={o.is_compared ? "compared" : ""}>
              <td>{o.is_default ? "Default" : `Option ${i + 1}`}</td>
              <td>{km(o.distance_m)}</td>
              <td>{mins(o.duration_s)}</td>
              <td>{o.comfortable_with_paths_pct == null ? "–" : `${o.comfortable_with_paths_pct}%`}</td>
              <td>{o.busy_crossings}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Legend() {
  return (
    <div className="legend">
      {[1, 2, 3, 4].map((l) => (
        <div key={l}>
          <span className="swatch" style={{ background: LTS_COLORS[l] }} /> LTS {l} · {LTS_LABELS[l]}
        </div>
      ))}
      <div><span className="swatch dashed" /> Google / comparison route</div>
    </div>
  );
}
