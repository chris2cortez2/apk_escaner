// Cola local (IndexedDB) de fotos capturadas. Permite capturar sin Internet y sincronizar después.
// Cada elemento lleva un client_request_id: si un envío se repite, el servidor devuelve el mismo documento.
import { api, ApiError, supabase, type Job } from "@alby/shared-ui";

export type QueueStatus = "pending" | "uploading" | "sent" | "error";
export type QueueItem = {
  id: string;                 // client_request_id
  blob: Blob;
  mime: "image/jpeg";
  sha256: string;
  size: number;
  capturedAt: string;
  status: QueueStatus;
  storageKey?: string;
  documentId?: string;
  jobId?: string;
  error?: string;
};

const DB = "alby-smartscan";
const STORE = "queue";

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE, { keyPath: "id" });
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

async function tx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  return new Promise((resolve, reject) => {
    const req = fn(db.transaction(STORE, mode).objectStore(STORE));
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export const listQueue = () => tx<QueueItem[]>("readonly", (s) => s.getAll() as IDBRequest<QueueItem[]>)
  .then((items) => items.sort((a, b) => b.capturedAt.localeCompare(a.capturedAt)));
export const putItem = (item: QueueItem) => tx("readwrite", (s) => s.put(item));
export const removeItem = (id: string) => tx("readwrite", (s) => s.delete(id));

let running: Promise<void> | null = null;
const API_UPLOAD = "via-api";   // marca: la foto se envía a la API (Drive), no al bucket

/** Envía los pendientes en orden. Un solo envío a la vez aunque se llame varias veces. */
export function syncQueue(onChange?: () => void): Promise<void> {
  if (!running) running = doSync(onChange).finally(() => { running = null; });
  return running;
}

async function doSync(onChange?: () => void) {
  for (const item of await listQueue()) {
    if (item.status === "sent") continue;
    try {
      await putItem({ ...item, status: "uploading", error: undefined }); onChange?.();
      let { storageKey } = item;
      if (!storageKey) {
        const u = await api<{ mode: "direct" | "api"; storage_key: string; upload_url: string; token: string | null }>(
          "/documents/upload-url", { method: "POST", body: JSON.stringify({ mime_type: item.mime, client_request_id: item.id }) });
        if (u.mode === "api") {
          storageKey = API_UPLOAD;
        } else {
          if (!u.upload_url.startsWith("memory://")) {   // memory:// = backend de desarrollo sin Supabase
            const { error } = await supabase.storage.from("documents").uploadToSignedUrl(u.storage_key, u.token ?? "", item.blob,
              { contentType: item.mime });
            if (error) throw new Error(`Subida fallida: ${error.message}`);
          }
          storageKey = u.storage_key;
        }
        await putItem({ ...item, status: "uploading", storageKey });
      }
      let doc: { id: string };
      if (storageKey === API_UPLOAD) {
        // La organización guarda las fotos en Google Drive: la foto pasa por el servidor, que tiene el permiso.
        // Si se repite tras un corte, el servidor reconoce el client_request_id y no duplica.
        const form = new FormData();
        form.append("file", item.blob, `${item.id}.jpg`);
        form.append("client_request_id", item.id);
        form.append("sha256", item.sha256);
        form.append("captured_at", item.capturedAt);
        doc = await api<{ id: string }>("/documents/upload-file", { method: "POST", body: form });
      } else {
        doc = await api<{ id: string }>("/documents/upload", { method: "POST", body: JSON.stringify({
          storage_key: storageKey, sha256: item.sha256, mime_type: item.mime, size_bytes: item.size,
          client_request_id: item.id, captured_at: item.capturedAt }) });
      }
      const job = await api<Job>(`/documents/${doc.id}/process`, { method: "POST", idempotencyKey: `proc-${item.id}` })
        .catch((e: ApiError) => { if (e.code === "invalid_state") return null; throw e; });
      await putItem({ ...item, status: "sent", storageKey, documentId: doc.id, jobId: job?.id });
    } catch (e) {
      const err = e as ApiError;
      if (err.code === "duplicate_document") {
        await putItem({ ...item, status: "sent", documentId: String(err.details?.document_id ?? ""),
          error: "Esta foto ya estaba registrada" });
      } else {
        await putItem({ ...item, status: err.code === "network_error" ? "pending" : "error", error: err.message });
        if (err.code === "network_error") break;   // sin conexión: se reintenta al volver Internet
      }
    }
    onChange?.();
  }
}
