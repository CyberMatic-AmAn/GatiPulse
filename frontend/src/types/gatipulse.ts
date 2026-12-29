export type Language = "en" | "hi";

export type JunctionStatus =
  | "awaiting_feed"
  | "active"
  | "reconnecting"
  | "stream_error"
  | "feed_ended"
  | "model_missing"
  | "paused";

export type CongestionLevel =
  | "UNAVAILABLE"
  | "LOW"
  | "MODERATE"
  | "HIGH"
  | "SEVERE";

export type AlertSeverity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface LaneTelemetry {
  lane: string;
  class_counts: Record<string, number>;
  vehicle_count: number;
  live_pcu: number;
  pcu_density: number;
  pcu_per_10k_px2: number;
  queue_score: number;
  congestion_level: CongestionLevel;
  unique_entered: number;
  unique_exited: number;
  emergency_present: boolean;
  hazard_count: number;
}

export interface SignalRecommendation {
  cycle_length_sec: number;
  min_green_sec: number;
  max_green_sec: number;
  mode: "FIXED_BASELINE" | "ADAPTIVE_PCU" | "EMERGENCY_CORRIDOR_PRIORITY";
  baseline_timings: Record<string, number>;
  recommended_green_splits: Record<string, number>;
  deltas_sec: Record<string, number>;
  recommendation_summary: string;
  emergency_priority_approach?: string | null;
  corridor_id?: string | null;
}

export interface AlertItem {
  id: number;
  junction_id: number;
  alert_type: string;
  severity: AlertSeverity | string;
  lane_approach?: string | null;
  track_id?: number | null;
  vehicle_class?: string | null;
  message_en: string;
  message_hi: string;
  snapshot_b64?: string | null;
  metadata: Record<string, unknown>;
  acknowledged: boolean;
  acknowledged_by?: string | null;
  dispatch_note?: string | null;
  acknowledged_at?: string | null;
  created_at: string;
}

export interface LiveTelemetrySnapshot {
  status: JunctionStatus;
  recorded_at: string | null;
  frame_index: number;
  frame_width?: number;
  frame_height?: number;
  stream_fps: number;
  total_pcu: number;
  overall_congestion_score: number;
  congestion_level: CongestionLevel;
  lanes: Record<string, LaneTelemetry>;
  signal_recommendation: SignalRecommendation | null;
  active_alerts: AlertItem[];
  last_error?: string | null;
}

export interface Junction {
  id: number;
  name: string;
  city_zone?: string | null;
  latitude: number;
  longitude: number;
  video_source?: string | null;
  source_type: string;
  cycle_length_sec: number;
  min_green_sec: number;
  max_green_sec: number;
  baseline_timings: Record<string, number>;
  lane_polygons: Record<string, number[][]>;
  status: JunctionStatus;
  last_error?: string | null;
  created_at: string;
  updated_at: string;
  telemetry: LiveTelemetrySnapshot;
}

export interface CorridorEvent {
  corridor_id: string;
  origin_junction_id: number;
  ordered_junction_ids: number[];
  priority_approach: string;
  trigger_source: string;
  vehicle_class: string;
  active: boolean;
  expires_at: string;
  created_at: string;
  alerts_created: AlertItem[];
}

export interface TelemetryHistoryRecord {
  id: number;
  junction_id: number;
  recorded_at: string;
  frame_index: number;
  stream_fps: number;
  total_pcu: number;
  overall_congestion_score: number;
  congestion_level: string;
  lanes: Record<string, LaneTelemetry>;
  signal_recommendation: SignalRecommendation | null;
}

export interface TelemetryHistoryResponse {
  junction_id: number;
  junction_name: string;
  status: JunctionStatus;
  count: number;
  records: TelemetryHistoryRecord[];
}

export interface WsActiveFeedPayload {
  junction_id: number;
  name: string;
  status: JunctionStatus;
  recorded_at: string;
  frame_index: number;
  stream_fps: number;
  lanes: Record<string, LaneTelemetry>;
  total_pcu: number;
  overall_congestion_score: number;
  congestion_level: CongestionLevel;
  recommended_green_splits: Record<string, number>;
  baseline_timings: Record<string, number>;
  deltas_sec: Record<string, number>;
  advisor_summary: string | null;
  emergency_override: boolean;
  active_alerts: AlertItem[];
}

export interface WsIdleFeedPayload {
  junction_id: number;
  name: string;
  status: JunctionStatus;
  last_error?: string | null;
  active_alerts: AlertItem[];
}

export interface WsTelemetryMessage {
  event: "telemetry_tick";
  server_time: string;
  active_feed_count: number;
  feeds: WsActiveFeedPayload[];
  awaiting_or_idle_junctions: WsIdleFeedPayload[];
}

export interface JunctionCreatePayload {
  name: string;
  city_zone?: string | null;
  latitude: number;
  longitude: number;
  video_source?: string | null;
  cycle_length_sec: number;
  min_green_sec: number;
  max_green_sec: number;
  baseline_timings: Record<string, number>;
  lane_polygons: Record<string, number[][]>;
}

export interface JunctionUpdatePayload {
  name?: string;
  city_zone?: string | null;
  video_source?: string | null;
  cycle_length_sec?: number;
  min_green_sec?: number;
  max_green_sec?: number;
  baseline_timings?: Record<string, number>;
  lane_polygons?: Record<string, number[][]>;
}

export interface VideoUploadResponse {
  junction_id: number;
  status: JunctionStatus;
  filename: string;
  saved_path: string;
  video_fps: number;
  frame_width: number;
  frame_height: number;
  total_frames: number;
  loop: boolean;
}
