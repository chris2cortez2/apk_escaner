-- ALBY SmartScan - esquema inicial (Fase 2)
-- Compatible con Supabase (usa auth.users / auth.uid()) y con Postgres local
-- cuando antes se aplica database/local/auth_stub.sql.

create extension if not exists pgcrypto;
create extension if not exists pg_trgm;

-- ---------------------------------------------------------------------------
-- Tipos
-- ---------------------------------------------------------------------------
create type user_role as enum ('viewer', 'operator', 'supervisor', 'admin');
create type document_status as enum (
  'uploaded', 'queued', 'processing', 'review_required', 'confirmed', 'synced', 'failed_pending'
);
create type field_status as enum ('recognized', 'uncertain', 'unrecognized', 'corrected', 'verified');
create type job_status as enum ('queued', 'running', 'done', 'failed');
create type lab_unit as enum ('g_l', 'percent');
create type calc_check as enum ('ok', 'mismatch', 'no_data');
create type proposal_status as enum ('pending', 'approved', 'rejected');
create type sync_status as enum ('pending', 'synced', 'failed');
create type provider_kind as enum ('local', 'external');
create type product_kind as enum ('insumo', 'articulo', 'color');
create type ai_task as enum ('ocr', 'vision', 'context', 'alby');

-- updated_at automático
create or replace function set_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

-- ---------------------------------------------------------------------------
-- Organización y usuarios
-- ---------------------------------------------------------------------------
create table organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  -- allow_external_ai=false impide enviar fotos a proveedores externos
  settings jsonb not null default '{"allow_external_ai": false}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table users (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id) on delete restrict,
  auth_user_id uuid not null unique references auth.users(id) on delete cascade,
  full_name text not null,
  role user_role not null default 'operator',
  active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index users_org_idx on users(organization_id);

-- ---------------------------------------------------------------------------
-- Plantillas y campos configurables
-- ---------------------------------------------------------------------------
create table form_templates (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  name text not null,
  version int not null default 1,
  page jsonb not null default '{}'::jsonb,       -- tamaño y orientación de referencia
  regions jsonb not null default '{}'::jsonb,    -- coordenadas normalizadas (0..1) de zonas y columnas
  active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, name, version)
);

create table field_definitions (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  template_id uuid not null references form_templates(id) on delete cascade,
  key text not null check (key ~ '^[a-z][a-z0-9_]*$'),
  label text not null,
  scope text not null default 'header' check (scope in ('header', 'item')),
  data_type text not null check (data_type in ('text', 'number', 'date', 'time', 'enum', 'catalog_ref')),
  required boolean not null default false,
  validation jsonb not null default '{}'::jsonb,
  sort_order int not null default 0,
  visible boolean not null default true,
  sheet_column text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (template_id, key)
);

-- ---------------------------------------------------------------------------
-- Catálogo
-- ---------------------------------------------------------------------------
create table categories (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  name text not null,
  active boolean not null default true,
  sort_order int not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, name)
);

create table products (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  category_id uuid references categories(id),
  kind product_kind not null default 'insumo',
  name text not null,
  default_unit lab_unit,
  -- tolerancia para la regla lab/planta, p. ej. {"abs_kg": 0.002, "rel": 0.02}
  tolerance jsonb not null default '{}'::jsonb,
  active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, kind, name)
);

create table product_aliases (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  product_id uuid not null references products(id) on delete cascade,
  alias text not null,
  source text not null default 'manual' check (source in ('manual', 'correction')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (product_id, alias)
);
create index product_aliases_trgm on product_aliases using gin (alias gin_trgm_ops);

create table catalog_versions (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  version int not null,
  snapshot jsonb not null,
  published_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, version)
);

-- ---------------------------------------------------------------------------
-- IA
-- ---------------------------------------------------------------------------
create table ai_providers (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  key text not null,
  kind provider_kind not null,
  -- los proveedores externos nacen deshabilitados
  enabled boolean not null default false,
  base_url text,
  secret_ref text,               -- nombre de la variable de entorno con la clave, nunca la clave
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, key)
);

create table ai_models (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  provider_id uuid not null references ai_providers(id) on delete cascade,
  key text not null,
  version text not null default 'default',
  task_types ai_task[] not null,
  enabled boolean not null default true,
  cost_per_call numeric(12, 6) not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (provider_id, key, version)
);

