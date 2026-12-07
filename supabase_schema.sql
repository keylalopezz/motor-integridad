-- Eliminar tablas antiguas (IMPORTANTE: Esto borrará los datos existentes para aplicar el nuevo esquema SaaS)
drop table if exists bitacora_admin cascade;
drop table if exists intentos_login cascade;
drop table if exists sesiones_usuario cascade;
drop table if exists eventos_uso cascade;
drop table if exists auditoria_violaciones cascade;
drop table if exists reglas cascade;
drop table if exists conexiones_motores cascade;
drop table if exists usuarios_sistema cascade;

-- Tabla de usuarios del sistema
create table if not exists usuarios_sistema (
  id uuid primary key default gen_random_uuid(),
  usuario text unique not null,
  password_hash text not null,
  creado_en timestamptz default now(),
  ultimo_acceso timestamptz default now(),
  privacidad_aceptada_en timestamptz,
  privacidad_version text
);

-- Tabla de reglas (Multi-Tenant)
create table if not exists reglas (
  id uuid primary key default gen_random_uuid(),
  usuario text references usuarios_sistema(usuario) on delete cascade,
  tipo text not null check (tipo in ('esquema','unicidad','referencial','consistencia')),
  motor_origen text not null,
  coleccion_origen text not null,
  campo text not null,
  motor_destino text,
  coleccion_destino text,
  campo_destino text,
  schema jsonb,
  creado_en timestamptz default now()
);

-- Tabla de auditoria (Multi-Tenant)
create table if not exists auditoria_violaciones (
  id uuid primary key default gen_random_uuid(),
  usuario text references usuarios_sistema(usuario) on delete cascade,
  regla_id uuid references reglas(id) on delete cascade,
  tipo text not null,
  motores_involucrados text not null,
  dato_afectado jsonb,
  detectado_en timestamptz default now()
);

-- Tabla de conexiones (Multi-Tenant)
create table if not exists conexiones_motores (
  usuario text references usuarios_sistema(usuario) on delete cascade,
  motor text not null,
  config jsonb not null,
  actualizado_en timestamptz default now(),
  primary key (usuario, motor)
);

-- Seguridad: activar Row Level Security sin politicas publicas.
-- Asi la anon key (expuesta en clientes) no puede leer hashes de contrasenas ni credenciales.
-- La app se conecta desde el servidor con la service_role key, que ignora RLS.
alter table usuarios_sistema enable row level security;
alter table reglas enable row level security;
alter table auditoria_violaciones enable row level security;
alter table conexiones_motores enable row level security;

create index if not exists idx_auditoria_usuario_regla on auditoria_violaciones (usuario, regla_id);
create index if not exists idx_reglas_usuario on reglas (usuario);

-- Eventos de uso del producto (dashboard de utilización). Gestionado también con Liquibase.
create table if not exists eventos_uso (
  id bigint generated always as identity primary key,
  usuario text references usuarios_sistema(usuario) on delete cascade,
  accion text not null,
  detalle jsonb default '{}'::jsonb,
  creado_en timestamptz default now()
);
alter table eventos_uso enable row level security;
create index if not exists idx_eventos_uso_fecha on eventos_uso (creado_en);

-- Actividad de los usuarios para el panel de administrador. Gestionado también con Liquibase (004).
create table if not exists sesiones_usuario (
  id uuid primary key default gen_random_uuid(),
  usuario text references usuarios_sistema(usuario) on delete cascade,
  origen text not null default 'web',
  ip text,
  navegador text,
  sistema text,
  dispositivo text,
  idioma text,
  zona_horaria text,
  user_agent text,
  inicio timestamptz default now(),
  ultima_actividad timestamptz default now(),
  fin timestamptz,
  motivo_cierre text
);
alter table sesiones_usuario enable row level security;
create index if not exists idx_sesiones_usuario on sesiones_usuario (usuario, inicio);
create table if not exists intentos_login (
  id bigint generated always as identity primary key,
  usuario text not null,
  exito boolean not null,
  es_admin boolean not null default false,
  bloqueado boolean not null default false,
  origen text not null default 'web',
  ip text,
  navegador text,
  sistema text,
  creado_en timestamptz default now()
);
alter table intentos_login enable row level security;
create index if not exists idx_intentos_login on intentos_login (usuario, creado_en);
create index if not exists idx_eventos_uso_usuario on eventos_uso (usuario, creado_en);

-- Bitácora del administrador. Gestionado también con Liquibase (005).
create table if not exists bitacora_admin (
  id bigint generated always as identity primary key,
  administrador text not null,
  accion text not null,
  detalle jsonb default '{}'::jsonb,
  ip text,
  creado_en timestamptz default now()
);
alter table bitacora_admin enable row level security;
create index if not exists idx_bitacora_admin_fecha on bitacora_admin (creado_en);
