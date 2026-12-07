"""Gestión de cuentas por el administrador: eliminar cuentas y restablecer contraseñas.

Cada acción se identifica por el ``id`` de ``usuarios_sistema`` (no por el nombre), así se puede
borrar una cuenta aunque su nombre tenga espacios o caracteres invisibles que la hagan parecer
duplicada. Las dos acciones quedan en la bitácora del administrador (la registra la vista).

Al eliminar una cuenta, Supabase borra en cascada sus reglas, anomalías, conexiones, eventos y
sesiones (``on delete cascade``). Los intentos de acceso se conservan como historial de seguridad.
"""

import secrets
import string
from typing import Dict, Optional, Tuple

import bcrypt

from .registro_logs import obtener_logger
from .supabase_client import SupabaseClient

log = obtener_logger("administrador")

# Sin caracteres que se confunden al dictarlos o copiarlos (0/O, 1/l/I)
_ALFABETO = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")
LARGO_TEMPORAL = 12

# Qué se borra junto con la cuenta (para avisar antes de confirmar)
DATOS_EN_CASCADA = ("reglas de integridad", "anomalías detectadas", "conexiones a bases de datos (cifradas)",
                    "historial de actividad y sesiones")


def nombre_visible(nombre: Optional[str]) -> str:
    """Nombre con los espacios e invisibles a la vista: ``'Gordo '`` -> ``«Gordo␣»``."""
    texto = "".join("␣" if c == " " else (c if c.isprintable() and c.isascii() else f"<U+{ord(c):04X}>")
                    for c in (nombre or ""))
    return f"«{texto}»"


def password_temporal() -> str:
    """Contraseña aleatoria de un solo uso para entregar a la persona."""
    return "".join(secrets.choice(_ALFABETO) for _ in range(LARGO_TEMPORAL))


class GestionUsuarios:
    """Acciones del administrador sobre ``usuarios_sistema``."""

    def __init__(self):
        self.supabase = SupabaseClient().get_client()

    def _cuenta(self, usuario_id) -> Optional[Dict]:
        res = self.supabase.table("usuarios_sistema").select("id, usuario").eq("id", usuario_id).execute()
        return (res.data or [None])[0]

    def eliminar(self, usuario_id) -> Tuple[bool, str, Optional[str]]:
        """Borra la cuenta y, en cascada, todos sus datos. Devuelve ``(exito, mensaje, nombre)``."""
        if not self.supabase:
            return False, "Error de conexión a Supabase.", None
        try:
            cuenta = self._cuenta(usuario_id)
            if not cuenta:
                return False, "La cuenta ya no existe.", None
            self.supabase.table("usuarios_sistema").delete().eq("id", usuario_id).execute()
            log.warning("Cuenta eliminada por el administrador", extra={"usuario": cuenta["usuario"]})
            return True, f"Cuenta {nombre_visible(cuenta['usuario'])} eliminada con todos sus datos.", cuenta["usuario"]
        except Exception as e:
            log.error("No se pudo eliminar la cuenta: %s", type(e).__name__)
            return False, "No se pudo eliminar la cuenta. Intenta de nuevo en unos minutos.", None

    def restablecer_password(self, usuario_id) -> Tuple[bool, str, Optional[str], Optional[str]]:
        """Pone una contraseña temporal. Devuelve ``(exito, mensaje, nombre, contraseña temporal)``.

        Solo se guarda su hash bcrypt: la contraseña en claro se muestra una vez al administrador.
        """
        if not self.supabase:
            return False, "Error de conexión a Supabase.", None, None
        try:
            cuenta = self._cuenta(usuario_id)
            if not cuenta:
                return False, "La cuenta ya no existe.", None, None
            temporal = password_temporal()
            hash_nuevo = bcrypt.hashpw(temporal.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            self.supabase.table("usuarios_sistema").update({"password_hash": hash_nuevo}).eq("id", usuario_id).execute()
            log.warning("Contraseña restablecida por el administrador", extra={"usuario": cuenta["usuario"]})
            return True, "Contraseña restablecida.", cuenta["usuario"], temporal
        except Exception as e:
            log.error("No se pudo restablecer la contraseña: %s", type(e).__name__)
            return False, "No se pudo restablecer la contraseña. Intenta de nuevo en unos minutos.", None, None
