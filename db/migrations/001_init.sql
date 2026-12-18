-- Esquema inicial (BORRADOR, etapa 3 del plan). Postgres / Supabase.
-- Multi-sucursal: toda tabla de negocio lleva sucursal_id y se protege con RLS.
-- Se guardan resúmenes y excepciones, NO los reportes completos.
-- Datos personales: solo DNI e IDs (sin email ni teléfono).

create table sucursales (
  id          uuid primary key default gen_random_uuid(),
  nombre      text not null unique,
  creado_en   timestamptz not null default now()
);

-- Perfil de cada usuario de Supabase Auth (auth.users) con su sucursal y rol.
create table usuarios (
  id           uuid primary key references auth.users(id) on delete cascade,
  sucursal_id  uuid not null references sucursales(id),
  nombre       text,
  rol          text not null check (rol in ('admin', 'carga', 'consulta')),
  creado_en    timestamptz not null default now()
);

-- Una fila por sucursal y mes.
create table conciliaciones (
  id                    uuid primary key default gen_random_uuid(),
  sucursal_id           uuid not null references sucursales(id),
  periodo               date not null,            -- primer día del mes conciliado
  estado                text not null default 'Revisar'
                          check (estado in ('Revisar', 'Reclamado', 'Conciliado')),
  tolerancia            numeric(12,2) not null default 0.01,
  archivo_mp_nombre     text not null,
  archivo_mp_sha256     text not null,
  archivo_bc_nombre     text not null,
  archivo_bc_sha256     text not null,
  -- totales del archivo MP
  mp_cantidad           integer not null,
  mp_precio_final       numeric(16,2) not null,
  mp_comision_mp        numeric(16,2) not null,
  mp_impuestos_mp       numeric(16,2) not null,
  mp_monto_recibido     numeric(16,2) not null,
  -- totales del Reporte BC (Procesador MercadoPago y comisión de cadena 0)
  bc_cantidad           integer not null,
  bc_precio_final       numeric(16,2) not null,
  bc_comision_mp        numeric(16,2) not null,
  bc_impuestos_mp       numeric(16,2) not null,
  bc_monto_recibido     numeric(16,2) not null,
  -- resultado
  cant_ok               integer not null,
  cant_diferencia       integer not null,
  cant_falta_en_bc      integer not null,
  cant_falta_en_mp      integer not null,
  cant_alerta_comision  integer not null,
  exceso_comision       numeric(16,2) not null,
  cargado_por           uuid references usuarios(id),
  cargado_en            timestamptz not null default now(),
  unique (sucursal_id, periodo)
);

create table resumen_negocio (
  conciliacion_id          uuid not null references conciliaciones(id) on delete cascade,
  sucursal_id              uuid not null references sucursales(id),
  negocio                  text not null,
  cobros_mp_cantidad       integer not null default 0,
  cobros_mp_monto          numeric(16,2) not null default 0,
  falta_en_bc_cantidad     integer not null default 0,
  falta_en_bc_monto        numeric(16,2) not null default 0,
  diferencia_cantidad      integer not null default 0,
  diferencia_monto         numeric(16,2) not null default 0,
  falta_en_mp_cantidad     integer not null default 0,
  falta_en_mp_monto        numeric(16,2) not null default 0,
  alerta_comision_cantidad integer not null default 0,
  alerta_comision_monto    numeric(16,2) not null default 0,  -- exceso de comisión
  primary key (conciliacion_id, negocio)
);

create table excepciones (
  id                   uuid primary key default gen_random_uuid(),
  conciliacion_id      uuid not null references conciliaciones(id) on delete cascade,
  sucursal_id          uuid not null references sucursales(id),
  tipo                 text not null check (tipo in
                         ('Falta en BC', 'Diferencia de importe', 'Falta en archivo MP',
                          'Comisión cadena > Precio final')),
  id_boleta            text not null,
  id_pago              text,
  dni                  text,
  periodo_boleta       text,
  negocio              text,
  negocio_vendedor     text,
  plan                 text,
  fecha_original_pago  text,
  fecha_aprobacion     text,
  fecha_acreditacion   text,
  precio_final         numeric(16,2),
  monto_recibido       numeric(16,2),
  comision_cadena      numeric(16,2),
  dif_precio_final     numeric(16,2),
  dif_monto_recibido   numeric(16,2),
  dif_comision_cadena  numeric(16,2),
  exceso_comision      numeric(16,2),
  estado_reclamo       text not null default 'Pendiente'
                         check (estado_reclamo in ('Pendiente', 'Reclamado', 'Resuelto', 'Descartado')),
  nota                 text,
  unique (conciliacion_id, tipo, id_boleta)
);

create table alertas (
  id               uuid primary key default gen_random_uuid(),
  conciliacion_id  uuid not null references conciliaciones(id) on delete cascade,
  sucursal_id      uuid not null references sucursales(id),
  regla            text not null,       -- ej. 'faltantes_negocio_nuevo', 'comision_meses_seguidos'
  negocio          text,
  mensaje          text not null,
  datos            jsonb,
  creado_en        timestamptz not null default now()
);

create index on excepciones (sucursal_id, tipo);
create index on resumen_negocio (sucursal_id, negocio);

-- ---------------------------------------------------------------------------
-- RLS: cada usuario ve y modifica solo lo de su sucursal.
-- ---------------------------------------------------------------------------
create or replace function mi_sucursal() returns uuid
language sql stable security definer set search_path = public as $$
  select sucursal_id from usuarios where id = auth.uid()
$$;

create or replace function mi_rol() returns text
language sql stable security definer set search_path = public as $$
  select rol from usuarios where id = auth.uid()
$$;

alter table sucursales      enable row level security;
alter table usuarios        enable row level security;
alter table conciliaciones  enable row level security;
alter table resumen_negocio enable row level security;
alter table excepciones     enable row level security;
alter table alertas         enable row level security;

create policy sucursal_lectura on sucursales for select using (id = mi_sucursal());
create policy usuarios_lectura on usuarios   for select using (sucursal_id = mi_sucursal());

-- Lectura para todos los roles de la sucursal
create policy lectura on conciliaciones  for select using (sucursal_id = mi_sucursal());
create policy lectura on resumen_negocio for select using (sucursal_id = mi_sucursal());
create policy lectura on excepciones     for select using (sucursal_id = mi_sucursal());
create policy lectura on alertas         for select using (sucursal_id = mi_sucursal());

-- Escritura: el backend carga las conciliaciones con la service key (salta RLS).
-- Desde el frontend, 'carga' y 'admin' solo actualizan estados y notas.
create policy actualizar_estado on conciliaciones for update
  using (sucursal_id = mi_sucursal() and mi_rol() in ('admin', 'carga'));
create policy actualizar_reclamo on excepciones for update
  using (sucursal_id = mi_sucursal() and mi_rol() in ('admin', 'carga'));
