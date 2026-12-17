import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, FIELD_LABEL, STATUS_LABEL, UNIT_LABEL, type Field, type FieldDef, type Results } from "../api";
import { useAuth } from "../auth";
import { checkPlant, expectedPlant, parseBath, parseNum } from "../quantities";

const ITEM_KEYS = ["product", "lab_qty", "lab_unit", "plant_qty_kg", "process_note"] as const;
const ITEM_LABELS: Record<(typeof ITEM_KEYS)[number], string> = {
  product: "Insumo", lab_qty: "Cant. lab", lab_unit: "Unidad", plant_qty_kg: "Cant. planta (kg)", process_note: "Proceso",
};
const shown = (f?: Field) => (f ? (f.normalized_value ?? f.raw_value ?? "") : "");
const isDone = (f?: Field) => !!f && (f.status === "verified" || f.status === "corrected");
const unitText = (u: string | null) => (u === "g_l" || u === "percent" ? UNIT_LABEL[u] : u ?? "");

export function ReviewScreen({ docId, onConfirmed }: { docId: string; onConfirmed?: (orderId: string) => void }) {
  const { can } = useAuth();
  const [res, setRes] = useState<Results | null>(null);
  const [defs, setDefs] = useState<FieldDef[]>([]);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [extraRows, setExtraRows] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [msg, setMsg] = useState<{ kind: "error" | "ok"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [r, t] = await Promise.all([
        api<Results>(`/documents/${docId}/results`),
        api<{ fields: FieldDef[] }>("/templates/orden_proceso/fields"),
      ]);
      setRes(r); setDefs(t.fields); setDraft({}); setExtraRows(0);
    } catch (e) { setMsg({ kind: "error", text: (e as Error).message }); }
  }, [docId]);
  useEffect(() => { load(); }, [load]);

  const byKey = useMemo(() => {
    const m = new Map<string, Field>();
    res?.fields.forEach((f) => m.set(`${f.field_key}:${f.row_index}`, f));
    return m;
  }, [res]);
  const field = (key: string, row = -1) => byKey.get(`${key}:${row}`);
  const val = (key: string, row = -1) => draft[`${key}:${row}`] ?? shown(field(key, row));

  const rowIdx = useMemo(() => {
    const s = new Set<number>((res?.fields ?? []).filter((f) => f.row_index >= 0).map((f) => f.row_index));
    const max = s.size ? Math.max(...s) : -1;
    for (let i = 1; i <= extraRows; i++) s.add(max + i);
    return [...s].sort((a, b) => a - b);
  }, [res, extraRows]);

  const editable = res?.document.status === "review_required";
  const headerDefs = defs.filter((d) => d.scope === "header");
  const kg = parseNum(val("weight_kg"));
  const bath = parseBath(val("bath_l"));

  async function act(key: string, row: number, action: "verify" | "correct" | "illegible") {
    const f = field(key, row);
    const value = val(key, row).trim();
    setBusy(true); setMsg(null);
    try {
      if (!f) {
        if (!value) return;
        await api(`/documents/${docId}/fields`, { method: "POST",
          body: JSON.stringify({ field_key: key, row_index: row, value }) });
      } else {
        const changed = value !== shown(f);
        const a = action === "verify" && changed ? "correct" : action;
        await api(`/documents/${docId}/fields`, { method: "PUT",
          body: JSON.stringify({ fields: [{ id: f.id, action: a, value: a === "correct" ? value : undefined }] }) });
      }
      await load();
    } catch (e) {
      setMsg({ kind: "error", text: e instanceof ApiError ? e.message : "Error al guardar" });
    } finally { setBusy(false); }
  }

  async function confirm() {
    setBusy(true); setMsg(null);
    try {
      const r = await api<{ order_id: string }>(`/documents/${docId}/confirm`, { method: "POST" });
      setMsg({ kind: "ok", text: "Orden confirmada" });
      await load();
      onConfirmed?.(r.order_id);
    } catch (e) {
      const err = e as ApiError;
      const list = (err.details?.fields as string[] | undefined)?.join(", ");
      setMsg({ kind: "error", text: list ? `${err.message}: ${list}` : err.message });
    } finally { setBusy(false); }
  }

  function cell(key: string, row: number, label?: string) {
    const f = field(key, row);
    const id = `${key}:${row}`;
    const status = f?.status ?? "unrecognized";
    const illegible = f?.flags.includes("illegible");
    return (
      <div className={`field st-${status}`} key={id}>
        {label && <span className="label">{label}</span>}
        {f?.crop_url && <img className="crop" src={f.crop_url} alt={`Recorte de ${label ?? key}`} />}
        {key === "lab_unit" ? (
          <select disabled={!editable || busy} value={({ g_l: "g/L", percent: "%" } as Record<string, string>)[val(key, row)] ?? val(key, row)}
                  onChange={(e) => setDraft({ ...draft, [id]: e.target.value })}>
            <option value="">—</option><option value="g/L">g/L</option><option value="%">%</option>
          </select>
        ) : (
          <input disabled={!editable || busy} value={illegible ? "" : val(key, row)}
                 placeholder={illegible ? "Ilegible" : ""} inputMode={/qty|kg|_l$|pieces/.test(key) ? "decimal" : "text"}
                 onChange={(e) => setDraft({ ...draft, [id]: e.target.value })} />
        )}
        <span className={`chip st-${status}`} title={f?.confidence != null ? `confianza del motor: ${f.confidence}` : ""}>
          {illegible ? "Ilegible" : FIELD_LABEL[status]}
        </span>
        {editable && (
          <span className="actions">
            <button disabled={busy} title="Confirmar valor" onClick={() => act(key, row, "verify")}>
              {draft[id] !== undefined && draft[id] !== shown(f) ? "Guardar" : "✓"}
            </button>
            {f && !isDone(f) && <button disabled={busy} title="Marcar ilegible" onClick={() => act(key, row, "illegible")}>Ilegible</button>}
          </span>
        )}
      </div>
    );
  }

  if (!res) return <p className="center">{msg?.text ?? "Cargando…"}</p>;
  return (
    <div className="review">
      <div className="review-bar">
        <strong>{STATUS_LABEL[res.document.status]}</strong>
        <span>{res.pending_review} campos por revisar</span>
        {res.ai_runs.some((r) => r.status === "skipped") &&
          <span className="hint">Sin motores de IA activos: completa los campos a mano.</span>}
        <button onClick={load} disabled={busy}>Actualizar</button>
        {can("supervisor") && editable &&
          <button className="primary" disabled={busy || res.pending_review > 0} onClick={confirm}>Confirmar orden</button>}
      </div>
      {msg && <p className={msg.kind} role="status">{msg.text}</p>}
      <div className="review-body">
        <section className="viewer">
          <div className="zoom">
            <button onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>−</button>
            <span>{Math.round(zoom * 100)}%</span>
            <button onClick={() => setZoom((z) => Math.min(4, z + 0.25))}>+</button>
          </div>
          <div className="viewport">
            <img src={res.processed_url ?? res.original_url} alt="Documento" style={{ width: `${zoom * 100}%` }} />
          </div>
        </section>
        <section className="fields">
          <h3>Encabezado</h3>
          <div className="grid-header">{headerDefs.map((d) => cell(d.key, -1, d.label + (d.required ? " *" : "")))}</div>
          <h3>Insumos</h3>
          <table className="items">
            <thead><tr><th>#</th><th>Insumo</th><th>Cant. lab</th><th>Unidad</th><th>Cant. planta (kg)</th><th>Proceso</th><th>Cálculo</th></tr></thead>
            <tbody>
              {rowIdx.map((r) => {
                const unitRaw = val("lab_unit", r);
                const unit = unitRaw === "%" ? "percent" : /g\/?l/i.test(unitRaw) ? "g_l" : field("lab_qty", r)?.unit ?? null;
                const lab = parseNum(val("lab_qty", r));
                const chk = checkPlant(lab, unit, parseNum(val("plant_qty_kg", r)), kg, bath);
                const exp = expectedPlant(lab, unit, kg, bath);
                return (
                  <tr key={r}>
                    <td data-label="Fila">{r + 1}</td>
                    {ITEM_KEYS.map((k) => <td key={k} data-label={ITEM_LABELS[k]}>{cell(k, r)}</td>)}
                    <td className={`calc ${chk}`} data-label="Cálculo">
                      {chk === "ok" ? "Cuadra" : chk === "mismatch" ? `Esperado ${exp?.toFixed(3)} kg` : "Sin datos"}
                    </td>
                  </tr>);
              })}
            </tbody>
          </table>
          {editable && <button onClick={() => setExtraRows((n) => n + 1)}>Agregar fila</button>}
          {res.ai_runs.length > 0 && (
            <details><summary>Modelos utilizados ({res.ai_runs.length})</summary>
              <ul>{res.ai_runs.map((r) => <li key={r.id}>{r.task_type} · {r.model ?? "—"} · {r.status}{r.error ? ` · ${r.error}` : ""}</li>)}</ul>
            </details>)}
          <p className="hint">Unidad: {unitText("g_l")} = lab × baño / 1000; {unitText("percent")} = lab × kgs / 100.</p>
        </section>
      </div>
    </div>
  );
}
