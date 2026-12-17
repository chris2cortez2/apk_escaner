import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  api, API_URL, AuthGate, AuthProvider, go, OrderDetail, OrdersScreen, ReviewScreen, STATUS_LABEL, useAuth, useRoute,
  type DocumentRow, type Results,
} from "@alby/shared-ui";
import { quickQuality, sha256, takePhoto } from "./capture";
import { setupGoogleLogin } from "./googleLogin";
import { listQueue, putItem, removeItem, syncQueue, type QueueItem } from "./queue";
import "./mobile.css";

function useQueue() {
  const [items, setItems] = useState<QueueItem[]>([]);
  const refresh = useCallback(() => { listQueue().then(setItems); }, []);
  const sync = useCallback(() => syncQueue(refresh).then(refresh), [refresh]);
  useEffect(() => {
    refresh(); sync();
    window.addEventListener("online", sync);
    return () => window.removeEventListener("online", sync);
  }, [refresh, sync]);
  return { items, refresh, sync };
}

const Q_LABEL = { pending: "Esperando conexión", uploading: "Enviando…", sent: "Enviado", error: "Error" };

function Home({ queue }: { queue: ReturnType<typeof useQueue> }) {
  const { me } = useAuth();
  const [docs, setDocs] = useState<DocumentRow[] | null>(null);
  useEffect(() => { api<{ items: DocumentRow[] }>("/documents?mine=true&limit=20").then((r) => setDocs(r.items)).catch(() => setDocs(null)); }, [queue.items.length]);
  const waiting = queue.items.filter((i) => i.status !== "sent").length;
  return (
    <div className="stack">
      <p>Hola, {me?.full_name}</p>
      <button className="primary big" onClick={() => go("/scan")}>Nuevo escaneo</button>
      {waiting > 0 && (
        <div className="card warn">
          {waiting} foto(s) sin enviar. <button onClick={queue.sync}>Enviar ahora</button> <a href="#/queue">Ver cola</a>
        </div>)}
      <h3>Mis documentos recientes</h3>
      {docs === null ? <p className="hint">Sin conexión: se mostrarán al volver Internet.</p> :
        docs.length === 0 ? <p className="hint">Todavía no enviaste documentos.</p> :
        docs.map((d) => (
          <a key={d.id} className="card row" href={`#/doc/${d.id}`}>
            <span>{new Date(d.created_at).toLocaleString("es")}</span>
            <span className={`badge s-${d.status}`}>{STATUS_LABEL[d.status]}</span>
            {d.order_number && <span>Nº {d.order_number}</span>}
          </a>))}
    </div>
  );
}

