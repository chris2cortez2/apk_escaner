# Instalación y configuración

## Cuentas que debe crear ALBY

| Servicio | Para qué | Costo | Qué copiar a `.env` |
| --- | --- | --- | --- |
| Supabase (plan Free) | Postgres, Auth, Storage | 0 USD; 500 MB BD, 1 GB fotos, pausa tras 1 semana sin uso | `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_KEY`, `DATABASE_URL` |
| Oracle Cloud (Always Free) | VM para API y worker | 0 USD dentro de Always Free; pide tarjeta | — (acceso SSH) |
| Cloudflare (Free) | Pages (panel), Worker proxy, Tunnel, R2 | 0 USD dentro de los límites | `CLOUDFLARE_TUNNEL_TOKEN` |
| Google Cloud | "Continuar con Google" y fotos en Drive (Sheets en la Fase 6) | 0 USD; no pide tarjeta | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` |
| Cuenta de Google de ALBY | Drive donde quedan las fotos | 0 USD; 15 GB compartidos con Gmail | — (se conecta desde el panel) |

Ninguna clave secreta va en la APK ni en el panel web: solo las variables `VITE_*`, que son públicas
(URL de la API, URL de Supabase y clave anon/publishable, protegida por RLS).

## Supabase paso a paso

1. Crear el proyecto (región cercana, p. ej. São Paulo) y anotar la contraseña de la base.
2. `DATABASE_URL`: Project Settings → Database → Connection string (pooler de sesión).
3. Aplicar el esquema: `alby-migrate --seed` (crea tablas, RLS, bucket privado `documents` y datos iniciales).
4. Authentication → Sign In / Providers: deja activado *Allow new users to sign up*. Es necesario para que
   alguien entre por primera vez con Google. Crear la cuenta no da acceso: la API solo deja pasar a quien
   tiene una invitación del panel (Usuarios) o ya está registrado.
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

## Google: "Continuar con Google" y fotos en Drive

Se usa un solo cliente OAuth de Google para las dos cosas.

1. En [Google Cloud Console](https://console.cloud.google.com) crea un proyecto (no pide tarjeta).
2. APIs y servicios → Biblioteca → habilita **Google Drive API**.
3. Google Auth Platform → Branding: nombre "ALBY SmartScan" y correo de soporte. Público: **Externo**.
4. Data Access (Scopes): agrega `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile` y
   `.../auth/drive.file`. Los cuatro son no sensibles: no hace falta la verificación de Google.
5. Público → **Publicar la app (En producción)**. En modo *Testing* Google corta el permiso de Drive a los
   7 días y habría que reconectar la cuenta cada semana.
6. Clients → crear ID de cliente → **Aplicación web**:
   - Orígenes autorizados de JavaScript: la URL del panel (`https://<tu-panel>.pages.dev`).
   - URIs de redireccionamiento autorizados (las dos):
     - `https://<ref>.supabase.co/auth/v1/callback` (inicio de sesión; cópiala de Supabase → Google provider)
     - `https://<API_DOMAIN>/api/v1/google/callback` (conexión del Drive)
7. Supabase → Authentication → Sign In / Providers → **Google**: activa y pega el ID y el secreto del cliente.
8. Supabase → Authentication → URL Configuration → **Redirect URLs**: agrega
   - `https://<tu-panel>.pages.dev/**`
   - `com.alby.smartscan://login-callback` (regreso a la APK)
9. En `.env` del servidor completa `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
   `GOOGLE_REDIRECT_URI=https://<API_DOMAIN>/api/v1/google/callback`, `PUBLIC_API_URL=https://<API_DOMAIN>`,
   `WEB_ADMIN_URL=https://<tu-panel>.pages.dev` y `TOKEN_ENCRYPTION_KEYS`. Luego
   `git pull`, `alby-migrate` y reinicia los contenedores.
10. En el panel → **Cuentas Google** → *Conectar cuenta de Google* con la cuenta cuyo Drive guardará las
    fotos. Desde ese momento las fotos nuevas van a `ALBY SmartScan/Fotos/AAAA-MM` en ese Drive; las
    anteriores siguen en Supabase Storage y se ven igual.
11. En el panel → **Usuarios** → invita el correo de cada persona con su rol. Al tocar *Continuar con
    Google* por primera vez queda registrada sola. No se envía correo: avísale tú.

Cómo funciona y qué protege:

- El permiso de Drive (refresh token) se guarda cifrado en la base y nunca llega al teléfono ni al panel.
  Por eso, con Drive activo, el teléfono envía la foto a la API y la API la sube a Drive.
- La app solo ve en Drive los archivos que ella creó (alcance `drive.file`); no lee el resto del Drive.
- Las fotos se muestran con enlaces de la API que vencen a los 15 minutos.
- Si alguien quita el permiso desde su cuenta de Google, el panel marca la cuenta como *Reconectar* y las
  fotos nuevas no se aceptan hasta reconectarla (la cola del teléfono las guarda y reintenta).
- *Desconectar* revoca el permiso. Las fotos quedan en ese Drive, pero el panel ya no puede mostrarlas.
