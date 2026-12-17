import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// base "./" para que los recursos carguen dentro de la APK.
export default defineConfig({ plugins: [react()], envDir: "../..", base: "./" });
