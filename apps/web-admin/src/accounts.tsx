// Cuentas Google (Drive para las fotos) y Usuarios (invitaciones para "Continuar con Google").
import { useEffect, useState, type FormEvent } from "react";
import {
  api, ROLE_LABEL, useAuth, type GoogleAccount, type Invitation, type Role, type UserRow,
} from "@alby/shared-ui";

const ROLES: Role[] = ["viewer", "operator", "supervisor", "admin"];

export function GoogleAdmin() {
  const [d, setD] = useState<{ configured: boolean; accounts: GoogleAccount[] } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(() => {
    const q = new URLSearchParams(window.location.hash.split("?")[1] ?? "");
    const r = q.get("result");
    if (!r) return null;
    return r === "ok" ? { ok: true, text: `Cuenta conectada: ${q.get("message") ?? ""}` }
      : { ok: false, text: q.get("message") || "No se pudo conectar la cuenta" };
  });
  const [busy, setBusy] = useState(false);
  const load = () => api<typeof d>("/google/status").then(setD).catch((e) => setMsg({ ok: false, text: e.message }));
  useEffect(() => { load(); }, []);

  async function connect() {
    setBusy(true);
    try {
      const { url } = await api<{ url: string }>("/google/connect", { method: "POST", body: "{}" });
      window.location.href = url;
    } catch (e) { setMsg({ ok: false, text: (e as Error).message }); setBusy(false); }
  }
  async function act(path: string, method: string, ok: string) {
    try { await api(path, { method }); setMsg({ ok: true, text: ok }); load(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  }

  if (!d) return <p>Cargando…</p>;
  return (
    <div className="accounts">
      <p className="hint">
        Las fotos de las órdenes se guardan en el Google Drive de la cuenta marcada “Fotos”, dentro de la carpeta
        <strong> ALBY SmartScan/Fotos/AAAA-MM</strong>. La app solo puede ver los archivos que ella misma crea.
        Una cuenta gratuita de Google tiene 15 GB compartidos entre Gmail, Drive y Fotos.
      </p>
      {!d.configured && <p className="error">Falta configurar el cliente OAuth de Google en el servidor (ver la guía).</p>}
      {msg && <p className={msg.ok ? "ok" : "error"} role="status">{msg.text}</p>}
      <table className="list">
        <thead><tr><th>Cuenta</th><th>Estado</th><th>Fotos</th><th></th></tr></thead>
        <tbody>
          {d.accounts.length === 0 && <tr><td colSpan={4}>Sin cuentas. Las fotos se guardan en Supabase Storage.</td></tr>}
          {d.accounts.map((a) => (
            <tr key={a.id}>
              <td>{a.email}</td>
              <td>{a.status === "connected" ? "Conectada" : <span className="error">Reconectar</span>}</td>
              <td>{a.use_for_storage ? <strong>Fotos</strong> : a.status === "connected" &&
                <button onClick={() => act(`/google/accounts/${a.id}/storage`, "PUT", "Cuenta elegida para las fotos")}>
                  Usar para fotos</button>}</td>
              <td><button onClick={() => {
                if (confirm(`¿Desconectar ${a.email}? Las fotos siguen en ese Drive, pero el panel ya no podrá mostrarlas.`))
                  act(`/google/accounts/${a.id}`, "DELETE", "Cuenta desconectada");
              }}>Desconectar</button></td>
            </tr>))}
        </tbody>
      </table>
      <p><button className="primary" disabled={!d.configured || busy} onClick={connect}>
        {d.accounts.some((a) => a.status === "error") ? "Reconectar o conectar cuenta de Google" : "Conectar cuenta de Google"}
      </button></p>
    </div>
  );
}

export function UsersAdmin() {
  const { me } = useAuth();
  const [d, setD] = useState<{ users: UserRow[]; invitations: Invitation[] } | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = () => api<typeof d>("/users").then(setD).catch((e) => setMsg({ ok: false, text: e.message }));
  useEffect(() => { load(); }, []);

  async function run(p: Promise<unknown>, ok: string) {
    try { await p; setMsg({ ok: true, text: ok }); load(); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  }
  function invite(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    run(api("/users/invitations", { method: "POST", body: JSON.stringify({
      email: f.get("email"), full_name: f.get("full_name") || null, role: f.get("role") }) })
      .then(() => form.reset()), `Invitación creada para ${f.get("email")}`);
  }
  const patch = (id: string, body: object, ok: string) =>
    run(api(`/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }), ok);

  if (!d) return <p>Cargando…</p>;
  return (
    <div className="accounts">
      <p className="hint">
        Invita el correo de la persona. La primera vez que entre con <strong>Continuar con Google</strong> (o con
        correo y contraseña verificados) quedará registrada con el rol elegido. No se envía ningún correo: avísale tú.
      </p>
      <form className="forms invite" onSubmit={invite}>
        <input name="email" type="email" placeholder="correo@gmail.com" required />
        <input name="full_name" placeholder="Nombre (opcional)" />
        <select name="role" defaultValue="operator">{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select>
        <button className="primary">Invitar</button>
      </form>
      {msg && <p className={msg.ok ? "ok" : "error"} role="status">{msg.text}</p>}

      {d.invitations.length > 0 && (<>
        <h3>Invitaciones pendientes</h3>
        <table className="list"><thead><tr><th>Correo</th><th>Nombre</th><th>Rol</th><th></th></tr></thead>
          <tbody>{d.invitations.map((i) => (
            <tr key={i.id}><td>{i.email}</td><td>{i.full_name ?? "—"}</td><td>{ROLE_LABEL[i.role]}</td>
              <td><button onClick={() => run(api(`/users/invitations/${i.id}`, { method: "DELETE" }), "Invitación anulada")}>
                Anular</button></td></tr>))}</tbody></table>
      </>)}

      <h3>Usuarios</h3>
      <table className="list"><thead><tr><th>Nombre</th><th>Correo</th><th>Rol</th><th>Activo</th></tr></thead>
        <tbody>{d.users.map((u) => {
          const self = u.id === me?.id;
          return (
            <tr key={u.id}><td>{u.full_name}</td><td>{u.email ?? "—"}</td>
              <td><select value={u.role} disabled={self}
                onChange={(e) => patch(u.id, { role: e.target.value }, `Rol de ${u.full_name} actualizado`)}>
                {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select></td>
              <td><input type="checkbox" checked={u.active} disabled={self} aria-label="Activo"
                onChange={(e) => patch(u.id, { active: e.target.checked },
                  e.target.checked ? `${u.full_name} reactivado` : `${u.full_name} desactivado`)} /></td></tr>);
        })}</tbody></table>
    </div>
  );
}
