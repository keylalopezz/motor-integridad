"""Cuenta del administrador de la plataforma.

No vive en ``usuarios_sistema``: sus credenciales se definen en los secretos de Streamlit Cloud
(o en ``.env``), nunca en el código:

- ``ADMIN_USUARIO``: nombre de la cuenta;
- ``ADMIN_PASSWORD_HASH``: hash bcrypt de la contraseña (``python scripts/hash_admin.py``).

El administrador ve la actividad de los usuarios, exporta informes y gestiona las cuentas
(eliminarlas o restablecer su contraseña, ver ``gestion_usuarios``). Nunca ve sus contraseñas
ni el contenido de sus bases de datos.
"""

import hmac
from typing import Tuple

import bcrypt

from .supabase_client import obtener_config
from .registro_logs import obtener_logger

log = obtener_logger("administrador")


def admin_configurado() -> bool:
    """Indica si existen las credenciales del administrador en la configuración."""
    return bool(obtener_config("ADMIN_USUARIO") and obtener_config("ADMIN_PASSWORD_HASH"))


# Nombres que nadie puede registrar, para que ninguna cuenta se confunda con la del administrador
NOMBRES_RESERVADOS = {"admin", "administrador", "administrator", "root", "soporte"}


def es_cuenta_admin(usuario: str) -> bool:
    """Indica si el nombre escrito en el login es el de la cuenta de administrador configurada."""
    esperado = obtener_config("ADMIN_USUARIO")
    if not (esperado and admin_configurado()):
        return False
    return hmac.compare_digest((usuario or "").strip().lower().encode(), esperado.strip().lower().encode())


def nombre_reservado(usuario: str) -> bool:
    """Nombres que no se pueden usar para crear cuentas de usuario."""
    return (usuario or "").strip().lower() in NOMBRES_RESERVADOS or es_cuenta_admin(usuario)


def generar_hash(password: str) -> str:
    """Hash bcrypt para guardar en ``ADMIN_PASSWORD_HASH``."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verificar_admin(usuario: str, password: str) -> Tuple[bool, str]:
    """Comprueba las credenciales del administrador; devuelve ``(exito, mensaje)``."""
    esperado = obtener_config("ADMIN_USUARIO")
    hash_guardado = obtener_config("ADMIN_PASSWORD_HASH")
    if not (esperado and hash_guardado):
        return False, "El acceso de administrador no está configurado."
    # compare_digest evita deducir el nombre por el tiempo de respuesta
    nombre_ok = hmac.compare_digest((usuario or "").strip().lower().encode(), esperado.strip().lower().encode())
    try:
        clave_ok = bcrypt.checkpw((password or "").encode("utf-8"), hash_guardado.encode("utf-8"))
    except ValueError:
        log.error("ADMIN_PASSWORD_HASH no es un hash bcrypt válido")
        return False, "El acceso de administrador está mal configurado."
    if nombre_ok and clave_ok:
        log.info("Inicio de sesión del administrador")
        return True, "Acceso de administrador concedido."
    log.warning("Intento fallido de acceso de administrador")
    return False, "Credenciales de administrador incorrectas."
