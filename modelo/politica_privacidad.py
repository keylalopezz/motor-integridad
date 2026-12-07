"""Política de privacidad del Motor de Integridad (Ley N.° 29733, Ley de Protección de Datos Personales).

El texto se muestra en una ventana emergente al crear la cuenta; la aceptación se guarda con su
fecha y con ``VERSION`` en ``usuarios_sistema``. Si el texto cambia de forma relevante, hay que
subir ``VERSION`` para saber qué versión aceptó cada persona.
"""

from .supabase_client import obtener_config

VERSION = "1.1 (07/12/2026)"
CONTACTO_POR_DEFECTO = "las Issues del repositorio github.com/keylalopezz/motor-integridad"


def contacto() -> str:
    """Canal para ejercer los derechos ARCO (``PRIVACIDAD_CONTACTO`` en los secretos)."""
    return obtener_config("PRIVACIDAD_CONTACTO") or CONTACTO_POR_DEFECTO


def texto() -> str:
    """Texto completo de la política, en Markdown."""
    return f"""
**Versión {VERSION}**

En cumplimiento de la **Ley N.° 29733, Ley de Protección de Datos Personales**, y su Reglamento, te
informamos cómo tratamos tus datos al usar el Motor de Integridad Multibase de Datos No SQL.

**1. Responsable.** El equipo Datastack, que desarrolla y administra esta aplicación como proyecto del
curso Base de Datos II de la Universidad Privada de Tacna.

**2. Datos que recogemos.**
- **Cuenta:** nombre de usuario y contraseña. La contraseña se guarda cifrada con *bcrypt*: nadie, ni el
  administrador, puede verla.
- **Conexiones a tus bases de datos:** motor, host, puerto, base de datos, usuario y contraseña o token. Se
  guardan cifrados (*Fernet*) y solo se usan para ejecutar lo que tú pidas.
- **Tu trabajo en la aplicación:** reglas de integridad, validaciones, escaneos y las anomalías detectadas,
  que pueden incluir registros de tus bases de datos.
- **Actividad y seguridad:** fecha y duración de tus sesiones, dirección IP, navegador, sistema operativo,
  tipo de dispositivo, idioma, zona horaria, páginas visitadas, acciones realizadas e intentos de acceso.

**3. Para qué los usamos.**
- Prestarte el servicio: guardar tus reglas y conexiones, escanear y generar reportes.
- Proteger tu cuenta: bloquear temporalmente el acceso tras varios intentos fallidos y detectar accesos
  sospechosos.
- Mejorar la plataforma y mostrar en la página *Comunidad* estadísticas **agregadas y anónimas** (por
  ejemplo, el motor más usado), que nunca te identifican.

**4. Quién puede verlos.** El **administrador** de la plataforma puede consultar tu actividad para dar
soporte y mantener la seguridad. **Nunca ve tus contraseñas ni tokens**, y el host y el usuario de tus
bases de datos le aparecen ocultos en parte. Solo puede cambiar dos cosas de tu cuenta: **restablecer tu
contraseña** (te entrega una temporal si la olvidaste) y **eliminar tu cuenta** (por ejemplo, si lo
pides o si es un duplicado). Cada consulta, exportación y cambio que hace queda registrado en una
bitácora. No vendemos ni cedemos tus datos a terceros.

**5. Dónde se guardan.** En servicios en la nube (Supabase para los datos y Streamlit Community Cloud para
la aplicación), que pueden estar fuera del Perú. Al aceptar, consientes este flujo transfronterizo, que
se realiza solo para prestarte el servicio. La conexión viaja cifrada (HTTPS/TLS).

**6. Cuánto tiempo.** Mientras tu cuenta exista. Al eliminarla se borran tus reglas, anomalías,
conexiones, sesiones y actividad; solo se conservan los intentos de acceso como historial de seguridad.

**7. Tus derechos (ARCO).** Puedes solicitar el **acceso, rectificación, cancelación u oposición** al
tratamiento de tus datos, y revocar tu consentimiento, escribiendo a través de {contacto()}. Si no
quedas conforme con la respuesta, puedes acudir a la Autoridad Nacional de Protección de Datos Personales
del Ministerio de Justicia y Derechos Humanos.

**8. Consentimiento.** Al marcar la casilla y crear tu cuenta declaras haber leído esta política y aceptas
el tratamiento de tus datos para las finalidades descritas. Guardamos la fecha y la versión que aceptaste.
"""
