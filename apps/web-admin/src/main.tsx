import { StrictMode, useEffect, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  api, AuthGate, AuthProvider, go, OrderDetail, OrdersScreen, ReviewScreen, STATUS_LABEL, useAuth, useRoute,
  type DocumentRow, type DocStatus,
} from "@alby/shared-ui";
import "./admin.css";

const NAV: [string, string, "viewer" | "operator" | "admin"][] = [
  ["dashboard", "Dashboard", "viewer"], ["documents", "Documentos", "viewer"], ["orders", "Órdenes", "viewer"],
  ["catalog", "Catálogo", "operator"], ["fields", "Campos", "viewer"], ["ai", "IA", "admin"],
  ["google", "Cuentas Google", "admin"], ["users", "Usuarios", "admin"],
];

function Dashboard() {
  type D = { documents_by_status: Partial<Record<DocStatus, number>>; orders: { today: number; week: number; total: number };
    pending_proposals: number; item_checks: { mismatch: number; total: number } };
  const [d, setD] = useState<D | null>(null);
  useEffect(() => { api<D>("/dashboard").then(setD).catch(() => setD(null)); }, []);
  if (!d) return <p>Cargando…</p>;
  const tiles: [string, number, string?][] = [
    ["Por revisar", d.documents_by_status.review_required ?? 0, "#/documents?status=review_required"],
    ["En cola o procesando", (d.documents_by_status.queued ?? 0) + (d.documents_by_status.processing ?? 0)],
    ["Fallidos pendientes", d.documents_by_status.failed_pending ?? 0, "#/documents?status=failed_pending"],
    ["Órdenes hoy", d.orders.today], ["Órdenes esta semana", d.orders.week], ["Órdenes totales", d.orders.total],
    ["Insumos propuestos", d.pending_proposals], ["Filas que no cuadran", d.item_checks.mismatch],
  ];
  return <div className="tiles">{tiles.map(([label, n, href]) => (
    <a key={label} className="tile" href={href ?? undefined}><span>{label}</span><strong>{n}</strong></a>))}</div>;
}

