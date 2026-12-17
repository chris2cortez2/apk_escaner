import { useEffect, useState } from "react";
import { api, type Order, type OrderRow } from "../api";
import { go } from "../router";

const ORDER_STATUS: Record<string, string> = { confirmed: "Confirmada", synced: "En Google Sheets", sync_failed: "Error de sincronización" };

export function OrdersScreen({ base = "/orders" }: { base?: string }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<OrderRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const t = setTimeout(() => {
      api<{ items: OrderRow[] }>(`/orders${q ? `?q=${encodeURIComponent(q)}` : ""}`)
        .then((r) => setRows(r.items)).catch((e) => setError(e.message));
    }, 250);
    return () => clearTimeout(t);
  }, [q]);
  return (
    <div>
      <input className="search" placeholder="Buscar por Nº, cliente, artículo o color" value={q}
             onChange={(e) => setQ(e.target.value)} />
      {error && <p className="error">{error}</p>}
      {!rows ? <p>Cargando…</p> : rows.length === 0 ? <p>No hay órdenes confirmadas.</p> : (
        <table className="list">
          <thead><tr><th>Nº</th><th>Fecha</th><th>Cliente</th><th>Artículo</th><th>Color</th><th>Kgs</th><th>Estado</th></tr></thead>
          <tbody>{rows.map((o) => (
            <tr key={o.id} onClick={() => go(`${base}/${o.id}`)} className="clickable">
              <td>{o.order_number}</td><td>{o.order_date ?? "—"}</td><td>{o.client ?? "—"}</td>
              <td>{o.article ?? "—"}</td><td>{o.color ?? "—"}</td><td>{o.weight_kg ?? "—"}</td><td>{ORDER_STATUS[o.status] ?? o.status}</td>
            </tr>))}
          </tbody>
        </table>)}
    </div>
  );
}

export function OrderDetail({ id }: { id: string }) {
  const [o, setO] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<Order>(`/orders/${id}`).then(setO).catch((e) => setError(e.message)); }, [id]);
  if (error) return <p className="error">{error}</p>;
  if (!o) return <p>Cargando…</p>;
  const label = { ok: "Cuadra", mismatch: "No cuadra", no_data: "Sin datos" } as Record<string, string>;
  return (
    <div>
      <h2>Orden Nº {o.order_number}</h2>
      <dl className="summary">
        <dt>Fecha</dt><dd>{o.order_date ?? "—"}</dd><dt>Cliente</dt><dd>{o.client ?? "—"}</dd>
        <dt>Artículo</dt><dd>{o.article ?? "—"}</dd><dt>Color</dt><dd>{o.color ?? "—"}</dd>
        <dt>Kgs</dt><dd>{o.weight_kg ?? "—"}</dd><dt>Baño (L)</dt><dd>{o.bath_l ?? "—"}</dd>
        <dt>Piezas</dt><dd>{o.pieces ?? "—"}</dd><dt>Partida</dt><dd>{o.lot ?? "—"}</dd>
        <dt>Operario</dt><dd>{o.operator_name ?? "—"}</dd><dt>Observaciones</dt><dd>{o.observations ?? "—"}</dd>
      </dl>
      <table className="list">
        <thead><tr><th>#</th><th>Insumo</th><th>Cant. lab</th><th>Unidad</th><th>Planta (kg)</th><th>Proceso</th><th>Cálculo</th></tr></thead>
        <tbody>{o.items.map((i) => (
          <tr key={i.line_no}>
            <td>{i.line_no + 1}</td><td>{i.product_text}{!i.product_id && <em> (no está en catálogo)</em>}</td>
            <td>{i.lab_qty ?? "—"}</td><td>{i.lab_unit === "g_l" ? "g/L" : i.lab_unit === "percent" ? "%" : "—"}</td>
            <td>{i.plant_qty_kg ?? "—"}</td><td>{i.process_note ?? ""}</td>
            <td className={`calc ${i.calc_check}`}>{label[i.calc_check]}</td>
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}
