# Decisiones técnicas (Fase 2)

1. **Cola en Postgres, sin Redis.** `jobs` + `claim_job()` con `FOR UPDATE SKIP LOCKED`. Varios workers
   pueden competir sin duplicar trabajo; `requeue_stale_jobs()` recupera trabajos de workers caídos.
2. **Subida directa al bucket.** `POST /documents/upload-url` entrega una URL firmada y la foto no pasa
   por la API; luego `POST /documents/upload` registra hash y metadatos. Rutas fuera de la carpeta de la
   organización se rechazan. Las fotos se suben con `x-upsert: false`: la original nunca se sobrescribe.
3. **Antiduplicados en tres niveles:** `client_request_id` (reintentos offline devuelven la misma
   respuesta), `sha256` por organización (misma foto → 409) y `order_number` por organización (misma
   orden → 409). `Idempotency-Key` obligatoria en `/process`.
4. **Revisión obligatoria en la base.** Un trigger impide insertar una orden si algún campo del documento
   no está `verified` o `corrected`, aunque la API tuviera un error.
5. **Sin datos inventados.** Sin motores habilitados, el worker deja los campos `unrecognized` y registra
   la ejecución como `skipped`. Los campos ilegibles se marcan con la bandera `illegible` y quedan nulos.
6. **Regla lab/planta** (`domain/quantities.py`): g/L → lab × baño / 1000; % → lab × kgs / 100. Se
   comprobó con los valores de las dos órdenes de ejemplo. El baño se puede **proponer** a partir de filas
   g/L coherentes, nunca se completa solo. "1.640" en Baño se interpreta como 1 640 L.
7. **Insumos desconocidos** generan `catalog_proposals` pendientes; nunca entran solos al catálogo.
8. **Versión de catálogo** por orden: al confirmar se guarda una instantánea solo si el catálogo cambió.
9. **JWT de Supabase**: se admite JWKS (claves asimétricas, recomendado) y el secreto HS256 heredado.
10. **Tablas de solo inserción**: `correction_history` y `audit_logs` rechazan UPDATE y DELETE.
11. **IA externa apagada** por defecto a dos niveles: `ai_providers.enabled = false` y
    `organizations.settings.allow_external_ai = false`; el orquestador exige ambos.

## Pendiente para fases siguientes
- `PUT /ai/config`, Google OAuth y Sheets (Fases 4 y 6), gestión de usuarios desde el panel (Fase 3).
- Las coordenadas de la plantilla (`form_templates.regions`) son aproximadas (`calibrated: false`) y se
  calibran con escaneos reales en la Fase 4.
