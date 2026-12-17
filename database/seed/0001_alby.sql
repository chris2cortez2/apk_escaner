-- Datos iniciales de ALBY S.R.L. Idempotente.
-- El catálogo incluye SOLO insumos legibles en las órdenes de ejemplo; ALBY debe
-- revisarlo y completarlo desde el panel (no se inventan artículos).

insert into organizations (id, name)
values ('00000000-0000-4000-8000-0000000a1b11', 'Centro Textil ALBY S.R.L.')
on conflict (id) do nothing;

-- Plantilla "Orden de Proceso". Las regiones son aproximadas (coordenadas 0..1
-- sobre la hoja recortada) y se calibran en la Fase 4 con escaneos reales.
insert into form_templates (id, organization_id, name, version, page, regions)
values (
  '00000000-0000-4000-8000-00000000f001',
  '00000000-0000-4000-8000-0000000a1b11',
  'orden_proceso', 1,
  '{"orientation": "portrait", "aspect_ratio": 0.5}',
  '{
     "calibrated": false,
     "order_number": {"x": 0.70, "y": 0.06, "w": 0.28, "h": 0.04},
     "sample_box":   {"x": 0.72, "y": 0.00, "w": 0.27, "h": 0.06},
     "header":       {"x": 0.00, "y": 0.10, "w": 1.00, "h": 0.12},
     "table":        {"x": 0.00, "y": 0.22, "w": 1.00, "h": 0.68,
                      "columns": {"line_no": [0.00, 0.10], "product": [0.10, 0.46],
                                  "lab": [0.46, 0.61], "plant": [0.61, 0.73], "process": [0.73, 1.00]}},
     "observations": {"x": 0.00, "y": 0.90, "w": 1.00, "h": 0.08}
   }'
)
on conflict (id) do nothing;

insert into field_definitions (organization_id, template_id, key, label, scope, data_type, required, sort_order, validation, sheet_column)
select '00000000-0000-4000-8000-0000000a1b11', '00000000-0000-4000-8000-00000000f001', f.* from (values
  ('order_number',  'Nº de orden',       'header', 'text',        true,  1, '{"pattern": "^[0-9]{1,8}$"}'::jsonb, 'Nº orden'),
  ('client',        'Cliente',           'header', 'text',        true,  2, '{}'::jsonb, 'Cliente'),
  ('order_date',    'Fecha',             'header', 'date',        true,  3, '{}'::jsonb, 'Fecha'),
  ('delivery_note', 'Nota de entrega',   'header', 'text',        false, 4, '{}'::jsonb, 'Nota entrega'),
  ('pieces',        'Nro. piezas',       'header', 'number',      false, 5, '{"min": 0, "integer": true}'::jsonb, 'Piezas'),
  ('lot',           'Partida',           'header', 'text',        false, 6, '{}'::jsonb, 'Partida'),
  ('article',       'Artículo',          'header', 'catalog_ref', true,  7, '{"kind": "articulo"}'::jsonb, 'Artículo'),
  ('color',         'Color',             'header', 'text',        true,  8, '{}'::jsonb, 'Color'),
  ('weight_kg',     'Kgs',               'header', 'number',      true,  9, '{"min": 0}'::jsonb, 'Kgs'),
  ('start_time',    'Inicio hrs',        'header', 'time',        false, 10, '{}'::jsonb, 'Inicio'),
  ('end_time',      'Salida hrs',        'header', 'time',        false, 11, '{}'::jsonb, 'Salida'),
  ('operator_name', 'Operario',          'header', 'text',        false, 12, '{}'::jsonb, 'Operario'),
  ('bath_l',        'Baño (L)',          'header', 'number',      false, 13, '{"min": 0}'::jsonb, 'Baño L'),
  ('observations',  'Observaciones',     'header', 'text',        false, 14, '{}'::jsonb, 'Observaciones'),
  ('product',       'Insumo',            'item',   'catalog_ref', true,  20, '{"kind": "insumo"}'::jsonb, 'Insumo'),
  ('lab_qty',       'Cant. en lab',      'item',   'number',      true,  21, '{"min": 0}'::jsonb, 'Cant. lab'),
  ('lab_unit',      'Unidad lab',        'item',   'enum',        true,  22, '{"options": ["g_l", "percent"]}'::jsonb, 'Unidad'),
  ('plant_qty_kg',  'Cant. en planta',   'item',   'number',      true,  23, '{"min": 0}'::jsonb, 'Cant. planta (kg)'),
  ('process_note',  'Proceso',           'item',   'text',        false, 24, '{}'::jsonb, 'Proceso')
) as f(key, label, scope, data_type, required, sort_order, validation, sheet_column)
on conflict (template_id, key) do nothing;

insert into categories (organization_id, name, sort_order) values
  ('00000000-0000-4000-8000-0000000a1b11', 'Auxiliares', 1),
  ('00000000-0000-4000-8000-0000000a1b11', 'Colorantes', 2)
on conflict (organization_id, name) do nothing;

insert into products (organization_id, category_id, kind, name, default_unit)
select '00000000-0000-4000-8000-0000000a1b11', c.id, 'insumo', p.name, p.unit::lab_unit
from (values
  ('Antifoam K50',   'g_l'),
  ('Textopon',       'g_l'),
  ('Agua oxigenada', 'g_l'),
  ('Soda cáustica',  'g_l'),
  ('Ácido fórmico',  'g_l')
) as p(name, unit)
join categories c on c.organization_id = '00000000-0000-4000-8000-0000000a1b11' and c.name = 'Auxiliares'
on conflict (organization_id, kind, name) do nothing;

insert into product_aliases (organization_id, product_id, alias)
select p.organization_id, p.id, a.alias
from (values ('Antifoam K50', 'Antifoam K 50'), ('Ácido fórmico', 'Acido formico'),
             ('Soda cáustica', 'Soda caustica')) as a(name, alias)
join products p on p.name = a.name and p.organization_id = '00000000-0000-4000-8000-0000000a1b11'
on conflict (product_id, alias) do nothing;

-- Proveedores de IA. Los locales se habilitan en la Fase 4 cuando estén instalados.
-- Los externos quedan deshabilitados y además bloqueados por organizations.settings.
insert into ai_providers (organization_id, key, kind, enabled, secret_ref) values
  ('00000000-0000-4000-8000-0000000a1b11', 'paddleocr', 'local',    false, null),
  ('00000000-0000-4000-8000-0000000a1b11', 'trocr',     'local',    false, null),
  ('00000000-0000-4000-8000-0000000a1b11', 'kraken',    'local',    false, null),
  ('00000000-0000-4000-8000-0000000a1b11', 'ollama',    'local',    false, null),
  ('00000000-0000-4000-8000-0000000a1b11', 'gemini',    'external', false, 'GEMINI_API_KEY')
on conflict (organization_id, key) do nothing;
