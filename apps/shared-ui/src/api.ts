// Cliente de la API compartido por el panel web y la app Android.
// Solo usa variables públicas VITE_*: ningún secreto vive en el frontend ni en la APK.
import { createClient } from "@supabase/supabase-js";

// Configuración del servidor: valores de compilación (VITE_*) o, si el usuario los cambió en la pantalla
// de inicio, los guardados en el dispositivo. Son datos públicos (URL y clave anon), nunca secretos.
export type ServerConfig = { apiUrl: string; supabaseUrl: string; supabaseAnonKey: string };
const CONFIG_KEY = "alby.server";
function readConfig(): ServerConfig {
  const env: ServerConfig = {
    apiUrl: (import.meta.env.VITE_API_URL as string) || "http://localhost:8000/api/v1",
    supabaseUrl: (import.meta.env.VITE_SUPABASE_URL as string) || "http://localhost:54321",
    supabaseAnonKey: (import.meta.env.VITE_SUPABASE_ANON_KEY as string) || "public-anon-key-not-configured",
  };
  // config.js (editable después de compilar, sin Node) > variables de compilación
  const file = (window as unknown as { ALBY_CONFIG?: Partial<ServerConfig> }).ALBY_CONFIG ?? {};
  const clean = (o: Partial<ServerConfig> | null) => Object.fromEntries(Object.entries(o ?? {}).filter(([, v]) => !!v));
  let saved: Partial<ServerConfig> | null = null;
  try { saved = JSON.parse(localStorage.getItem(CONFIG_KEY) ?? "null"); } catch { saved = null; }
  return { ...env, ...clean(file), ...clean(saved) };
}
export const serverConfig = readConfig();
export function saveServerConfig(cfg: ServerConfig) {
  localStorage.setItem(CONFIG_KEY, JSON.stringify(cfg));
  window.location.reload();
}
export const API_URL = serverConfig.apiUrl.replace(/\/$/, "");
// PKCE: el inicio con Google vuelve con ?code=... y supabase-js lo canjea por la sesión.
export const supabase = createClient(serverConfig.supabaseUrl, serverConfig.supabaseAnonKey, {
  auth: { flowType: "pkce", detectSessionInUrl: true, persistSession: true, autoRefreshToken: true },
});

export type Role = "viewer" | "operator" | "supervisor" | "admin";
export const ROLE_RANK: Record<Role, number> = { viewer: 1, operator: 2, supervisor: 3, admin: 4 };
export type Me = { id: string; organization_id: string; full_name: string; role: Role };
export type GoogleAccount = { id: string; email: string; status: "connected" | "error"; use_for_storage: boolean;
  created_at: string };
export type UserRow = { id: string; full_name: string; role: Role; active: boolean; email: string | null;
  created_at: string };
export type Invitation = { id: string; email: string; full_name: string | null; role: Role; created_at: string };
export const ROLE_LABEL: Record<Role, string> = {
  viewer: "Consulta", operator: "Operador", supervisor: "Supervisor", admin: "Administrador" };

export type DocStatus =
  | "uploaded" | "queued" | "processing" | "review_required" | "confirmed" | "synced" | "failed_pending";
export type FieldStatus = "recognized" | "uncertain" | "unrecognized" | "corrected" | "verified";

export type DocumentRow = {
  id: string; status: DocStatus; created_at: string; captured_by: string; last_error: string | null;
  order_id: string | null; order_number: string | null; pending_fields: number;
};
export type Field = {
  id: string; field_key: string; row_index: number; raw_value: string | null; normalized_value: string | null;
  unit: "g_l" | "percent" | null; confidence: number | null; status: FieldStatus; flags: string[];
  crop_url: string | null;
};
export type Results = {
  document: { id: string; status: DocStatus; created_at: string; last_error: string | null };
  original_url: string; processed_url: string | null; fields: Field[]; pending_review: number;
  ai_runs: { id: string; task_type: string; status: string; model: string | null; error: string | null }[];
};
export type FieldDef = {
  key: string; label: string; scope: "header" | "item"; data_type: string; required: boolean; sort_order: number;
};
export type Job = { id: string; type: string; status: "queued" | "running" | "done" | "failed"; attempts: number;
  last_error: string | null };
export type OrderRow = { id: string; order_number: string; order_date: string | null; client: string | null;
  article: string | null; color: string | null; weight_kg: string | null; status: string; confirmed_at: string };
export type OrderItem = { line_no: number; product_id: string | null; product_text: string; lab_qty: string | null;
  lab_unit: string | null; plant_qty_kg: string | null; process_note: string | null; calc_check: string };
export type Order = OrderRow & { bath_l: string | null; pieces: number | null; lot: string | null;
  operator_name: string | null; observations: string | null; items: OrderItem[] };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details: Record<string, unknown> = {}) {
    super(message);
  }
}

export async function api<T>(path: string, init: RequestInit & { idempotencyKey?: string } = {}): Promise<T> {
  const { data } = await supabase.auth.getSession();
  const headers = new Headers(init.headers);
  if (data.session) headers.set("Authorization", `Bearer ${data.session.access_token}`);
  // FormData (fotos) define su propio Content-Type con el separador multipart
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (init.idempotencyKey) headers.set("Idempotency-Key", init.idempotencyKey);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "network_error", "Sin conexión con el servidor");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, body.code ?? "error", body.message ?? "Error", body.details ?? {});
  return body as T;
}

export const STATUS_LABEL: Record<DocStatus, string> = {
  uploaded: "Subido", queued: "En cola", processing: "Procesando", review_required: "Por revisar",
  confirmed: "Confirmado", synced: "Sincronizado", failed_pending: "Pendiente (falló)",
};
export const FIELD_LABEL: Record<FieldStatus, string> = {
  recognized: "Reconocido", uncertain: "Dudoso", unrecognized: "Sin reconocer", corrected: "Corregido",
  verified: "Verificado",
};
export const UNIT_LABEL = { g_l: "g/L", percent: "%" } as const;
