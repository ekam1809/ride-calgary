export const LTS_COLORS: Record<number, string> = {
  1: "#1a7f4b", // calm: pathways, protected lanes, quiet streets
  2: "#7cc06f",
  3: "#f0a030",
  4: "#c8302c", // fast, busy roads
};

export const LTS_LABELS: Record<number, string> = {
  1: "Comfortable for all ages",
  2: "Most adults",
  3: "Confident riders",
  4: "High stress",
};

export const INFRA_LABELS: Record<string, string> = {
  protected: "Protected bike lane",
  pathway: "Pathway",
  painted_lane: "Painted bike lane",
  shared_low: "Quiet street",
  mixed: "Mixed traffic",
  sidewalk: "Sidewalk",
  steps: "Stairs",
  unmatched: "Unknown",
};

export const km = (m: number) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m)} m`);
export const mins = (s: number) => `${Math.round(s / 60)} min`;

export const MARKER_COLORS = { origin: "#2563eb", dest: "#111827" };
