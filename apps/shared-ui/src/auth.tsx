import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import type { Session } from "@supabase/supabase-js";
import { api, ROLE_RANK, saveServerConfig, serverConfig, supabase, type Me, type Role } from "./api";

type AuthState = { session: Session | null; me: Me | null; loading: boolean; error: string | null;
  can: (role: Role) => boolean; signOut: () => Promise<void> };
const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => { setSession(data.session); if (!data.session) setLoading(false); });
    const { data } = supabase.auth.onAuthStateChange((_e, s) => setSession(s));
    return () => data.subscription.unsubscribe();
  }, []);

  useEffect(() => {
    if (!session) { setMe(null); return; }
    setLoading(true);
    api<Me>("/me").then((m) => { setMe(m); setError(null); })
      .catch((e) => setError(e.message)).finally(() => setLoading(false));
  }, [session?.access_token]);

  const can = (role: Role) => !!me && ROLE_RANK[me.role] >= ROLE_RANK[role];
  const signOut = async () => { await supabase.auth.signOut(); };
  return <Ctx.Provider value={{ session, me, loading, error, can, signOut }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth fuera de AuthProvider");
  return v;
}

export function LoginScreen({ title }: { title: string }) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    const f = new FormData(e.currentTarget);
    const { error } = await supabase.auth.signInWithPassword({
      email: String(f.get("email")), password: String(f.get("password")) });
    setBusy(false);
    setError(error ? "Correo o contraseña incorrectos" : null);
  }
  return (
    <form className="login" onSubmit={submit}>
      <h1>{title}</h1>
      <label>Correo<input name="email" type="email" required autoComplete="username" /></label>
      <label>Contraseña<input name="password" type="password" required autoComplete="current-password" /></label>
      <button className="primary" disabled={busy}>{busy ? "Ingresando…" : "Ingresar"}</button>
      {error && <p className="error" role="alert">{error}</p>}
      <ServerSettings />
    </form>
  );
}

function ServerSettings() {
  const [c, setC] = useState(serverConfig);
  return (
    <details className="server">
      <summary>Servidor</summary>
      <label>URL de la API<input value={c.apiUrl} onChange={(e) => setC({ ...c, apiUrl: e.target.value })} /></label>
      <label>URL de Supabase<input value={c.supabaseUrl} onChange={(e) => setC({ ...c, supabaseUrl: e.target.value })} /></label>
      <label>Clave pública (anon)<input value={c.supabaseAnonKey} onChange={(e) => setC({ ...c, supabaseAnonKey: e.target.value })} /></label>
      <button type="button" onClick={() => saveServerConfig(c)}>Guardar y reiniciar</button>
    </details>
  );
}

export function AuthGate({ title, children }: { title: string; children: ReactNode }) {
  const { session, me, loading, error, signOut } = useAuth();
  if (!session) return <LoginScreen title={title} />;
  if (loading) return <p className="center">Cargando…</p>;
  if (!me) return (
    <div className="center">
      <p className="error">{error ?? "Tu usuario no tiene acceso. Pide a un administrador que te registre."}</p>
      <button onClick={signOut}>Salir</button>
    </div>);
  return <>{children}</>;
}
