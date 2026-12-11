# Motor de Integridad Multibase NoSQL

Este proyecto es un **Motor de Integridad** dinámico y versátil que permite imponer reglas de integridad (esquema, unicidad, referencial y consistencia) sobre múltiples bases de datos NoSQL que no soportan estas restricciones nativamente (MongoDB, Redis, Cassandra).

A diferencia de sistemas estáticos, este motor está diseñado para ser **agnóstico de infraestructura**: los usuarios pueden conectar dinámicamente sus propias bases de datos NoSQL alojadas en la nube (ej. MongoDB Atlas, Upstash, Datastax Astra) directamente desde la interfaz de usuario, haciendo de este sistema una herramienta versátil y lista para producción.

## Arquitectura

El sistema sigue el patrón **MVC (Modelo-Vista-Controlador)**:

- **Vista**: Aplicación interactiva construida en **Streamlit**. Permite a los usuarios iniciar sesión, configurar las credenciales de sus bases de datos en la nube, definir reglas y visualizar el tablero de violaciones.
- **Modelo**: Contiene el motor de reglas, el validador, verificador batch, el registro de auditoría y los adaptadores de conexión a los motores NoSQL.
- **Controlador**: Orquesta las peticiones de la Vista interactuando con el Modelo.
- **Control-plane**: Utiliza **Supabase** (PostgreSQL) para almacenar la configuración de conexiones de los usuarios, las reglas de integridad y el historial de auditoría de manera centralizada.

## Funcionalidades Principales

1. **Configuración Dinámica (Cloud-Native)**: Conecta tus propias bases de datos MongoDB, Redis y Cassandra desde la interfaz web, sin necesidad de tocar código ni archivos de configuración locales.
2. **Validación de Esquema**: Rechaza documentos que no cumplan con el JSON Schema estipulado.
3. **Control de Unicidad**: Evita datos duplicados en colecciones NoSQL.
4. **Integridad Referencial Inter-Base**: Asegura que una referencia en un motor (ej. Cassandra) exista en otro motor (ej. MongoDB).
5. **Consistencia de Datos**: Detecta desincronizaciones entre datos replicados en distintos motores.
6. **Dashboard de Auditoría**: Visualiza todas las violaciones de integridad detectadas en tiempo real.
7. **Integraciones**: CLI `motor` para la terminal y la automatización, reporte en **Excel (Office)** e **Issues de GitHub** con las anomalías.
8. **No funcionales**: sesiones con expiración por inactividad, historial de escaneos, caché por usuario, logs (visor en Monitor) y telemetría de uso y rendimiento.

## Requisitos Previos

