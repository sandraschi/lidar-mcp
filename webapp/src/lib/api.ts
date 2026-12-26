// Typed REST client for the lidar-mcp web backend (11228).
// Dev (Vite 11227): relative URLs go through the dev proxy.
// Production (Tauri webview at tauri://localhost, or a served build): the
// backend is addressed by absolute URL. native/build.ps1 bakes the installed
// app's own port in via VITE_API_BASE; a plain build uses the dev backend.
// Chat NEVER touches providers directly — always POST /api/llm/chat.

const viteEnv = (import.meta as unknown as { env?: { DEV?: boolean; VITE_API_BASE?: string } }).env;
const BACKEND_URL = viteEnv?.VITE_API_BASE || "http://127.0.0.1:11228";
export const API_BASE = viteEnv?.DEV ? "" : BACKEND_URL;
export const API_PORT = new URL(BACKEND_URL).port;

export function apiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_BASE}${path}`;
}

export interface ScanPoint {
  angle_deg: number;
  distance_mm: number;
  quality: number;
  is_valid: boolean;
  is_sync: boolean;
}

export interface ScanData {
  point_count: number;
  valid_count: number;
  duration_ms: number;
  points: ScanPoint[];
}

export interface ApiResult<T> {
  success: boolean;
  message: string;
  data: T;
}

export interface StreamFrame {
  seq: number;
  ts: number;
  rpm: number;
  point_count: number;
  valid_count: number;
  points: ScanPoint[];
}

export interface SessionMeta {
  session_id: string;
  saved_at?: string;
  note: string;
  port: string;
  duration_ms: number;
  frames: number;
  points: number;
  valid_points: number;
  avg_rpm: number;
}

export interface SessionDoc extends SessionMeta {
  frames_data: StreamFrame[];
}

export interface ZoneDef {
  name: string;
  angle_min: number;
  angle_max: number;
  dist_min_mm: number;
  dist_max_mm: number;
}

export interface ZoneState {
  name: string;
  state: "present" | "clear";
  distance_mm: number | null;
  angle_deg: number | null;
  points: number;
}

// The desktop window opens seconds before its backend answers. Reads made in that
// time wait for it instead of leaving the first page on an error.
const STARTUP_MS = 45000;

async function fetchWhenUp(path: string, init: RequestInit): Promise<Response> {
  for (;;) {
    try {
      return await fetch(apiUrl(path), init);
    } catch (e) {
      if (init.method || performance.now() > STARTUP_MS) throw e;
      await new Promise((r) => setTimeout(r, 1000));
    }
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<ApiResult<T>> {
  const resp = await fetchWhenUp(path, {
    headers: { "content-type": "application/json" },
    ...init,
  });
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  return (await resp.json()) as ApiResult<T>;
}

export const api = {
  health: () => fetch(apiUrl("/api/health")).then((r) => r.json()),
  status: () => fetch(apiUrl("/api/status")).then((r) => r.json()),
  dashboard: () =>
    req<{ kpis: { name: string; value: string | number; hint: string }[] }>("/api/dashboard"),
  ports: () =>
    req<{ ports: { port: string; description: string; vid_pid: string }[] }>("/api/ports"),
  tools: () =>
    req<{
      tools: {
        name: string;
        summary: string;
        docstring: string;
        parameters: { name: string; default: string | null }[];
        portmanteau: boolean;
      }[];
    }>("/api/tools"),
  skills: () =>
    req<{ skills: { name: string; source: string; markdown: string }[] }>("/api/skills"),
  logs: () =>
    req<{
      logs: { ts: string; level: string; logger: string; message: string }[];
    }>("/api/logs"),
  scan: (timeout_s = 3.0, port = "") =>
    req<ScanData>("/api/scan", {
      method: "POST",
      body: JSON.stringify({ timeout_s, port }),
    }),
  scans: () =>
    req<{
      scans: {
        scan_id: string;
        saved_at: string;
        note: string;
        point_count: number;
        valid_count: number;
      }[];
    }>("/api/scans"),
  saveScan: (note: string, timeout_s = 3.0, port = "") =>
    req<ScanData & { scan_id: string; saved_at: string }>("/api/scans/save", {
      method: "POST",
      body: JSON.stringify({ note, timeout_s, port }),
    }),
  map: (body: {
    source: string;
    format: string;
    grid_size?: number;
    range_max_mm?: number;
    timeout_s?: number;
  }) =>
    req<{
      svg?: string;
      grid?: {
        grid_size: number;
        cell_mm: number;
        range_max_mm: number;
        occupied_count: number;
        rows: string[];
      };
      point_count: number;
      valid_count: number;
      range_max_mm: number;
    }>("/api/map", {
      method: "POST",
      body: JSON.stringify({
        grid_size: 100,
        range_max_mm: 0,
        timeout_s: 3.0,
        ...body,
      }),
    }),
  diff: (body: { scan_a: string; scan_b: string; sector_deg?: number; tolerance_mm?: number }) =>
    req<{
      scan_a: string;
      scan_b: string;
      sector_deg: number;
      tolerance_mm: number;
      changed_count: number;
      changed: {
        sector_deg: number;
        scan_a_mm: number | null;
        scan_b_mm: number | null;
        delta_mm: number | null;
      }[];
    }>("/api/diff", { method: "POST", body: JSON.stringify(body) }),
  companions: () =>
    req<{
      companions: {
        id: string;
        label: string;
        repo: string;
        health_url: string;
        dashboard_url: string;
        mount: string;
        status: string;
      }[];
    }>("/api/companions"),
  companion: (id: string) =>
    req<{
      online: boolean;
      planned?: boolean;
      latency_ms: number | null;
      detail: unknown;
    }>(`/api/companions/${id}`),
  llmDiscover: () => req<{ providers: LlmProvider[] }>("/api/llm/discover"),
  llmProviders: () => req<{ providers: LlmProvider[] }>("/api/llm/providers"),
  llmModels: (provider: string) =>
    req<{ models: string[]; source: string }>(
      `/api/llm/models?provider=${encodeURIComponent(provider)}`,
    ),
  llmGpus: () => req<{ gpus: { index: number; name: string; vramMb: number }[] }>("/api/llm/gpus"),
  llmOnboarding: () =>
    req<{
      ready: boolean;
      recommended_path: string;
      facts: string[];
      locals: string[];
      clouds_keyed: string[];
    }>("/api/llm/onboarding"),
  llmChat: (provider: string, model: string, messages: { role: string; content: string }[]) =>
    req<{ reply: string }>("/api/llm/chat", {
      method: "POST",
      body: JSON.stringify({ provider, model, messages }),
    }),
  llmKeys: () => req<{ keys_configured: Record<string, boolean> }>("/api/settings/llm"),
  llmSetKey: (provider: string, api_key: string) =>
    req<{ keys_configured: Record<string, boolean> }>("/api/settings/llm", {
      method: "POST",
      body: JSON.stringify({ provider, api_key }),
    }),
  llmClearKey: (provider: string) =>
    fetch(apiUrl(`/api/settings/llm/key?provider=${encodeURIComponent(provider)}`), {
      method: "DELETE",
    }).then((r) => r.json()),
  streamUrl: () => apiUrl("/api/stream"),
  sessions: () => req<{ sessions: SessionMeta[] }>("/api/sessions"),
  session: (id: string) => req<SessionDoc>(`/api/sessions/${encodeURIComponent(id)}`),
  recordStart: (duration_s = 0, note = "") =>
    req<{ session_id: string }>("/api/sessions/record", {
      method: "POST",
      body: JSON.stringify({ duration_s, note }),
    }),
  recordStop: () => req<SessionMeta>("/api/sessions/stop", { method: "POST", body: "{}" }),
  sessionExportUrl: (id: string, fmt: string) =>
    apiUrl(`/api/sessions/${encodeURIComponent(id)}/export?format=${fmt}`),
  zones: () => req<{ zones: ZoneDef[] }>("/api/zones"),
  saveZone: (zone: ZoneDef) =>
    req<{ zone: ZoneDef; zones: ZoneDef[] }>("/api/zones", {
      method: "POST",
      body: JSON.stringify(zone),
    }),
  deleteZone: (name: string) =>
    req<{ zones: ZoneDef[] }>(`/api/zones/${encodeURIComponent(name)}`, { method: "DELETE" }),
  checkZones: (zone = "") =>
    req<{ port: string; zones: ZoneState[]; point_count: number }>("/api/zones/check", {
      method: "POST",
      body: JSON.stringify({ zone }),
    }),
};

export interface LlmProvider {
  id: string;
  label: string;
  kind: "local" | "cloud";
  base_url: string;
  needs_key: boolean;
  key_env: string;
  configured: boolean;
  detected?: boolean;
  models?: string[];
  loaded?: string[];
}

// Backend health with exponential backoff (1s, 2s, 4s, 8s, 16s cap).
export async function waitForBackend(
  onState: (ok: boolean, attempt: number) => void,
): Promise<void> {
  const delays = [1000, 2000, 4000, 8000, 16000];
  for (let i = 0; i < delays.length; i++) {
    try {
      const h = await api.health();
      if (h.status === "ok") {
        onState(true, i);
        return;
      }
    } catch {
      onState(false, i);
    }
    await new Promise((r) => setTimeout(r, delays[i]));
  }
  onState(false, delays.length);
}
