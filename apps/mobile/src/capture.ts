// Captura con la cámara nativa (APK) o con <input capture> en el navegador.
import { Capacitor } from "@capacitor/core";
import { Camera, CameraResultType, CameraSource } from "@capacitor/camera";

const MAX_SIDE = 3000;      // suficiente para leer manuscritos; limita el uso del almacenamiento gratuito
const QUALITY = 0.9;

export async function takePhoto(): Promise<Blob | null> {
  if (Capacitor.isNativePlatform()) {
    const photo = await Camera.getPhoto({
      source: CameraSource.Camera, resultType: CameraResultType.Uri, quality: 92,
      correctOrientation: true, saveToGallery: false,
    });
    if (!photo.webPath) return null;
    return normalize(await (await fetch(photo.webPath)).blob());
  }
  return new Promise((resolve) => {
    const input = document.createElement("input");
    input.type = "file"; input.accept = "image/*"; input.setAttribute("capture", "environment");
    input.onchange = async () => resolve(input.files?.[0] ? await normalize(input.files[0]) : null);
    input.click();
  });
}

/** Convierte a JPEG y reduce a MAX_SIDE px como máximo. No recorta ni altera el contenido. */
async function normalize(file: Blob): Promise<Blob> {
  const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, MAX_SIDE / Math.max(bmp.width, bmp.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bmp.width * scale); canvas.height = Math.round(bmp.height * scale);
  canvas.getContext("2d")!.drawImage(bmp, 0, 0, canvas.width, canvas.height);
  return new Promise((res, rej) => canvas.toBlob((b) => (b ? res(b) : rej(new Error("No se pudo procesar la imagen"))),
    "image/jpeg", QUALITY));
}

export async function sha256(blob: Blob): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Brillo medio y nitidez aproximada para avisar de fotos oscuras o movidas antes de enviarlas. */
export async function quickQuality(blob: Blob): Promise<{ dark: boolean; blurry: boolean }> {
  const bmp = await createImageBitmap(blob);
  const w = 320, h = Math.round((bmp.height / bmp.width) * 320);
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const ctx = c.getContext("2d")!; ctx.drawImage(bmp, 0, 0, w, h);
  const d = ctx.getImageData(0, 0, w, h).data;
  const g = new Float32Array(w * h);
  let sum = 0;
  for (let i = 0; i < w * h; i++) { g[i] = 0.299 * d[i * 4] + 0.587 * d[i * 4 + 1] + 0.114 * d[i * 4 + 2]; sum += g[i]; }
  let lap = 0, n = 0;
  for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
    const i = y * w + x;
    const v = 4 * g[i] - g[i - 1] - g[i + 1] - g[i - w] - g[i + w];
    lap += v * v; n++;
  }
  // Umbrales iniciales: se ajustan con fotos reales en la Fase 4.
  return { dark: sum / (w * h) < 70, blurry: lap / n < 60 };
}