- Python 3.11+
- Proyecto en [Supabase](https://supabase.com/) (para el control-plane).

## Configuración e Instalación

### 1. Clonar e Instalar Dependencias

```bash
pip install -r requirements.txt
```

### 2. Configurar Supabase

1. Crea un proyecto en Supabase.
2. Ejecuta el script `supabase_schema.sql` en el SQL Editor de tu proyecto en Supabase para crear las tablas necesarias (`reglas`, `auditoria_violaciones`, `conexiones_motores`, `usuarios_sistema`).
   - Si tu proyecto ya tiene datos, ejecuta en su lugar `supabase_migracion_seguridad.sql` (activa RLS sin borrar nada).
3. Renombra `.env.example` a `.env` y completa:

```env
SUPABASE_URL=https://xxxx.supabase.co
SUPABASE_KEY=tu_service_role_key   # Project Settings > API > service_role
ENCRYPTION_KEY=clave_fernet         # cifra las credenciales de los motores
```

Genera la `ENCRYPTION_KEY` con:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 3. Ejecutar la Aplicación

Inicia la interfaz de usuario con Streamlit:

```bash
streamlit run vista/app.py
```

### 4. Pruebas

```bash
pytest
```

### 5. Verificar conexiones

```bash
python verificar_conexiones.py            # Supabase, ENCRYPTION_KEY y motores con credenciales en .env
python verificar_conexiones.py <usuario>  # motores que ese usuario guardó en la app
```

## Despliegue en Streamlit Community Cloud

1. Sube el proyecto a un repositorio de GitHub (el `.gitignore` excluye `.env`).
2. En [share.streamlit.io](https://share.streamlit.io) pulsa **Create app** y elige el repositorio.
3. **Main file path:** `vista/app.py`. En *Advanced settings* elige Python 3.12.
4. En **Secrets** pega el contenido de `.streamlit/secrets.toml.example` con tus valores reales.
5. Deploy. Las bases MongoDB Atlas / Upstash / Astra deben aceptar conexiones desde cualquier IP (`0.0.0.0/0`).

## Documentación y automatización

Cada *push* a `main` dispara dos automatizaciones:

1. **Streamlit Community Cloud** redespliega la aplicación en <https://motor-integridad.streamlit.app/>.
2. **GitHub Actions** (`.github/workflows/documentacion.yml`) ejecuta las pruebas y genera desde el repositorio:
   - los diagramas UML del SRS y del SAD a partir de sus fuentes PlantUML (`docs/diagramas/*.puml`);
   - los diagramas de clases y paquetes extraídos del código con pyreverse;
   - la referencia de la API de `modelo` y `controlador` con pdoc;
   - el manual técnico y de usuario (`manual/`) con MkDocs.

   El resultado se publica en GitHub Pages y queda descargable como artefacto `documentacion-tecnica`
   en la pestaña **Actions**. Para generarlo en local: `python scripts/generar_documentacion.py`.

Los informes del proyecto (Semana 1, FD01 Factibilidad, FD02 Visión, FD03 SRS, FD04 SAD, FD05 Informe Final,
Diccionario de Datos y Estándar de Programación) están en `docs/informes/` en formato Word y PDF; las
versiones de la Unidad 1 se conservan en `docs/informes/unidad1/`.

**Evidencia de uso:** videos de clientes usando la aplicación en
[Google Drive](https://drive.google.com/drive/folders/1yJxvvEUp0lCrV_BNQXPvFqr8i72_AzH8).

## Uso del Sistema

1. **Autenticación**: Inicia sesión en la aplicación web.
2. **Conexiones**: Ve a la pestaña de "Conexiones" y registra las URIs/credenciales de tus bases de datos NoSQL alojadas en la nube.
3. **Reglas**: Define reglas de esquema, unicidad, o referenciales entre las bases configuradas.
4. **Verificación**: Ejecuta el validador para detectar inconsistencias en tus datos en la nube.
5. **Dashboard**: Revisa el reporte de las violaciones de integridad detectadas.

## CLI `motor`

```bash
pip install .                 # o: pip install "git+https://github.com/keylalopezz/motor-integridad.git"
motor --help
motor demo --excel reporte.xlsx                                            # sin cuenta ni bases de datos
motor validar ejemplos/registro_invalido.json --esquema ejemplos/esquema_usuario.json
motor escanear --usuario tu_usuario --excel reporte.xlsx --github-issue     # usa el .env
```

Guía completa: `manual/integraciones.md` (publicada en GitHub Pages).

## Estructura del Proyecto

```text
motor-integridad/
├── .env                # Credenciales del control-plane (Supabase)
├── requirements.txt    # Dependencias del proyecto
├── supabase_schema.sql # Esquema SQL para inicializar Supabase
├── supabase_migracion_seguridad.sql # Activa RLS en proyectos existentes
├── tests/              # Pruebas unitarias (pytest)
├── docs/informes/      # Semana 1, FD01-FD05, Diccionario de Datos y Estándar (Word y PDF)
├── docs/diagramas/     # Fuentes PlantUML de los diagramas UML
├── manual/             # Manual técnico y de usuario (MkDocs)
├── scripts/            # Generación automática de la documentación
├── .github/workflows/  # Pruebas y documentación en GitHub Actions
├── README.md           # Documentación del proyecto
├── modelo/             # Lógica de negocio, adaptadores, integraciones (Excel, GitHub) y logs
├── controlador/        # Orquestadores entre Vista y Modelo
├── motor_cli/          # CLI `motor` (validar, reglas, escanear, reporte, demo)
├── ejemplos/           # Esquema y registros de ejemplo para la CLI
├── pyproject.toml      # Paquete instalable con pip (comando `motor`)
└── vista/              # Interfaz gráfica en Streamlit
```