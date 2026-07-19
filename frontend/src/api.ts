export type LngLat = [number, number];

export interface Summary {
  distance_m: number;
  duration_s: number;
  low_stress_pct: number | null;
  high_stress_m: number;
  lts4_m: number;
  longest_high_stress_m: number;
  network_gaps: number;
  by_lts_m: Record<"1" | "2" | "3" | "4", number>;
  by_infra_m: Record<string, number>;
  unmatched_m: number;
  unmatched_pct: number;
}

export interface Step {
  name: string;
  infra: string;
  lts: number;
  length_m: number;
}

export interface RouteResult {
  profile: string;
  profile_label: string;
  summary: Summary;
  steps: Step[];
  segments: GeoJSON.FeatureCollection;
  coordinates: LngLat[];
  assessment?: Assessment;
}

export interface Crossing {
  road: string;
  lat: number;
  lon: number;
  lts: number;
  control: string;
}

export interface Assessment {
  independent: {
    comfortable_pct: number;
    comfortable_with_paths_pct: number;
    osm_path_pct: number;
    busy_m: number;
    not_rated_pct: number;
    by_category_m: Record<string, number>;
  } | null;
  crossings: {
    busy_unsignalled: number;
    lts3: number;
    lts4: number;
    signalled: number;
    worst_lts: number;
    items: Crossing[];
  };
  worst_lts: number;
}

export interface RouteOption {
  distance_m: number;
  duration_s: number;
  low_stress_pct: number | null;
  high_stress_m: number;
  lts4_m: number;
  comfortable_pct: number | null;
  comfortable_with_paths_pct: number | null;
  busy_m: number | null;
  busy_crossings: number;
  is_default: boolean;
  is_compared: boolean;
}

export interface CompareResult {
  origin: [number, number];
  destination: [number, number];
  straight_line_m: number;
  ours: RouteResult;
  external: {
    provider: "google" | "mock";
    summary: Summary;
    assessment?: Assessment;
    coordinates: LngLat[] | null;
    options: RouteOption[];
    note: string | null;
  };
  diff: Record<string, number>;
}

export interface Health {
  ok: boolean;
  graph_loaded: boolean;
  graph?: Record<string, unknown>;
  error?: string;
  profiles: Record<string, string>;
  google_configured: boolean;
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail ?? `HTTP ${r.status}`);
  return body as T;
}

const pt = (p: LngLat) => `${p[1]},${p[0]}`;

export interface Place {
  label: string;
  point: LngLat;
}

// The area covered by the street network (west, north, east, south).
const SEARCH_VIEWBOX = "-114.31,51.22,-113.76,50.857";

const PARCEL_ADDRESSES = "https://data.calgary.ca/resource/9zvu-p8uz.json";

// Street types as the City's parcel data abbreviates them.
const STREET_TYPES: Record<string, string> = {
  AVENUE: "AV", AVE: "AV", AV: "AV", STREET: "ST", ST: "ST", DRIVE: "DR", DR: "DR", ROAD: "RD", RD: "RD",
  WAY: "WY", WY: "WY", CRESCENT: "CR", CRES: "CR", CR: "CR", PLACE: "PL", PL: "PL", CLOSE: "CL", CL: "CL",
  CIRCLE: "CI", CIR: "CI", CI: "CI", BOULEVARD: "BV", BLVD: "BV", BV: "BV", GREEN: "GR", GRN: "GR", GR: "GR",
  MANOR: "MR", MNR: "MR", MR: "MR", COURT: "CO", CRT: "CO", CT: "CO", CO: "CO", RISE: "RI", RI: "RI",
  PARK: "PA", PA: "PA", TERRACE: "TC", TERR: "TC", TC: "TC", GARDENS: "GD", GDNS: "GD", GD: "GD",
  VIEW: "VW", VW: "VW", HEIGHTS: "HT", HTS: "HT", HT: "HT", GROVE: "GV", GRV: "GV", GV: "GV",
  BAY: "BA", BA: "BA", COMMON: "CM", COMMONS: "CM", CM: "CM", MEWS: "ME", ME: "ME", POINT: "PT", PT: "PT",
  LANDING: "LD", LDG: "LD", LD: "LD", HILL: "HL", HL: "HL", LANE: "LN", LN: "LN", LINK: "LI", LI: "LI",
  SQUARE: "SQ", SQ: "SQ", VILLAS: "VI", VILLA: "VI", VI: "VI", HEATH: "HE", HE: "HE", GATE: "GA", GA: "GA",
  COVE: "CV", CV: "CV", TRAIL: "TR", TRL: "TR", TR: "TR", ROW: "RO", RO: "RO", PATH: "PH", PH: "PH",
  WALK: "WK", WK: "WK", PLAZA: "PZ", PZ: "PZ", PARKWAY: "PY", PKWY: "PY", PY: "PY", ISLAND: "IS", IS: "IS",
};
const QUADRANTS: Record<string, string> = {
  NW: "NW", NE: "NE", SW: "SW", SE: "SE", NORTHWEST: "NW", NORTHEAST: "NE", SOUTHWEST: "SW", SOUTHEAST: "SE",
};

