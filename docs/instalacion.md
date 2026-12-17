# Instalación y configuración

## Cuentas que debe crear ALBY

| Servicio | Para qué | Costo | Qué copiar a `.env` |
| --- | --- | --- | --- |
| Supabase (plan Free) | Postgres, Auth, Storage | 0 USD; 500 MB BD, 1 GB fotos, pausa tras 1 semana sin uso | `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_KEY`, `DATABASE_URL` |
| Oracle Cloud (Always Free) | VM para API y worker | 0 USD dentro de Always Free; pide tarjeta | — (acceso SSH) |
| Cloudflare (Free) | Pages (panel), Worker proxy, Tunnel, R2 | 0 USD dentro de los límites | `CLOUDFLARE_TUNNEL_TOKEN` |
| Google Cloud (Fase 6) | OAuth y Sheets API | 0 USD | se definirá en Fase 6 |

Ninguna clave secreta va en la APK ni en el panel web: solo las variables `VITE_*`, que son públicas
(URL de la API, URL de Supabase y clave anon/publishable, protegida por RLS).

## Supabase paso a paso

1. Crear el proyecto (región cercana, p. ej. São Paulo) y anotar la contraseña de la base.
2. `DATABASE_URL`: Project Settings → Database → Connection string (pooler de sesión).
3. Aplicar el esquema: `alby-migrate --seed` (crea tablas, RLS, bucket privado `documents` y datos iniciales).
4. Authentication → desactivar el registro público (*Allow new users to sign up*): los usuarios los crea un administrador.
5. Crear el primer usuario en Authentication → Users y enlazarlo como administrador:

```sql
insert into users (organization_id, auth_user_id, full_name, role)
values ('00000000-0000-4000-8000-0000000a1b11',
        (select id from auth.users where email = 'admin@alby.com'), 'Administrador', 'admin');
```

## Roles

| Rol | Puede |
| --- | --- |
| viewer | Consultar órdenes y documentos |
| operator | Fotografiar, subir, procesar y corregir campos |
| supervisor | Lo anterior + confirmar órdenes |
| admin | Todo + catálogo, IA, cuentas Google, usuarios |
