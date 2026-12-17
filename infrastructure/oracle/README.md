# Despliegue en Oracle Cloud Always Free (Fase 7; preparado en Fase 2)

Requiere que ALBY cree la cuenta de Oracle Cloud (pide tarjeta para verificar identidad; los recursos
Always Free no generan cargo mientras no se cambie de plan ni se excedan sus límites).

1. Crear una instancia **VM.Standard.A1.Flex** (Arm) con 2 OCPU y 12 GB RAM, Ubuntu 24.04, en la región
   de origen. Si la región no tiene capacidad A1, reintentar más tarde u otra zona de disponibilidad.
2. Abrir solo el puerto 22 (SSH, restringido a tu IP). La API NO se expone directo: se publica con
   **Cloudflare Tunnel** (`cloudflared`), así no se abren puertos 80/443 en la VM.
3. Instalar Docker y clonar el repo; copiar `.env` (con `ENVIRONMENT=production` y las claves reales).
4. `docker compose -f infrastructure/oracle/compose.prod.yml up -d --build`
5. Aplicar migraciones contra Supabase: `docker compose ... run --rm api alby-migrate --seed`
   (sin `--local-auth`: Supabase ya tiene el esquema `auth`).

## Riesgo: reclamación de instancias ociosas
Oracle puede reclamar instancias Always Free si en 7 días el percentil 95 de CPU, red y memoria queda
bajo 20 %. Mitigación: monitoreo externo de `/api/v1/health` y la imagen Docker lista para moverse a
otra VM o a Cloud Run (`infrastructure/cloudrun/`).