/** Removes what address search can't use: units, postal code, city, "12th" endings. Null if not an address. */
function cleanAddress(query: string): string | null {
  let s = query
    .toUpperCase()
    .replace(/\./g, "")
    .replace(/,/g, " ")
    .replace(/\b[A-Z]\d[A-Z]\s*\d[A-Z]\d\b/g, " ")
    .replace(/\b[A-Z]\d[A-Z]\s*$/g, " ")
    .replace(/\b(ALBERTA|AB|CANADA)\b/g, " ")
    .replace(/\s(UNIT|SUITE|STE|APT|APARTMENT)\s*\S+/g, " ")
    .replace(/\s#\s*\S+/g, " ")
    .replace(/^\s*#\s*\w+\s+/, "")
    .replace(/\b(\d+)(ST|ND|RD|TH)\b/g, "$1")
    .trim();

  // "302-1320 Kensington Rd" has a unit first; "1320-12 Ave" is number then street.
  const dash = s.match(/^(\w+)\s*-\s*(\d+[A-Z]?)\s+(\S+)(.*)$/);
  if (dash) {
    s = dash[3] in STREET_TYPES || dash[3] in QUADRANTS
      ? `${dash[1]} ${dash[2]} ${dash[3]}${dash[4]}`
      : `${dash[2]} ${dash[3]}${dash[4]}`;
  }
  s = s.replace(/[^A-Z0-9 ]/g, " ").replace(/\s+/g, " ").trim();
  return /^\d+[A-Z]? \S/.test(s) ? s : null;
}

/** Builds the LIKE pattern for the City's "1320 12 AV SW" address format. */
function parcelPattern(address: string): string {
  const words = address.replace(/ CALGARY\b.*$/, "").split(" ");
  const quadrant = QUADRANTS[words[words.length - 1]];
  if (quadrant) words.pop();
  const type = words.length > 2 ? STREET_TYPES[words[words.length - 1]] : undefined;
  if (type) words[words.length - 1] = type;
  const base = words.join(" ");
  if (!quadrant) return `${base}%`;
  return type ? `${base} ${quadrant}` : `${base}% ${quadrant}`;
}

async function searchParcels(address: string): Promise<Place[]> {
  const params = new URLSearchParams({
    $select: "address,latitude,longitude",
    $where: `address like '${parcelPattern(address)}'`,
    $order: "address",
    $limit: "5",
  });
  const r = await fetch(`${PARCEL_ADDRESSES}?${params}`);
  if (!r.ok) throw new Error(`Address search failed: HTTP ${r.status}`);
  const rows: { address: string; latitude: string; longitude: string }[] = await r.json();
  const unique = new Map(rows.map((row) => [row.address, row]));
  return [...unique.values()].map((row) => ({
    label: row.address,
    point: [Number(row.longitude), Number(row.latitude)],
  }));
}

/** House numbers go to the City's parcel addresses first, then to map search. */
export async function searchPlaces(query: string): Promise<Place[]> {
  const address = cleanAddress(query);
  if (address) {
    const parcels = await searchParcels(address).catch(() => []);
    if (parcels.length) return parcels;
  }
  return searchMap(address ?? query);
}

/** Search on submit only: Nominatim's usage policy forbids search-as-you-type. */
async function searchMap(query: string): Promise<Place[]> {
  const r = await fetch(
    `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&bounded=1&viewbox=${SEARCH_VIEWBOX}&q=${encodeURIComponent(query)}`,
  );
  if (!r.ok) throw new Error(`Place search failed: HTTP ${r.status}`);
  const rows: { display_name: string; lat: string; lon: string }[] = await r.json();
  return rows.map((row) => ({
    label: row.display_name.split(", ").slice(0, 3).join(", "),
    point: [Number(row.lon), Number(row.lat)],
  }));
}

/** Reads "lat, lon". Returns null if the text isn't coordinates at all. */
export function parseLatLon(text: string): LngLat | "invalid" | null {
  const m = text.match(/^\s*(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\s*$/);
  if (!m) return null;
  const lat = Number(m[1]);
  const lon = Number(m[2]);
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lon, lat] : "invalid";
}

export const api = {
  health: () => get<Health>("/api/health"),
  compare: (a: LngLat, b: LngLat, profile: string) =>
    get<CompareResult>(`/api/compare?from=${pt(a)}&to=${pt(b)}&profile=${encodeURIComponent(profile)}`),
  network: (bbox: [number, number, number, number]) =>
    get<GeoJSON.FeatureCollection>(`/api/network?bbox=${bbox.join(",")}`),
};
