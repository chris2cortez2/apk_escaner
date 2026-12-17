-- ALBY SmartScan - seguridad por organización (RLS)
-- El backend usa una conexión con privilegios de servicio (omite RLS) y aplica
-- los permisos en la API. Estas políticas protegen el acceso directo desde el
-- cliente con el SDK de Supabase (rol "authenticated") y bloquean a "anon".

create or replace function current_app_user_id() returns uuid
language sql stable security definer set search_path = public as $$
  select id from users where auth_user_id = auth.uid() and active
$$;

create or replace function current_org_id() returns uuid
language sql stable security definer set search_path = public as $$
  select organization_id from users where auth_user_id = auth.uid() and active
$$;

create or replace function has_role(p_min user_role) returns boolean
language sql stable security definer set search_path = public as $$
  select coalesce((select role >= p_min from users where auth_user_id = auth.uid() and active), false)
$$;

revoke all on all tables in schema public from anon;
revoke execute on all functions in schema public from anon;

do $$
declare t text;
begin
  -- Lectura para cualquier miembro de la organización
  foreach t in array array[
    'organizations', 'users', 'form_templates', 'field_definitions', 'categories', 'products',
    'product_aliases', 'catalog_versions', 'catalog_proposals', 'ai_providers', 'ai_models',
    'ai_configurations', 'documents', 'document_fields', 'ai_runs', 'correction_history',
    'orders', 'order_items', 'jobs', 'google_spreadsheets', 'sheets_sync', 'audit_logs', 'google_accounts'
  ] loop
    execute format('alter table %I enable row level security', t);
    execute format('alter table %I force row level security', t);
  end loop;

  foreach t in array array[
    'form_templates', 'field_definitions', 'categories', 'products', 'product_aliases',
    'catalog_versions', 'documents', 'document_fields', 'orders', 'order_items', 'sheets_sync'
  ] loop
    execute format(
      'create policy %I on %I for select to authenticated using (organization_id = current_org_id())',
      t || '_member_read', t);
  end loop;

  -- Solo administradores ven configuración de IA, propuestas, ejecuciones y auditoría
  foreach t in array array[
    'ai_providers', 'ai_models', 'ai_configurations', 'ai_runs', 'catalog_proposals',
    'correction_history', 'jobs', 'google_spreadsheets', 'audit_logs'
  ] loop
    execute format(
      'create policy %I on %I for select to authenticated using (organization_id = current_org_id() and has_role(''admin''))',
      t || '_admin_read', t);
  end loop;

  -- Catálogo editable por administradores
  foreach t in array array['categories', 'products', 'product_aliases', 'field_definitions'] loop
    execute format(
      'create policy %I on %I for all to authenticated using (organization_id = current_org_id() and has_role(''admin'')) with check (organization_id = current_org_id() and has_role(''admin''))',
      t || '_admin_write', t);
  end loop;
end $$;

create policy organizations_member_read on organizations for select to authenticated
  using (id = current_org_id());
create policy users_member_read on users for select to authenticated
  using (organization_id = current_org_id());

-- google_accounts: RLS activo y SIN políticas => ningún cliente puede leer tokens.
revoke all on google_accounts from authenticated;

grant usage on schema public to authenticated;
grant select on all tables in schema public to authenticated;
revoke select on google_accounts from authenticated;
grant insert, update, delete on categories, products, product_aliases, field_definitions to authenticated;
