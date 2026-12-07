--liquibase formatted sql

--changeset datastack:005-bitacora-admin
--comment: Bitácora del administrador: qué consultó y qué exportó (no se puede editar desde la aplicación)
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
--rollback drop table if exists bitacora_admin cascade;
