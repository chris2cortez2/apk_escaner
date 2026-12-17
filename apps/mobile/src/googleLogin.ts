// "Continuar con Google" dentro de la APK.
// Google no permite iniciar sesión dentro de un WebView, así que se abre el navegador del sistema
// (Custom Tabs) y Supabase devuelve al usuario a la app con com.alby.smartscan://login-callback?code=...
// La app canjea ese código (PKCE) por la sesión. En el navegador común se usa la redirección normal.
import { App } from "@capacitor/app";
import { Browser } from "@capacitor/browser";
import { Capacitor } from "@capacitor/core";
import { configureGoogleSignIn, supabase } from "@alby/shared-ui";

export const NATIVE_REDIRECT = "com.alby.smartscan://login-callback";

export function setupGoogleLogin() {
  if (!Capacitor.isNativePlatform()) return;   // en el navegador queda el comportamiento por defecto

  configureGoogleSignIn(async () => {
    const { data, error } = await supabase.auth.signInWithOAuth({ provider: "google", options: {
      redirectTo: NATIVE_REDIRECT, skipBrowserRedirect: true, queryParams: { prompt: "select_account" } } });
    if (error || !data.url) return error?.message ?? "sin URL";
    await Browser.open({ url: data.url, windowName: "_self" });
    return null;
  });

  App.addListener("appUrlOpen", async ({ url }) => {
    if (!url.startsWith(NATIVE_REDIRECT)) return;
    await Browser.close().catch(() => undefined);
    const params = new URL(url.replace(NATIVE_REDIRECT, "https://callback.local/")).searchParams;
    const code = params.get("code");
    if (code) {
      const { error } = await supabase.auth.exchangeCodeForSession(code);
      if (error) alert(`No se pudo iniciar sesión con Google: ${error.message}`);
    } else if (params.get("error_description")) {
      alert(`Google: ${params.get("error_description")}`);
    }
  });
}
