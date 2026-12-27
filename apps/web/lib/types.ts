export type CategoryId = "traffic_camera" | "webcam" | "aviation" | "maritime" | "weather" | "satellite" | "infrastructure";
export type Freshness = "current" | "delayed" | "stale" | "reference" | "estimated" | "on_view" | "historical" | "demo";
export type SourceState = "healthy" | "degraded" | "quarantined" | "pending" | "awaiting_credentials" | "disabled";

export interface PointProps {
  id: string; category: CategoryId; subcategory: string; name: string; source_type: string; heading: number | null;
  value: string | null; observed_at: string | null; status: string; freshness: Freshness;
}
export interface ClusterProps { cluster: true; count: number; mix: Partial<Record<CategoryId, number>> }
export interface ObservationFeature {
  type: "Feature"; id: string; geometry: { type: "Point"; coordinates: [number, number] }; properties: PointProps | ClusterProps;
}
export interface ViewportResult {
  type: "FeatureCollection"; features: ObservationFeature[];
  meta: { total: number; counts: Partial<Record<CategoryId, number>>; clustered: boolean; truncated: boolean; generated_at: string; at: string | null; no_history: CategoryId[] };
}
export interface Media { kind: "snapshot" | "hls" | "mp4" | "webrtc" | "link"; label: string; src: string; delivery: "proxy" | "direct" | "link"; refresh_sec?: number; observed_at?: string }
export interface Observation {
  id: string; source_id: string; source_type: "stream" | "snapshot" | "track" | "static_location"; category: CategoryId; subcategory: string;
  subcategory_label: string | null; name: string; latitude: number; longitude: number; heading: number | null; altitude: number | null;
  observed_at: string | null; last_seen: string; refresh_interval_sec: number | null; attribution_url: string | null; license_tier: string;
  availability_status: string; freshness: Freshness; metadata: Record<string, unknown>; media: Media[]; has_track: boolean;
  source: { id: string; name: string; organization: string; homepage: string | null; license_name: string; license_url: string | null;
    attribution_text: string; attribution_url: string | null; notes: string | null; state: SourceState | null; last_success_at: string | null };
}
export interface TrackPoint { observed_at: string; latitude: number; longitude: number; altitude: number | null; heading: number | null; speed: number | null; data?: Record<string, number | string> | null }
export interface Track { id: string; kind: "recorded" | "estimated"; points: TrackPoint[]; retention_hours: number; gap_sec: number }
export interface Category {
  id: CategoryId; label: string; count: number; latest_observation: string | null;
  subcategories: { id: string; label: string; count: number }[];
  sources: { id: string; name: string; state: SourceState; last_success_at: string | null }[];
}
export interface SearchResult {
  kind: "coordinates" | "city" | "country" | "observation" | "source" | "saved"; id?: string; name: string; detail: string | null;
  category?: CategoryId; subcategory?: string; latitude?: number; longitude?: number; bbox?: number[] | null; zoom?: number;
}
export interface Source {
  id: string; name: string; organization: string; category: CategoryId; homepage: string | null; api_endpoint: string; docs_url: string | null;
  auth: string; license_name: string; license_url: string | null; license_tier: string; terms_url: string | null; attribution_text: string;
  attribution_url: string | null; rate_limit: string | null; update_frequency: string | null; coverage: string | null; coverage_bbox: number[] | null;
  data_format: string | null; redistribution: boolean; media_policy: string; interval_sec: number; enabled: boolean; notes: string | null;
  state: SourceState; last_success_at: string | null; last_records: number; observations: number;
}
export interface Statistics {
  observations: number; sources_reporting: number; last_hour: { runs: number; errors: number; upserted: number; last_success: string | null };
  history: { oldest: string | null; newest: string | null }; sources: Partial<Record<SourceState, number>>; generated_at: string;
}
export interface TimelineData {
  hours: number; bucket_sec: number; generated_at: string; categories: Partial<Record<CategoryId, [number, number][]>>;
  retention_hours: number; no_history: CategoryId[]; computed: CategoryId[];
}
export const isCluster = (p: PointProps | ClusterProps): p is ClusterProps => "cluster" in p;
