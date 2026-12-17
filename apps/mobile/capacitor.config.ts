import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "com.alby.smartscan",
  appName: "ALBY SmartScan",
  webDir: "dist",
  // El WebView sirve la app en https://localhost: hay que permitir ese origen en CORS_ORIGINS / ALLOWED_ORIGINS.
  server: { androidScheme: "https" },
};

export default config;