function Documents() {
  const status = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("status") ?? "";
  const [rows, setRows] = useState<DocumentRow[] | null>(null);
  useEffect(() => {
    api<{ items: DocumentRow[] }>(`/documents${status ? `?status=${status}` : ""}`).then((r) => setRows(r.items));
  }, [status]);
  return (
    <div>
      <select value={status} onChange={(e) => go(`/documents${e.target.value ? `?status=${e.target.value}` : ""}`)}>
        <option value="">Todos los estados</option>
        {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      {!rows ? <p>Cargando…</p> : (
        <table className="list">
          <thead><tr><th>Fecha</th><th>Capturó</th><th>Estado</th><th>Por revisar</th><th>Orden</th></tr></thead>
          <tbody>{rows.map((d) => (
            <tr key={d.id} className="clickable" onClick={() => go(`/documents/${d.id}`)}>
              <td>{new Date(d.created_at).toLocaleString("es")}</td><td>{d.captured_by}</td>
              <td>{STATUS_LABEL[d.status]}</td><td>{d.pending_fields}</td><td>{d.order_number ?? "—"}</td>
            </tr>))}</tbody>
        </table>)}
    </div>
  );
}

function Catalog() {
  type P = { id: string; name: string; kind: string; category_id: string | null; default_unit: string | null; active: boolean; aliases: string[] };
  type C = { id: string; name: string; active: boolean };
  const { can } = useAuth();
  const [data, setData] = useState<{ categories: C[]; products: P[]; version: number | null } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = () => api<typeof data>("/catalog").then(setData);
  useEffect(() => { load(); }, []);
  async function addProduct(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      await api("/catalog/products", { method: "POST", body: JSON.stringify({
        name: f.get("name"), kind: f.get("kind"), category_id: f.get("category_id") || null,
        default_unit: f.get("unit") || null,
        aliases: String(f.get("aliases") || "").split(",").map((s) => s.trim()).filter(Boolean) }) });
      e.currentTarget?.reset(); setMsg("Producto agregado"); load();
    } catch (err) { setMsg((err as Error).message); }
  }
  async function addCategory(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try { await api("/catalog/categories", { method: "POST", body: JSON.stringify({ name: f.get("name") }) });
      setMsg("Categoría agregada"); load(); } catch (err) { setMsg((err as Error).message); }
  }
  if (!data) return <p>Cargando…</p>;
  const cat = (id: string | null) => data.categories.find((c) => c.id === id)?.name ?? "—";
  return (
    <div>
      <p className="hint">Versión publicada: {data.version ?? "ninguna (se crea al confirmar la primera orden)"}</p>
      {can("admin") && (
        <div className="forms">
          <form onSubmit={addProduct}>
            <input name="name" placeholder="Nombre del insumo o artículo" required />
            <select name="kind"><option value="insumo">Insumo</option><option value="articulo">Artículo</option><option value="color">Color</option></select>
            <select name="category_id"><option value="">Sin categoría</option>{data.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
            <select name="unit"><option value="">Unidad…</option><option value="g_l">g/L</option><option value="percent">%</option></select>
            <input name="aliases" placeholder="Alias separados por coma" />
            <button className="primary">Agregar</button>
          </form>
          <form onSubmit={addCategory}><input name="name" placeholder="Nueva categoría" required /><button>Agregar categoría</button></form>
          {msg && <p className="hint">{msg}</p>}
        </div>)}
      <table className="list">
        <thead><tr><th>Nombre</th><th>Tipo</th><th>Categoría</th><th>Unidad</th><th>Alias</th><th>Activo</th></tr></thead>
        <tbody>{data.products.map((p) => (
          <tr key={p.id}><td>{p.name}</td><td>{p.kind}</td><td>{cat(p.category_id)}</td>
            <td>{p.default_unit === "g_l" ? "g/L" : p.default_unit === "percent" ? "%" : "—"}</td>
            <td>{p.aliases.join(", ")}</td><td>{p.active ? "Sí" : "No"}</td></tr>))}</tbody>
      </table>
    </div>
  );
}

function FieldsConfig() {
  type F = { key: string; label: string; scope: string; data_type: string; required: boolean; visible: boolean };
  const [fields, setFields] = useState<F[]>([]);
  useEffect(() => { api<{ fields: F[] }>("/templates/orden_proceso/fields").then((r) => setFields(r.fields)); }, []);
  return (<div>
    <p className="hint">Plantilla “Orden de Proceso”. La edición de campos y columnas llega en la Fase 5.</p>
    <table className="list"><thead><tr><th>Clave</th><th>Etiqueta</th><th>Zona</th><th>Tipo</th><th>Obligatorio</th></tr></thead>
      <tbody>{fields.map((f) => <tr key={f.key}><td><code>{f.key}</code></td><td>{f.label}</td>
        <td>{f.scope === "header" ? "Encabezado" : "Fila de insumo"}</td><td>{f.data_type}</td><td>{f.required ? "Sí" : "No"}</td></tr>)}</tbody>
    </table></div>);
}

function AIAdmin() {
  type Pr = { id: string; key: string; kind: string; enabled: boolean };
  const [d, setD] = useState<{ external_ai_allowed: boolean; providers: Pr[] } | null>(null);
  useEffect(() => { api<typeof d>("/ai/providers").then(setD); }, []);
  if (!d) return <p>Cargando…</p>;
  return (<div>
    <p>IA externa permitida para la organización: <strong>{d.external_ai_allowed ? "Sí" : "No"}</strong></p>
    <table className="list"><thead><tr><th>Proveedor</th><th>Tipo</th><th>Habilitado</th></tr></thead>
      <tbody>{d.providers.map((p) => <tr key={p.id}><td>{p.key}</td><td>{p.kind === "local" ? "Local" : "Externo"}</td>
        <td>{p.enabled ? "Sí" : "No"}</td></tr>)}</tbody></table>
    <p className="hint">Los motores se instalan y configuran en la Fase 4 (modelo principal, alternativos, umbrales y cuotas).</p>
  </div>);
}

const Pending = ({ text }: { text: string }) => <p className="hint">{text}</p>;

function Shell() {
  const { me, signOut, can } = useAuth();
  const [section = "dashboard", id] = useRoute();
  const page = section.split("?")[0];
  const title = NAV.find(([k]) => k === page)?.[1] ?? "";
  return (
    <div className="shell">
      <nav>
        <strong className="brand">ALBY SmartScan</strong>
        {NAV.filter(([, , r]) => can(r)).map(([k, label]) => (
          <a key={k} href={`#/${k}`} className={page === k ? "active" : ""}>{label}</a>))}
        <span className="who">{me?.full_name} · {me?.role}</span>
        <button onClick={signOut}>Salir</button>
      </nav>
      <main>
        <h2>{id && page === "documents" ? "Revisión del documento" : title}</h2>
        {page === "dashboard" && <Dashboard />}
        {page === "documents" && (id ? <ReviewScreen docId={id} onConfirmed={(o) => go(`/orders/${o}`)} /> : <Documents />)}
        {page === "orders" && (id ? <OrderDetail id={id} /> : <OrdersScreen />)}
        {page === "catalog" && <Catalog />}
        {page === "fields" && <FieldsConfig />}
        {page === "ai" && <AIAdmin />}
        {page === "google" && <Pending text="La conexión de cuentas Google y la sincronización con Sheets se implementan en la Fase 6." />}
        {page === "users" && <Pending text="Por ahora los usuarios se crean en Supabase (Authentication) y se enlazan con el SQL de docs/instalacion.md. La gestión desde el panel llega en la Fase 5." />}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode><AuthProvider><AuthGate title="ALBY SmartScan · Panel"><Shell /></AuthGate></AuthProvider></StrictMode>,
);