function Scan({ queue }: { queue: ReturnType<typeof useQueue> }) {
  const [photo, setPhoto] = useState<{ blob: Blob; url: string; warn: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function capture() {
    setError(null);
    try {
      const blob = await takePhoto();
      if (!blob) return;
      const q = await quickQuality(blob);
      const warn = [q.dark && "La foto parece oscura.", q.blurry && "La foto parece movida o desenfocada."].filter(Boolean) as string[];
      setPhoto({ blob, url: URL.createObjectURL(blob), warn });
    } catch (e) { setError((e as Error).message || "No se pudo abrir la cámara"); }
  }
  async function accept() {
    if (!photo) return;
    setBusy(true);
    const id = crypto.randomUUID();
    await putItem({ id, blob: photo.blob, mime: "image/jpeg", sha256: await sha256(photo.blob), size: photo.blob.size,
      capturedAt: new Date().toISOString(), status: "pending" });
    URL.revokeObjectURL(photo.url); setPhoto(null); setBusy(false);
    queue.refresh(); queue.sync(); go("/queue");
  }
  if (photo) return (
    <div className="stack">
      <img className="preview" src={photo.url} alt="Vista previa" />
      {photo.warn.map((w) => <p key={w} className="card warn">{w} Conviene repetirla.</p>)}
      <p className="hint">Comprueba que se vean las cuatro esquinas del formulario y que nada tape la tabla.</p>
      <div className="row2">
        <button onClick={() => { URL.revokeObjectURL(photo.url); setPhoto(null); }}>Repetir</button>
        <button className="primary" disabled={busy} onClick={accept}>Usar foto</button>
      </div>
    </div>);
  return (
    <div className="stack">
      <ul className="tips">
        <li>Apoya la orden sobre una superficie plana y de color liso.</li>
        <li>Encuadra la hoja completa: las <strong>cuatro esquinas</strong> deben verse.</li>
        <li>Buena luz, sin sombras ni reflejos; quita bolígrafos u objetos de encima.</li>
        <li>Sostén el teléfono paralelo a la hoja.</li>
      </ul>
      <button className="primary big" onClick={capture}>Abrir cámara</button>
      {error && <p className="error">{error}</p>}
      <p className="hint">La foto se guarda en el teléfono y se envía cuando haya Internet.</p>
    </div>);
}

function Queue({ queue }: { queue: ReturnType<typeof useQueue> }) {
  const [urls, setUrls] = useState<Record<string, string>>({});
  useEffect(() => {
    const m: Record<string, string> = {};
    queue.items.forEach((i) => { m[i.id] = URL.createObjectURL(i.blob); });
    setUrls(m);
    return () => Object.values(m).forEach(URL.revokeObjectURL);
  }, [queue.items]);
  async function remove(i: QueueItem) {
    if (i.status !== "sent" && !window.confirm("Esta foto aún no se envió. ¿Eliminarla del teléfono?")) return;
    await removeItem(i.id); queue.refresh();
  }
  return (
    <div className="stack">
      <button onClick={queue.sync}>Enviar pendientes</button>
      {queue.items.length === 0 && <p className="hint">No hay fotos en el teléfono.</p>}
      {queue.items.map((i) => (
        <div key={i.id} className="card row">
          {urls[i.id] && <img className="thumb" src={urls[i.id]} alt="" />}
          <div className="grow">
            <div>{new Date(i.capturedAt).toLocaleString("es")}</div>
            <div className={`qs q-${i.status}`}>{Q_LABEL[i.status]}</div>
            {i.error && <div className="hint">{i.error}</div>}
          </div>
          {i.documentId && <button onClick={() => go(`/doc/${i.documentId}`)}>Ver</button>}
          <button onClick={() => remove(i)}>Quitar</button>
        </div>))}
    </div>);
}

function Doc({ id }: { id: string }) {
  const [status, setStatus] = useState<string | null>(null);
  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const r = await api<Results>(`/documents/${id}/results`);
        if (stop) return;
        setStatus(r.document.status);
        if (r.document.status === "queued" || r.document.status === "processing") setTimeout(tick, 3000);
      } catch { if (!stop) setTimeout(tick, 5000); }
    };
    tick();
    return () => { stop = true; };
  }, [id]);
  if (!status || status === "queued" || status === "processing")
    return <div className="center"><div className="spinner" /><p>Procesando el documento…</p></div>;
  return <ReviewScreen docId={id} onConfirmed={(o) => go(`/history/${o}`)} />;
}

function Settings() {
  const { me, signOut } = useAuth();
  return (
    <div className="stack">
      <p>{me?.full_name} · {me?.role}</p>
      <p className="hint">Servidor: {API_URL}</p>
      <div className="card">
        <strong>Sin conexión</strong>
        <p className="hint">Puedes capturar y guardar fotos sin Internet. El reconocimiento, la revisión y la
          confirmación necesitan conexión con el servidor.</p>
      </div>
      <button onClick={signOut}>Cerrar sesión</button>
    </div>);
}

function App() {
  const queue = useQueue();
  const [page = "home", id] = useRoute();
  const tabs: [string, string][] = [["home", "Inicio"], ["scan", "Escanear"], ["queue", "Cola"], ["history", "Historial"], ["settings", "Ajustes"]];
  const pending = queue.items.filter((i) => i.status !== "sent").length;
  return (
    <div className="mobile">
      <header><strong>ALBY SmartScan</strong>{!navigator.onLine && <span className="offline">Sin conexión</span>}</header>
      <main>
        {page === "home" && <Home queue={queue} />}
        {page === "scan" && <Scan queue={queue} />}
        {page === "queue" && <Queue queue={queue} />}
        {page === "doc" && id && <Doc id={id} />}
        {page === "history" && (id ? <OrderDetail id={id} /> : <OrdersScreen base="/history" />)}
        {page === "settings" && <Settings />}
      </main>
      <nav>{tabs.map(([k, label]) => (
        <a key={k} href={`#/${k}`} className={page === k ? "active" : ""}>
          {label}{k === "queue" && pending > 0 && <span className="dot">{pending}</span>}
        </a>))}
      </nav>
    </div>);
}

setupGoogleLogin();
createRoot(document.getElementById("root")!).render(
  <StrictMode><AuthProvider><AuthGate title="ALBY SmartScan"><App /></AuthGate></AuthProvider></StrictMode>,
);
