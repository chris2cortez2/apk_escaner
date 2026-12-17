import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import type { Session } from "@supabase/supabase-js";
import { api, ROLE_RANK, saveServerConfig, serverConfig, supabase, type Me, type Role } from "./api";

// Cómo se abre el inicio con Google. En el navegador: redirección normal. La APK lo reemplaza para usar
// el navegador del sistema (Google no permite iniciar sesión dentro de un WebView).
type GoogleSignIn = () => Promise<string | null>;
let googleSignIn: GoogleSignIn = async () => {
  const { error } = await supabase.auth.signInWithOAuth({ provider: "google", options: {
    redirectTo: window.location.origin + window.location.pathname,
    queryParams: { prompt: "select_account" } } });
  return error ? error.message : null;
};
export function configureGoogleSignIn(fn: GoogleSignIn) { googleSignIn = fn; }

type AuthState = { session: Session | null; me: Me | null; loading: boolean; error: string | null;
  email: string | null;
  can: (role: Role) => boolean; signOut: () => Promise<void> };
const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      if (!data.session) setLoading(false);
      // Quita ?code=... de la barra de direcciones después de volver de Google
      if (window.location.search.includes("code=")) {
        window.history.replaceState(null, "", window.location.pathname + window.location.hash);
      }
    });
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
  const email = session?.user?.email ?? null;
  const signOut = async () => { await supabase.auth.signOut(); };
  return <Ctx.Provider value={{ session, me, loading, error, email, can, signOut }}>{children}</Ctx.Provider>;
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
  async function google() {
    setBusy(true);
    const err = await googleSignIn();
    setBusy(false);
    if (err) setError(`No se pudo abrir Google: ${err}`);
  }
  return (
    <form className="login" onSubmit={submit}>
      <h1>{title}</h1>
      <button type="button" className="google" onClick={google} disabled={busy}>
        <GoogleLogo /> Continuar con Google
      </button>
      <p className="divider"><span>o con correo y contraseña</span></p>
      <label>Correo<input name="email" type="email" required autoComplete="username" /></label>
      <label>Contraseña<input name="password" type="password" required autoComplete="current-password" /></label>
      <button className="primary" disabled={busy}>{busy ? "Ingresando…" : "Ingresar"}</button>
      {error && <p className="error" role="alert">{error}</p>}
      <ServerSettings />
    </form>
  );
}

function GoogleLogo() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.6 5.4 2.7 13.3l7.9 6.1C12.5 13.6 17.8 9.5 24 9.5z"/>
      <path fill="#4285F4" d="M46.1 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.4c-.5 2.9-2.2 5.3-4.6 6.9l7.4 5.8c4.3-4 6.9-9.9 6.9-17.2z"/>
      <path fill="#FBBC05" d="M10.6 28.6c-.5-1.4-.8-3-.8-4.6s.3-3.2.8-4.6l-7.9-6.1C1 16.6 0 20.2 0 24s1 7.4 2.7 10.7l7.9-6.1z"/>
      <path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.4-5.8c-2.1 1.4-4.8 2.3-8.5 2.3-6.2 0-11.5-4.1-13.4-9.8l-7.9 6.1C6.6 42.6 14.6 48 24 48z"/>
    </svg>);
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
  const { session, me, loading, error, email, signOut } = useAuth();
  if (!session) return <LoginScreen title={title} />;
  if (loading) return <p className="center">Cargando…</p>;
  if (!me) return (
    <div className="center">
      <p className="error">{error && !error.includes("organización")
        ? error
        : `La cuenta ${email ?? ""} no tiene acceso. Pide a un administrador que la invite desde Usuarios.`}</p>
      <button onClick={signOut}>Usar otra cuenta</button>
    </div>);
  return <>{children}</>;
}
