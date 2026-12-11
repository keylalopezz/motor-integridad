# Motor de Integridad Multibase NoSQL

[![Pruebas y documentación técnica](https://github.com/keylalopezz/motor-integridad/actions/workflows/documentacion.yml/badge.svg)](https://github.com/keylalopezz/motor-integridad/actions/workflows/documentacion.yml)
[![Infraestructura (Terraform)](https://github.com/keylalopezz/motor-integridad/actions/workflows/infraestructura.yml/badge.svg)](https://github.com/keylalopezz/motor-integridad/actions/workflows/infraestructura.yml)
[![Base de datos (Liquibase)](https://github.com/keylalopezz/motor-integridad/actions/workflows/liquibase.yml/badge.svg)](https://github.com/keylalopezz/motor-integridad/actions/workflows/liquibase.yml)
[![Copias de seguridad](https://github.com/keylalopezz/motor-integridad/actions/workflows/respaldo.yml/badge.svg)](https://github.com/keylalopezz/motor-integridad/actions/workflows/respaldo.yml)
[![Release y despliegue](https://github.com/keylalopezz/motor-integridad/actions/workflows/release.yml/badge.svg)](https://github.com/keylalopezz/motor-integridad/actions/workflows/release.yml)
[![Integraciones](https://github.com/keylalopezz/motor-integridad/actions/workflows/integraciones.yml/badge.svg)](https://github.com/keylalopezz/motor-integridad/actions/workflows/integraciones.yml)
[![Mantener activos los servicios](https://github.com/keylalopezz/motor-integridad/actions/workflows/mantener-activo.yml/badge.svg)](https://github.com/keylalopezz/motor-integridad/actions/workflows/mantener-activo.yml)

Plataforma web que define y aplica reglas de integridad (esquema, unicidad, integridad referencial y
consistencia) sobre bases de datos NoSQL heterogéneas: **MongoDB Atlas**, **Redis (Upstash)** y
**Cassandra (DataStax Astra)**, con Supabase como base de control.

| | |
|---|---|
| Aplicación desplegada | <https://motor-integridad.streamlit.app/> |
| Manual técnico, diagramas y API | <https://keylalopezz.github.io/motor-integridad/> |
| Repositorio de despliegue | <https://github.com/keylalopezz/motor-integridad> |
| Evidencia de uso | Videos de clientes en [Google Drive](https://drive.google.com/drive/folders/1yJxvvEUp0lCrV_BNQXPvFqr8i72_AzH8) |
| Curso | SI783 Base de Datos II · Universidad Privada de Tacna |
| Docente | Ing. Patrick José Cuadros Quiroga |
| Integrantes | Keyla Noelia Lopez Ojeda (2023078690) · Adrian Fabricio Salas Acuña (2021069829) |

> **¿La aplicación aparece dormida?** Los planes gratuitos de Streamlit duermen las apps sin visitas. Pulsa
> **«Yes, get this app back up!»** y estará disponible en alrededor de un minuto. El flujo `mantener-activo.yml`
> la visita cada 4 horas, junto con Supabase y los tres motores, para evitarlo.

## Integraciones (reto) y CLI

El motor se integra con **tres herramientas**: una **CLI** (`motor`), **Microsoft Office** (reporte Excel) y
**GitHub** (Issues con las anomalías). Para probarlo sin cuentas ni bases de datos:

```bash
pip install "git+https://github.com/keylalopezz/motor-integridad.git"
motor demo --excel reporte.xlsx        # detecta las 7 violaciones del conjunto de prueba y genera el Excel
motor validar ejemplos/registros_lote.json --esquema ejemplos/esquema_usuario.json
motor --help
```

| Integración | Evidencia en el repositorio |
|---|---|
| CLI `motor` (`motor_cli/`) | `motor --help`; flujo `integraciones.yml` (instala con `pip` y ejecuta los comandos) |
| Office · Excel (`modelo/integraciones/excel.py`) | Botón *Descargar Excel* en Reportes; artefacto `reportes-integraciones` del flujo |
| GitHub · Issues (`modelo/integraciones/github_issues.py`) | Pestaña **Issues** (etiqueta `integridad-de-datos`), creados por la app, la CLI o el flujo |

**Características no funcionales:** sesiones con expiración por inactividad, historial de escaneos y de auditoría,
caché por usuario (`st.cache_data`), logs con `logging` (visor en *Monitor*) y telemetría de uso y rendimiento
(Dashboard). Detalle completo en el manual: *Integraciones, CLI y no funcionales*.

## Automatizaciones (GitHub Actions)

| Flujo | Qué hace | Reporte |
|---|---|---|
| `documentacion.yml` | Pruebas, diagramas UML (PlantUML, pyreverse), API (pdoc) y manual (MkDocs) en GitHub Pages | Artefacto `documentacion-tecnica` |
| `readme.yml` | Regenera la sección de documentación de este README | Commit automático |
| `infraestructura.yml` | Terraform: formato, validación, pruebas con proveedores simulados y costos; `plan`/`apply` manual | `reporte-infraestructura` |
| `liquibase.yml` | Crea/actualiza los objetos de la base de datos con Liquibase | `reporte-liquibase` |
| `respaldo.yml` | Copia de seguridad semanal cifrada de Supabase, MongoDB, Redis y Cassandra | `respaldo-N` (30 días) |
| `release.yml` | Con una etiqueta `vX.Y.Z`: pruebas, Release con el paquete, migración y despliegue verificado | Release de GitHub |
| `integraciones.yml` | Instala la CLI con `pip`, valida registros, escanea el conjunto de prueba, genera el Excel y crea el Issue | `reportes-integraciones` + Issue |
| `mantener-activo.yml` | Cada 4 horas: consulta Supabase, hace ping a MongoDB, Redis y Cassandra y despierta la app | `reporte-mantener-activo-N` |

Secretos usados (Settings → Secrets and variables → Actions): `SUPABASE_URL`, `SUPABASE_KEY`,
`ENCRYPTION_KEY` (respaldos y mantener activo), `MOTOR_USUARIO` y `MOTOR_PASSWORD` (cuenta para el escaneo real
y para mantener activas sus conexiones), `LIQUIBASE_URL`, `LIQUIBASE_USERNAME`, `LIQUIBASE_PASSWORD` (migraciones) y,
solo para aprovisionar con Terraform, las claves de Supabase, Atlas, Upstash y Astra (ver `infra/`).

Instalación y uso de la aplicación: [README_APP.md](README_APP.md).

<!-- AUTO-DOC:INICIO -->
## Documentación generada automáticamente

> Sección generada por `scripts/generar_readme.py` (GitHub Actions). No editar a mano.

### Diccionario de datos

**Base de control (Supabase / PostgreSQL)**

#### `usuarios_sistema`

Cuentas de acceso a la plataforma

| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `id` | uuid | PK | default gen_random_uuid() | Identificador único |
| `usuario` | text |  | unique not null | Nombre del usuario propietario |
| `password_hash` | text |  | not null | Contraseña cifrada con bcrypt |
| `creado_en` | timestamptz |  | default now() | Fecha y hora de creación |
| `ultimo_acceso` | timestamptz |  | default now() | Última actividad del usuario |

#### `reglas`

Reglas de integridad definidas por cada usuario

| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `id` | uuid | PK | default gen_random_uuid() | Identificador único |
| `usuario` | text | FK → usuarios_sistema.usuario | on delete cascade | Nombre del usuario propietario |
| `tipo` | text |  | not null check (tipo in ('esquema','unicidad','referencial','consistencia')) | Tipo de regla: esquema, unicidad, referencial o consistencia |
| `motor_origen` | text |  | not null | Motor donde se evalúa la regla |
| `coleccion_origen` | text |  | not null | Colección, prefijo o tabla evaluada |
| `campo` | text |  | not null | Campo evaluado o de cruce |
| `motor_destino` | text |  |  | Motor de referencia (reglas entre motores) |
| `coleccion_destino` | text |  |  | Colección de referencia |
| `campo_destino` | text |  |  | Campo de referencia |
| `schema` | jsonb |  |  | JSON Schema de la regla de esquema |
| `creado_en` | timestamptz |  | default now() | Fecha y hora de creación |

#### `auditoria_violaciones`

Anomalías detectadas por la validación y el escaneo batch

| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `id` | uuid | PK | default gen_random_uuid() | Identificador único |
| `usuario` | text | FK → usuarios_sistema.usuario | on delete cascade | Nombre del usuario propietario |
| `regla_id` | uuid | FK → reglas.id | on delete cascade | Regla incumplida |
| `tipo` | text |  | not null | Tipo de regla: esquema, unicidad, referencial o consistencia |
| `motores_involucrados` | text |  | not null | Motores donde se detectó la anomalía |
| `dato_afectado` | jsonb |  |  | Registro que incumple la regla |
| `detectado_en` | timestamptz |  | default now() | Fecha y hora de detección |

#### `conexiones_motores`

Credenciales cifradas de cada motor NoSQL por usuario

| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `usuario` | text | PK | on delete cascade | Nombre del usuario propietario |
| `motor` | text | PK | not null | mongodb, redis o cassandra |
| `config` | jsonb |  | not null | Credenciales cifradas con Fernet |
| `actualizado_en` | timestamptz |  | default now() | Fecha de la última actualización |

#### `eventos_uso`

Eventos de utilización del producto (dashboard de uso)

| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `id` | bigint | PK | generated always as identity | Identificador único |
| `usuario` | text | FK → usuarios_sistema.usuario | on delete cascade | Nombre del usuario propietario |
| `accion` | text |  | not null | login, registro, conexion, regla, validacion o escaneo |
| `detalle` | jsonb |  | default '{}'::jsonb | Datos adicionales del evento |
| `creado_en` | timestamptz |  | default now() | Fecha y hora de creación |

#### `sesiones_usuario`



| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `id` | uuid | PK | default gen_random_uuid() | Identificador único |
| `usuario` | text | FK → usuarios_sistema.usuario | on delete cascade | Nombre del usuario propietario |
| `origen` | text |  | not null default 'web' |  |
| `ip` | text |  |  |  |
| `navegador` | text |  |  |  |
| `sistema` | text |  |  |  |
| `dispositivo` | text |  |  |  |
| `idioma` | text |  |  |  |
| `zona_horaria` | text |  |  |  |
| `user_agent` | text |  |  |  |
| `inicio` | timestamptz |  | default now() |  |
| `ultima_actividad` | timestamptz |  | default now() |  |
| `fin` | timestamptz |  |  |  |
| `motivo_cierre` | text |  |  |  |

#### `intentos_login`



| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `id` | bigint | PK | generated always as identity | Identificador único |
| `usuario` | text |  | not null | Nombre del usuario propietario |
| `exito` | boolean |  | not null |  |
| `es_admin` | boolean |  | not null default false |  |
| `origen` | text |  | not null default 'web' |  |
| `ip` | text |  |  |  |
| `navegador` | text |  |  |  |
| `sistema` | text |  |  |  |
| `creado_en` | timestamptz |  | default now() | Fecha y hora de creación |

#### `bitacora_admin`



| Columna | Tipo | Llave | Restricciones | Descripción |
|---|---|---|---|---|
| `id` | bigint | PK | generated always as identity | Identificador único |
| `administrador` | text |  | not null |  |
| `accion` | text |  | not null | login, registro, conexion, regla, validacion o escaneo |
| `detalle` | jsonb |  | default '{}'::jsonb | Datos adicionales del evento |
| `ip` | text |  |  |  |
| `creado_en` | timestamptz |  | default now() | Fecha y hora de creación |

**Motores NoSQL validados (caso de estudio)**

| Motor | Colección / clave | Campos | Descripción |
|---|---|---|---|
| MongoDB Atlas | `tienda.usuarios` | _id, nombre, email, edad | Clientes de la tienda (caso de estudio) |
| MongoDB Atlas | `tienda.pedidos` | _id, usuario_id, total, estado | Pedidos; usuario_id → usuarios._id |
| Upstash Redis | `usuarios:&lt;id&gt; / pedidos:&lt;id&gt;` | JSON o hash con los mismos campos | Réplica en caché de usuarios y pedidos |
| DataStax Astra | `tienda.pagos` | id, pedido_id, monto, transaccion | Pagos; pedido_id → pedidos._id |

### Diagrama entidad-relación

```mermaid
erDiagram
    usuarios_sistema {
        uuid id PK
        text usuario
        text password_hash
        timestamptz creado_en
        timestamptz ultimo_acceso
    }
    reglas {
        uuid id PK
        text usuario FK
        text tipo
        text motor_origen
        text coleccion_origen
        text campo
        text motor_destino
        text coleccion_destino
        text campo_destino
        jsonb schema
        timestamptz creado_en
    }
    auditoria_violaciones {
        uuid id PK
        text usuario FK
        uuid regla_id FK
        text tipo
        text motores_involucrados
        jsonb dato_afectado
        timestamptz detectado_en
    }
    conexiones_motores {
        text usuario PK
        text motor PK
        jsonb config
        timestamptz actualizado_en
    }
    eventos_uso {
        bigint id PK
        text usuario FK
        text accion
        jsonb detalle
        timestamptz creado_en
    }
    sesiones_usuario {
        uuid id PK
        text usuario FK
        text origen
        text ip
        text navegador
        text sistema
        text dispositivo
        text idioma
        text zona_horaria
        text user_agent
        timestamptz inicio
        timestamptz ultima_actividad
        timestamptz fin
        text motivo_cierre
    }
    intentos_login {
        bigint id PK
        text usuario
        boolean exito
        boolean es_admin
        text origen
        text ip
        text navegador
        text sistema
        timestamptz creado_en
    }
    bitacora_admin {
        bigint id PK
        text administrador
        text accion
        jsonb detalle
        text ip
        timestamptz creado_en
    }
    usuarios_sistema ||--o{ reglas : "usuario"
    usuarios_sistema ||--o{ auditoria_violaciones : "usuario"
    reglas ||--o{ auditoria_violaciones : "regla_id"
    usuarios_sistema ||--o{ conexiones_motores : "usuario"
    usuarios_sistema ||--o{ eventos_uso : "usuario"
    usuarios_sistema ||--o{ sesiones_usuario : "usuario"
    mongodb_usuarios ||--o{ mongodb_pedidos : "usuario_id"
    mongodb_pedidos ||--o{ cassandra_pagos : "pedido_id"
    mongodb_usuarios ||--|| redis_usuarios : "consistencia"
```

### Diagrama de clases

```mermaid
classDiagram
    class ControladorAuth {
        -auth
        -sesiones
        +registrar(usuario, password, acepta_privacidad)
        +login(usuario, password, cliente, origen)
        +login_admin(usuario, password, cliente)
        +ingresar(usuario, password, cliente)
        +iniciar_sesion(usuario, cliente)
        +cerrar_sesion(usuario, motivo, duracion_min, sesion_id)
        +actualizar_actividad(usuario, sesion_id)
        +obtener_usuarios_activos(minutos)
    }
    class ControladorReglas {
        -metricas
        -motor
        +crear_regla(regla)
        +obtener_reglas(filtros)
        +eliminar_regla(regla_id, regla)
    }
    class ControladorReporte {
        -auditoria
        +obtener_violaciones(filtros)
    }
    class ControladorVerificacion {
        -metricas
        -origen
        -validador
        -verificador
        +validar_insercion(motor, coleccion, registro)
        +ejecutar_verificacion_batch()
    }
    class Adaptador {
        +existe(coleccion, campo, valor)
        +obtener(coleccion, filtro)
        +contar_duplicados(coleccion, campo, valor)
        +obtener_todos(coleccion)
        +verificar_salud()
        +listar_recursos()
        +obtener_muestra(coleccion, limite)
        +obtener_info_completa()
        +cerrar()
    }
    class CassandraAdapter {
        -_temp_bundle_path
        -cluster
        -keyspace
        -session
        +verificar_salud()
        +obtener_info_completa()
        +listar_recursos()
        +obtener_muestra(coleccion, limite)
        +existe(coleccion, campo, valor)
        +obtener(coleccion, filtro)
        +contar_duplicados(coleccion, campo, valor)
        +obtener_todos(coleccion)
        +cerrar()
    }
    class MemoriaAdapter {
        -colecciones
        -nombre
        +existe(coleccion, campo, valor)
        +obtener(coleccion, filtro)
        +contar_duplicados(coleccion, campo, valor)
        +obtener_todos(coleccion)
        +verificar_salud()
        +listar_recursos()
        +obtener_muestra(coleccion, limite)
    }
    class MongoAdapter {
        -client
        -db
        +verificar_salud()
        +obtener_info_completa()
        +listar_recursos()
        +obtener_muestra(coleccion, limite)
        +existe(coleccion, campo, valor)
        +obtener(coleccion, filtro)
        +contar_duplicados(coleccion, campo, valor)
        +obtener_todos(coleccion)
        +cerrar()
    }
    class RedisAdapter {
        -client
        -host
        +verificar_salud()
        +obtener_info_completa()
        +listar_recursos()
        +obtener_muestra(coleccion, limite)
        +existe(coleccion, campo, valor)
        +obtener(coleccion, filtro)
        +contar_duplicados(coleccion, campo, valor)
        +obtener_todos(coleccion)
        +cerrar()
    }
    class Autenticacion {
        -supabase
        +registrar_usuario(usuario, password, acepta_privacidad)
        +verificar_login(usuario, password)
        +actualizar_actividad(usuario)
        +obtener_usuarios_activos(minutos)
    }
    class BitacoraAdmin {
        -administrador
        -supabase
        +registrar(accion, detalle, ip)
        +obtener(dias, limite)
    }
    class _PDF {
        -pdf
        +seccion(titulo)
        +tabla(filas, columnas, limite)
        +pares(datos)
        +bytes()
    }
    class GestionUsuarios {
        -supabase
        +eliminar(usuario_id)
        +restablecer_password(usuario_id)
    }
    class GestorConexiones {
        -supabase
        -usuario
        +guardar_conexion(motor, config)
        +obtener_conexion(motor)
        +motores_configurados()
        +eliminar_conexion(motor)
    }
    class ErrorGitHub {
        -codigo
    }
    class IntegracionGitHub {
        -api
        -repo
        -timeout
        -token
        +verificar()
        +buscar_issue_abierto(marca)
        +publicar_reporte(usuario, titulo, cuerpo, hay_hallazgos, resumen)
        +crear_issue(titulo, cuerpo, etiquetas)
    }
    class LogAuditoria {
        -supabase
        -usuario
        +registrar_violacion(violacion)
        +registrar_violaciones(violaciones)
        +limpiar_regla(regla_id)
        +obtener_violaciones(filtros)
    }
    class MetricasUso {
        -supabase
        -usuario
        +registrar(accion, detalle)
        +obtener_eventos(dias, todos)
        +obtener_historial(accion, limite)
    }
    class MotorReglas {
        -supabase
        -usuario
        +crear_regla(regla)
        +obtener_reglas(filtros)
        +actualizar_regla(regla_id, datos)
        +eliminar_regla(regla_id)
    }
    class PanelAdmin {
        -avisos
        -supabase
        +cargar(dias)
    }
    class BuferMemoria {
        -registros
        +emit(record)
    }
    class RegistroSesiones {
        -supabase
        +iniciar(usuario, cliente, origen)
        +marcar_actividad(sesion_id)
        +cerrar(sesion_id, motivo)
        +registrar_intento(usuario, exito, cliente, es_admin, origen, bloqueado)
        +intentos_recientes(usuario, minutos, es_admin)
    }
    class SupabaseClient {
        +get_client()
    }
    class Validador {
        -motor_reglas
        -usuario
        +validar_registro(motor, coleccion, registro)
    }
    class VerificadorBatch {
        -_adaptadores
        -_fabrica
        -auditoria
        -duracion_ms
        -errores
        -motor_reglas
        -por_motor
        -registros_revisados
        -usuario
        +ejecutar_verificacion()
    }
    ABC <|-- Adaptador
    Adaptador <|-- CassandraAdapter
    Adaptador <|-- MemoriaAdapter
    Adaptador <|-- MongoAdapter
    Adaptador <|-- RedisAdapter
    Autenticacion --> SupabaseClient
    BitacoraAdmin --> SupabaseClient
    CassandraAdapter --> Cluster
    CassandraAdapter --> PlainTextAuthProvider
    ControladorAuth --> Autenticacion
    ControladorAuth --> RegistroSesiones
    ControladorReglas --> MetricasUso
    ControladorReglas --> MotorReglas
    ControladorReporte --> LogAuditoria
    ControladorVerificacion --> MetricasUso
    ControladorVerificacion --> Validador
    ControladorVerificacion --> VerificadorBatch
    Exception <|-- ErrorGitHub
    GestionUsuarios --> SupabaseClient
    GestorConexiones --> SupabaseClient
    IntegracionGitHub --> ErrorGitHub
    LogAuditoria --> SupabaseClient
    MetricasUso --> SupabaseClient
    MongoAdapter --> MongoClient
    MotorReglas --> SupabaseClient
    PanelAdmin --> SupabaseClient
    RegistroSesiones --> SupabaseClient
    Validador --> MotorReglas
    VerificadorBatch --> LogAuditoria
    VerificadorBatch --> MotorReglas
    _PDF --> FPDF
```

### Diagrama de componentes

```mermaid
flowchart LR
    subgraph Vista["vista (Streamlit)"]
        APP[app.py / login.py]
        P0[Administrador]
        P1[Comunidad]
        P2[Conexiones]
        P3[Dashboard]
        P4[Monitor]
        P5[Reglas]
        P6[Reportes]
        P7[Verificacion]
    end
    subgraph Controlador["controlador"]
        CA[ControladorAuth]
        CR[ControladorReglas]
        CV[ControladorVerificacion]
        CP[ControladorReporte]
    end
    subgraph Modelo["modelo"]
        AU[Autenticacion]
        MR[MotorReglas]
        VA[Validador]
        VB[VerificadorBatch]
        LA[LogAuditoria]
        MU[MetricasUso]
        GC[GestorConexiones]
        AD[[Adaptadores Mongo / Redis / Cassandra]]
        SC[SupabaseClient]
    end
    Vista --> Controlador
    CA --> AU
    CR --> MR
    CV --> VA & VB
    CP --> LA
    Controlador --> MU
    VB --> AD
    VA --> AD
    AD --> GC
    AU & MR & LA & MU & GC --> SC
    SC --> SUPA[(Supabase)]
    AD --> MDB[(MongoDB Atlas)] & RDS[(Upstash Redis)] & CAS[(Astra Cassandra)]
```

### Diagrama de despliegue

```mermaid
flowchart TB
    U([Navegador del usuario]) -- HTTPS --> ST
    subgraph GH["GitHub"]
        REPO[Repositorio git]
        GA[GitHub Actions: pruebas, Terraform, Liquibase, respaldos, release, documentación]
        GP[GitHub Pages: manual técnico]
    end
    subgraph SC["Streamlit Community Cloud"]
        ST[App Streamlit · Python 3.12]
    end
    REPO -- push main --> ST
    REPO --> GA --> GP
    ST -- HTTPS / PostgREST --> SUPA[(Supabase PostgreSQL)]
    ST -- TLS / SRV --> MDB[(MongoDB Atlas M0)]
    ST -- TLS --> RDS[(Upstash Redis)]
    ST -- Secure Connect Bundle --> CAS[(DataStax Astra DB)]
    GA -- Terraform --> MDB & RDS & CAS & SUPA
    GA -- Liquibase --> SUPA
```
<!-- AUTO-DOC:FIN -->
