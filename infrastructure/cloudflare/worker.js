// Cloudflare Worker: proxy HTTPS hacia la API en Oracle, con CORS y límite básico.
// NO ejecuta OCR ni IA (plan Free: 10 ms de CPU por solicitud).
// Variables (wrangler.toml / panel): API_ORIGIN, ALLOWED_ORIGINS (separadas por coma).
// El límite por IP usa el binding "RATE_LIMITER" (Workers Rate Limiting) si está configurado.
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const origin = request.headers.get("Origin") || "";
    const allowed = (env.ALLOWED_ORIGINS || "").split(",").map((s) => s.trim());
    const cors = allowed.includes(origin)
      ? {
          "Access-Control-Allow-Origin": origin,
          "Access-Control-Allow-Headers": "Authorization, Content-Type, Idempotency-Key",
          "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
          Vary: "Origin",
        }
      : {};
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
    if (!url.pathname.startsWith("/api/")) return new Response("Not found", { status: 404 });

    if (env.RATE_LIMITER) {
      const ip = request.headers.get("CF-Connecting-IP") || "unknown";
      const { success } = await env.RATE_LIMITER.limit({ key: ip });
      if (!success) return new Response(JSON.stringify({ code: "rate_limited", message: "Demasiadas solicitudes" }),
        { status: 429, headers: { "Content-Type": "application/json", ...cors } });
    }

    const upstream = new URL(url.pathname + url.search, env.API_ORIGIN);
    const res = await fetch(new Request(upstream, request));
    const out = new Response(res.body, res);
    for (const [k, v] of Object.entries(cors)) out.headers.set(k, v);
    return out;
  },
};
