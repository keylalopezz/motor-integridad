--liquibase formatted sql

--changeset datastack:007-privacidad
--comment: Aceptación de la política de privacidad (Ley 29733) al crear la cuenta
alter table usuarios_sistema add column if not exists privacidad_aceptada_en timestamptz;
alter table usuarios_sistema add column if not exists privacidad_version text;
--rollback alter table usuarios_sistema drop column if exists privacidad_aceptada_en; alter table usuarios_sistema drop column if exists privacidad_version;
