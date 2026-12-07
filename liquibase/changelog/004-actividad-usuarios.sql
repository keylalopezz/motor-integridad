--liquibase formatted sql

--changeset datastack:004-sesiones-usuario
--comment: Sesiones de la aplicación web (IP, navegador, sistema, duración) para el panel de administrador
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
--rollback drop table if exists sesiones_usuario cascade;

--changeset datastack:004-intentos-login
--comment: Intentos de inicio de sesión (correctos y fallidos) de usuarios y del administrador
create table if not exists intentos_login (
  id bigint generated always as identity primary key,
  usuario text not null,
  exito boolean not null,
  es_admin boolean not null default false,
  origen text not null default 'web',
  ip text,
  navegador text,
  sistema text,
  creado_en timestamptz default now()
);
alter table intentos_login enable row level security;
create index if not exists idx_intentos_login on intentos_login (usuario, creado_en);
--rollback drop table if exists intentos_login cascade;

--changeset datastack:004-indice-eventos-usuario
--comment: Consulta del historial de un usuario en el panel de administrador
create index if not exists idx_eventos_uso_usuario on eventos_uso (usuario, creado_en);
--rollback drop index if exists idx_eventos_uso_usuario;
