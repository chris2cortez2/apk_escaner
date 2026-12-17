-- ALBY SmartScan - Fase 3.1: fotos en Google Drive e inicio de sesión con Google.

-- Cuenta de Google cuyo Drive guarda las fotos (una por organización).
alter table google_accounts
  add column use_for_storage boolean not null default false,
  add column drive_folders jsonb not null default '{}'::jsonb;   -- caché "AAAA/MM" -> id de carpeta
create unique index google_accounts_one_storage
  on google_accounts(organization_id) where use_for_storage and status = 'connected';

-- Invitaciones: quien entra con Google (o correo) y figura aquí se da de alta solo.
create table user_invitations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  email text not null check (email = lower(email) and position('@' in email) > 1),
  full_name text,
  role user_role not null default 'operator',
  invited_by uuid references users(id),
  accepted_by uuid references users(id),
  accepted_at timestamptz,
  created_at timestamptz not null default now()
);
create unique index user_invitations_pending_email on user_invitations(email) where accepted_at is null;

alter table user_invitations enable row level security;
alter table user_invitations force row level security;
create policy user_invitations_admin_read on user_invitations for select to authenticated
  using (organization_id = current_org_id() and has_role('admin'));
grant select on user_invitations to authenticated;
revoke all on user_invitations from anon;