create table ai_configurations (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  task_type ai_task not null,
  primary_model_id uuid references ai_models(id),
  fallback_model_ids uuid[] not null default '{}',
  confidence_threshold numeric(4, 3) not null default 0.9 check (confidence_threshold between 0 and 1),
  max_calls_per_doc int not null default 200 check (max_calls_per_doc > 0),
  daily_quota int,
  priority int not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, task_type)
);

-- ---------------------------------------------------------------------------
-- Documentos y campos
-- ---------------------------------------------------------------------------
create table documents (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  template_id uuid references form_templates(id),
  storage_original_key text not null,
  storage_processed_key text,
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  mime_type text not null check (mime_type in ('image/jpeg', 'image/png', 'image/webp')),
  size_bytes int not null check (size_bytes > 0),
  status document_status not null default 'uploaded',
  client_request_id text not null,
  captured_at timestamptz,
  captured_by uuid not null references users(id),
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, sha256),
  unique (organization_id, client_request_id)
);
create index documents_org_status_idx on documents(organization_id, status, created_at desc);

create table ai_runs (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  document_id uuid not null references documents(id) on delete cascade,
  model_id uuid references ai_models(id),
  task_type ai_task not null,
  input_ref text,
  output jsonb,
  latency_ms int,
  cost numeric(12, 6) not null default 0,
  error text,
  status text not null check (status in ('ok', 'error', 'skipped')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index ai_runs_doc_idx on ai_runs(document_id);
create index ai_runs_model_idx on ai_runs(model_id, created_at desc);

create table document_fields (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  document_id uuid not null references documents(id) on delete cascade,
  field_key text not null,
  row_index int not null default -1,           -- -1 = encabezado; 0..n = fila de la tabla
  raw_value text,
  normalized_value text,
  unit lab_unit,
  confidence numeric(5, 4) check (confidence between 0 and 1),
  bbox jsonb,                                   -- {x, y, w, h} normalizados
  crop_key text,
  best_ai_run_id uuid references ai_runs(id),
  status field_status not null default 'unrecognized',
  flags text[] not null default '{}',           -- 'struck', 'empty', 'model_mismatch', 'calc_mismatch', 'illegible'
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (document_id, field_key, row_index)
);
create index document_fields_doc_idx on document_fields(document_id);

create table catalog_proposals (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  kind product_kind not null default 'insumo',
  detected_text text not null,
  document_field_id uuid references document_fields(id) on delete set null,
  status proposal_status not null default 'pending',
  reviewed_by uuid references users(id),
  reviewed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table correction_history (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  document_field_id uuid not null references document_fields(id) on delete cascade,
  original_value text,
  corrected_value text,
  ai_run_id uuid references ai_runs(id),
  model_id uuid references ai_models(id),
  crop_key text,
  corrected_by uuid not null references users(id),
  corrected_at timestamptz not null default now(),
  verification_status field_status not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index correction_history_field_idx on correction_history(document_field_id);

-- ---------------------------------------------------------------------------
-- Órdenes
-- ---------------------------------------------------------------------------
create table orders (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  document_id uuid not null unique references documents(id),
  order_number text not null,                   -- Nº impreso del formulario
  order_date date,
  client text,
  delivery_note text,
  pieces int check (pieces is null or pieces >= 0),
  lot text,                                     -- partida
  article text,
  article_id uuid references products(id),
  color text,
  weight_kg numeric(10, 3) check (weight_kg is null or weight_kg >= 0),
  bath_l numeric(10, 3) check (bath_l is null or bath_l >= 0),
  start_time text,
  end_time text,
  operator_name text,
  is_sample boolean not null default false,     -- casilla "Muestra"
  observations text,
  extra jsonb not null default '{}'::jsonb,
  catalog_version_id uuid references catalog_versions(id),
  status text not null default 'confirmed' check (status in ('confirmed', 'synced', 'sync_failed')),
  confirmed_by uuid not null references users(id),
  confirmed_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, order_number)
);
create index orders_org_date_idx on orders(organization_id, order_date desc);

create table order_items (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  order_id uuid not null references orders(id) on delete cascade,
  line_no int not null check (line_no >= 0),
  step_group int not null default 0,            -- bloque/etapa dentro del proceso
  product_id uuid references products(id),
  product_text text not null,
  lab_qty numeric(14, 6),
  lab_unit lab_unit,
  plant_qty_kg numeric(14, 6),
  process_note text,
  calc_check calc_check not null default 'no_data',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (order_id, line_no)
);

-- Una orden solo se registra si todos los campos del documento fueron revisados.
create or replace function ensure_document_reviewed() returns trigger
language plpgsql as $$
begin
  if exists (
    select 1 from document_fields
    where document_id = new.document_id
      and status not in ('verified', 'corrected')
  ) then
    raise exception 'document % has fields pending human review', new.document_id
      using errcode = 'check_violation';
  end if;
  return new;
end $$;

create trigger orders_require_review
  before insert on orders
  for each row execute function ensure_document_reviewed();

-- ---------------------------------------------------------------------------
-- Cola de trabajos
-- ---------------------------------------------------------------------------
create table jobs (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  type text not null,
  payload jsonb not null default '{}'::jsonb,
  status job_status not null default 'queued',
  priority int not null default 0,
  attempts int not null default 0,
  max_attempts int not null default 3 check (max_attempts > 0),
  run_after timestamptz not null default now(),
  locked_by text,
  locked_at timestamptz,
  last_error text,
  idempotency_key text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, idempotency_key)
);
create index jobs_ready_idx on jobs(priority desc, run_after, created_at) where status = 'queued';

-- Toma un trabajo listo sin bloquear a otros workers.
create or replace function claim_job(p_worker text, p_types text[])
returns setof jobs
language sql as $$
  update jobs j
     set status = 'running', locked_by = p_worker, locked_at = now(), attempts = j.attempts + 1
   where j.id = (
     select id from jobs
      where status = 'queued' and run_after <= now() and type = any(p_types)
      order by priority desc, run_after, created_at
      for update skip locked
      limit 1)
  returning j.*;
$$;

-- Devuelve a la cola los trabajos cuyo worker murió.
create or replace function requeue_stale_jobs(p_older_than interval default interval '15 minutes')
returns int
language sql as $$
  with s as (
    update jobs set status = 'queued', locked_by = null, locked_at = null,
                    last_error = coalesce(last_error, 'lock expired')
     where status = 'running' and locked_at < now() - p_older_than
    returning 1)
  select count(*)::int from s;
$$;

-- ---------------------------------------------------------------------------
-- Google
-- ---------------------------------------------------------------------------
create table google_accounts (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  google_sub text not null,
  email text not null,
  scopes text[] not null default '{}',
  refresh_token_enc bytea,                      -- cifrado en la aplicación (Fernet), nunca en claro
  token_key_id text,
  status text not null default 'connected' check (status in ('connected', 'revoked', 'error')),
  connected_by uuid not null references users(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (organization_id, google_sub)
);

create table google_spreadsheets (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  google_account_id uuid not null references google_accounts(id) on delete cascade,
  spreadsheet_id text not null,
  title text not null,
  is_default boolean not null default false,
  layout jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (google_account_id, spreadsheet_id)
);
create unique index google_spreadsheets_one_default
  on google_spreadsheets(organization_id) where is_default;

create table sheets_sync (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  order_id uuid not null references orders(id) on delete cascade,
  spreadsheet_id uuid not null references google_spreadsheets(id) on delete cascade,
  week_tab text,
  status sync_status not null default 'pending',
  row_range text,
  attempts int not null default 0,
  last_error text,
  synced_hash text,
  synced_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (order_id, spreadsheet_id)
);

-- ---------------------------------------------------------------------------
-- Auditoría
-- ---------------------------------------------------------------------------
create table audit_logs (
  id uuid primary key default gen_random_uuid(),
  organization_id uuid not null references organizations(id),
  actor_id uuid references users(id),
  action text not null,
  entity text not null,
  entity_id uuid,
  before jsonb,
  after jsonb,
  ip inet,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index audit_logs_org_idx on audit_logs(organization_id, created_at desc);

-- Tablas de solo inserción
create or replace function forbid_change() returns trigger
language plpgsql as $$
begin
  raise exception '% is append-only', tg_table_name using errcode = 'insufficient_privilege';
end $$;

create trigger correction_history_append_only before update or delete on correction_history
  for each row execute function forbid_change();
create trigger audit_logs_append_only before update or delete on audit_logs
  for each row execute function forbid_change();

-- updated_at en todas las tablas que lo tienen
do $$
declare t text;
begin
  foreach t in array array[
    'organizations', 'users', 'form_templates', 'field_definitions', 'categories', 'products',
    'product_aliases', 'catalog_versions', 'ai_providers', 'ai_models', 'ai_configurations', 'documents',
    'ai_runs', 'document_fields', 'catalog_proposals', 'orders', 'order_items', 'jobs',
    'google_accounts', 'google_spreadsheets', 'sheets_sync'
  ] loop
    execute format('create trigger %I before update on %I for each row execute function set_updated_at()',
                   t || '_updated_at', t);
  end loop;
end $$;
