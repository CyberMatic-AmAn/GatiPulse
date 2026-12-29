import type {
  AlertItem,
  CorridorEvent,
  Junction,
  JunctionCreatePayload,
  JunctionUpdatePayload,
  TelemetryHistoryResponse,
  VideoUploadResponse,
} from "@/types/gatipulse";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export const WS_BASE_URL = (
  process.env.NEXT_PUBLIC_WS_URL ||
  API_BASE_URL.replace(/^http/i, "ws")
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // keep HTTP status fallback
    }
    throw new ApiError(detail, res.status);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export function fetchJunctions(): Promise<Junction[]> {
  return requestJson<Junction[]>("/api/junctions");
}

export function fetchJunction(id: number): Promise<Junction> {
  return requestJson<Junction>(`/api/junctions/${id}`);
}

export function createJunction(payload: JunctionCreatePayload): Promise<Junction> {
  return requestJson<Junction>("/api/junctions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateJunction(
  id: number,
  payload: JunctionUpdatePayload
): Promise<Junction> {
  return requestJson<Junction>(`/api/junctions/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteJunction(id: number): Promise<void> {
  return requestJson<void>(`/api/junctions/${id}`, {
    method: "DELETE",
  });
}

export function fetchJunctionHistory(
  id: number,
  limit = 60
): Promise<TelemetryHistoryResponse> {
  return requestJson<TelemetryHistoryResponse>(
    `/api/junctions/${id}/history?limit=${limit}`
  );
}

export function fetchAlerts(acknowledged?: boolean): Promise<AlertItem[]> {
  const params = new URLSearchParams({ limit: "100" });
  if (acknowledged !== undefined) {
    params.set("acknowledged", String(acknowledged));
  }
  return requestJson<AlertItem[]>(`/api/alerts?${params.toString()}`);
}

export function acknowledgeAlertApi(
  alertId: number,
  acknowledgedBy: string,
  dispatchNote?: string
): Promise<AlertItem> {
  return requestJson<AlertItem>(`/api/alerts/${alertId}/ack`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      acknowledged_by: acknowledgedBy,
      dispatch_note: dispatchNote || null,
    }),
  });
}

export function fetchCorridors(): Promise<CorridorEvent[]> {
  return requestJson<CorridorEvent[]>("/api/corridors");
}

export function triggerCorridorApi(payload: {
  origin_junction_id: number;
  downstream_junction_ids: number[];
  priority_approach: string;
  vehicle_class?: string;
  ttl_seconds?: number;
}): Promise<CorridorEvent> {
  return requestJson<CorridorEvent>("/api/corridor/trigger", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function clearCorridorApi(
  corridorId: string
): Promise<{ corridor_id: string; active: boolean }> {
  return requestJson<{ corridor_id: string; active: boolean }>(
    `/api/corridor/${encodeURIComponent(corridorId)}/clear`,
    { method: "POST" }
  );
}

export async function uploadVideoClipApi(
  junctionId: number,
  file: File,
  loop = false
): Promise<VideoUploadResponse> {
  const form = new FormData();
  form.append("junction_id", String(junctionId));
  form.append("loop", String(loop));
  form.append("file", file);

  const res = await fetch(`${API_BASE_URL}/api/video/upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    let detail = `Video upload failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore parse failure
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as VideoUploadResponse;
}

export function getJunctionFrameUrl(
  junctionId: number,
  frameIndex: number
): string {
  return `${API_BASE_URL}/api/junctions/${junctionId}/frame?f=${frameIndex}`;
}
