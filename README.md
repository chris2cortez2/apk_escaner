# ALBY SmartScan

Digitalización de las **Órdenes de Proceso** manuscritas de Centro Textil ALBY S.R.L.: foto desde Android,
reconocimiento multimodelo, revisión humana obligatoria y sincronización con Google Sheets.

Estado: **Fase 3.1** completada (aplicaciones + inicio con Google y fotos en Google Drive). Arquitectura aprobada en el documento de Fase 1.

| Componente | Carpeta | Estado |
| --- | --- | --- |
| Base de datos (23 tablas, RLS, cola) | `database/` | Fase 2 ✔ |
| API FastAPI (`/api/v1`) | `backend/api` | Fase 2 ✔ |
| Worker de trabajos | `backend/worker` | Fase 2 ✔ (sin OCR aún) |
| Reglas ALBY (lab/planta, baño) | `backend/domain` | Fase 2 ✔ |
| Interfaz de adaptadores de IA | `backend/adapters`, `backend/orchestrator` | Interfaz ✔, motores en Fase 4 |
| Panel web | `apps/web-admin` | Fase 3.1 ✔ (dashboard, documentos, revisión, órdenes, catálogo, cuentas Google, usuarios) |
| App Android | `apps/mobile` | Fase 3.1 ✔ (cámara, cola offline, revisión, Continuar con Google, APK debug) |
| Componentes compartidos | `apps/shared-ui` | Fase 3 ✔ |
| Google Sheets / OAuth | `backend/integrations/google` | Fase 6 |

## Ejecutar en local

Requisitos: Python 3.12+, Node 22+, y Docker **o** un Postgres 16 local.

```bash
cp .env.example .env

# Opción A: Docker (Postgres + migraciones + API + worker)
docker compose -f infrastructure/docker-compose.yml up --build
# API en http://localhost:8000/api/docs

# Opción B: sin Docker
python -m venv .venv && source .venv/bin/activate
pip install -e "backend[dev]"
cd backend
alby-migrate --seed --local-auth          # en Supabase: sin --local-auth
uvicorn api.main:app --reload             # terminal 1
alby-worker                               # terminal 2

# Panel web y app (Node 24+)
cd apps && npm install
npm run dev -w web-admin    # http://localhost:5173
npm run dev -w mobile       # abrir desde el teléfono en la misma red
```

En local sin `SUPABASE_URL` las fotos se guardan en memoria (solo desarrollo). Para iniciar sesión
desde el panel se necesita un proyecto Supabase (o `supabase start` con la Supabase CLI).

## Pruebas

```bash
cd backend
TEST_DATABASE_ADMIN_URL=postgresql://postgres:postgres@localhost:54322/postgres pytest -q
ruff check .
```

Las pruebas crean una base temporal, aplican migraciones y semillas, y la borran al terminar.

## Documentación

- `docs/instalacion.md`: cuentas necesarias, variables, alta del primer usuario.
- `docs/decisiones.md`: decisiones técnicas de la Fase 2.
- `infrastructure/oracle/README.md`: despliegue en Oracle Cloud Always Free.
- `shared/schemas/openapi.json`: contrato de la API.
