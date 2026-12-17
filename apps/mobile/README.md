# App Android (Capacitor)

React + TypeScript compartiendo `apps/shared-ui` con el panel web. Pantallas: inicio de sesión, inicio,
nuevo escaneo (cámara), cola offline, procesamiento, revisión y corrección, confirmación, historial y ajustes.

## Funciones
- Cámara nativa (`@capacitor/camera`); en navegador usa la cámara del teléfono con `<input capture>`.
- Aviso de foto oscura o movida antes de enviarla (umbrales iniciales, se ajustan en la Fase 4).
- La foto se reduce a 3000 px como máximo (JPEG 90 %) y se guarda en el teléfono (IndexedDB).
- Cola offline: cada foto lleva un `client_request_id`; se envía al volver Internet sin duplicar.
- Subida directa al bucket privado con URL firmada; luego registro y procesamiento en la API.
- La URL del servidor se puede cambiar en la pantalla de inicio (sección "Servidor"), sin recompilar.

## Generar la APK de prueba
Requisitos: Node 24+, JDK 21, Android SDK (plataforma 37, build-tools 37).

```bash
cd apps
npm ci
VITE_API_URL=https://tu-api/api/v1 VITE_SUPABASE_URL=https://xxx.supabase.co VITE_SUPABASE_ANON_KEY=... \
  npm run build -w mobile
cd mobile && npx cap sync android && cd android && ./gradlew assembleDebug
# APK: apps/mobile/android/app/build/outputs/apk/debug/app-debug.apk
```

También se puede compilar con GitHub Actions (`.github/workflows/android.yml`) una vez que el repo esté en GitHub.
La APK de depuración sirve para pruebas internas; la APK firmada para distribución se genera en la Fase 7.

## Qué funciona sin conexión
Capturar, revisar la vista previa, guardar fotos y ver la cola. El reconocimiento, la revisión de campos,
la confirmación y el historial necesitan conexión con el servidor.

## Pendiente (Fase 4)
Detección automática de bordes y corrección de perspectiva: se hace en el servidor con OpenCV.
