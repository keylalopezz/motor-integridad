"""Sesiones web e intentos de inicio de sesión (tablas ``sesiones_usuario`` e ``intentos_login``).

Alimenta el panel de administrador: desde dónde (IP, navegador, sistema, dispositivo) y durante
cuánto tiempo usa cada persona la aplicación, y qué intentos de acceso fallaron.

Como en ``MetricasUso``, si las tablas aún no existen (migración pendiente) la aplicación sigue
funcionando: las escrituras se ignoran y se anotan en el log.
"""

from datetime import datetime, timezone
from typing import Dict, Optional

from .supabase_client import SupabaseClient
from .registro_logs import obtener_logger

log = obtener_logger("sesiones")

_CAMPOS_CLIENTE = ("ip", "navegador", "sistema", "dispositivo", "idioma", "zona_horaria", "user_agent")


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


class RegistroSesiones:
    """Abre, mantiene y cierra las sesiones de los usuarios y guarda los intentos de acceso."""

    def __init__(self):
        self.supabase = SupabaseClient().get_client()

    def iniciar(self, usuario: str, cliente: Optional[Dict] = None, origen: str = "web") -> Optional[str]:
        """Crea la sesión y devuelve su id (``None`` si no se pudo guardar)."""
        if not self.supabase or not usuario:
            return None
        fila = {"usuario": usuario, "origen": origen,
                **{k: (cliente or {}).get(k) for k in _CAMPOS_CLIENTE}}
        try:
            res = self.supabase.table("sesiones_usuario").insert(fila).execute()
            return (res.data or [{}])[0].get("id")
        except Exception as e:
            log.warning("No se pudo registrar la sesión: %s", type(e).__name__, extra={"usuario": usuario})
            return None

    def marcar_actividad(self, sesion_id: Optional[str]) -> None:
        """Actualiza la última actividad de la sesión (la duración se calcula con ella si no hay cierre)."""
        if not self.supabase or not sesion_id:
            return
        try:
            self.supabase.table("sesiones_usuario").update({"ultima_actividad": _ahora()}).eq("id", sesion_id).execute()
        except Exception:
            pass

    def cerrar(self, sesion_id: Optional[str], motivo: str) -> None:
        """Cierra la sesión con ``motivo`` (``logout`` o ``sesion_expirada``)."""
        if not self.supabase or not sesion_id:
            return
        ahora = _ahora()
        try:
            self.supabase.table("sesiones_usuario").update(
                {"fin": ahora, "ultima_actividad": ahora, "motivo_cierre": motivo}).eq("id", sesion_id).execute()
        except Exception as e:
            log.warning("No se pudo cerrar la sesión: %s", type(e).__name__)

    def registrar_intento(self, usuario: str, exito: bool, cliente: Optional[Dict] = None,
                          es_admin: bool = False, origen: str = "web") -> None:
        """Guarda un intento de inicio de sesión (el nombre tal como se escribió, aunque no exista)."""
        if not self.supabase:
            return
        cliente = cliente or {}
        try:
            self.supabase.table("intentos_login").insert({
                "usuario": (usuario or "").strip()[:60] or "(vacío)", "exito": exito, "es_admin": es_admin,
                "origen": origen, "ip": cliente.get("ip"), "navegador": cliente.get("navegador"),
                "sistema": cliente.get("sistema")}).execute()
        except Exception as e:
            log.warning("No se pudo registrar el intento de acceso: %s", type(e).__name__)
