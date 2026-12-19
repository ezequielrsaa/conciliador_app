-- Etapa 6: login, roles y auditoría.

-- ---------------------------------------------------------------------------
-- Usuarios. La baja es desactivar, no borrar: la auditoría referencia al usuario.
-- El email se guarda solo para mostrarlo en la pantalla de administración (el de ingreso es el de auth.users).
-- ---------------------------------------------------------------------------
alter table usuarios add column email  text not null;
alter table usuarios add column activo boolean not null default true;
create index on usuarios (sucursal_id);

-- ---------------------------------------------------------------------------
-- Auditoría: quién hizo el último cambio (estado del mes; reclamo o nota de una excepción).
-- null = sin cambios desde la carga, o cambio hecho por un script.
-- ---------------------------------------------------------------------------
alter table conciliaciones add column actualizado_por uuid references usuarios(id);
alter table conciliaciones add column actualizado_en  timestamptz;
alter table excepciones    add column actualizado_por uuid references usuarios(id);
alter table excepciones    add column actualizado_en  timestamptz;

-- ---------------------------------------------------------------------------
-- RLS: un usuario desactivado no ve nada.
-- ---------------------------------------------------------------------------
create or replace function mi_sucursal() returns uuid
language sql stable security definer set search_path = public as $$
  select sucursal_id from usuarios where id = auth.uid() and activo
$$;

create or replace function mi_rol() returns text
language sql stable security definer set search_path = public as $$
  select rol from usuarios where id = auth.uid() and activo
$$;

revoke execute on function mi_sucursal() from public, anon;
revoke execute on function mi_rol()      from public, anon;
grant  execute on function mi_sucursal() to authenticated;
grant  execute on function mi_rol()      to authenticated;

-- ---------------------------------------------------------------------------
-- Se escribe solo por el backend. Con las políticas de la 001, un usuario 'carga' podía cambiar
-- cualquier columna (incluso importes) por la API REST de Supabase, sin pasar por la auditoría.
-- ---------------------------------------------------------------------------
drop policy actualizar_estado   on conciliaciones;
drop policy actualizar_reclamo  on excepciones;

revoke all on all tables in schema public from anon, authenticated;
grant select on sucursales, usuarios, conciliaciones, resumen_negocio, excepciones, alertas to authenticated;

-- Las tablas que se creen más adelante nacen cerradas: cada migración otorga lo que haga falta.
alter default privileges in schema public revoke all on tables from anon, authenticated;

-- Tabla interna de scripts/aplicar_migraciones.py: estaba expuesta sin RLS.
alter table schema_migrations enable row level security;
