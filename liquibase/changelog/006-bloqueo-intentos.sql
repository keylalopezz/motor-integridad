--liquibase formatted sql

--changeset datastack:006-intentos-bloqueados
--comment: Marca los intentos rechazados por bloqueo temporal (no cuentan para alargar el bloqueo)
alter table intentos_login add column if not exists bloqueado boolean not null default false;
--rollback alter table intentos_login drop column if exists bloqueado;
