"""Sesiones web e intentos de inicio de sesión (tablas ``sesiones_usuario`` e ``intentos_login``).

Alimenta el panel de administrador: desde dónde (IP, navegador, sistema, dispositivo) y durante
cuánto tiempo usa cada persona la aplicación, y qué intentos de acceso fallaron.

Como en ``MetricasUso``, si las tablas aún no existen (migración pendiente) la aplicación sigue
funcionando: las escrituras se ignoran y se anotan en el log.
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .supabase_client import SupabaseClient
from .registro_logs import obtener_logger

log = obtener_logger("sesiones")

_NOMBRE_SEGURO = re.compile(r"[A-Za-z0-9_.@-]{1,60}")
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
                          es_admin: bool = False, origen: str = "web", bloqueado: bool = False) -> None:
        """Guarda un intento de inicio de sesión (el nombre tal como se escribió, aunque no exista).

        ``bloqueado`` marca los intentos rechazados por un bloqueo temporal vigente.
        """
        if not self.supabase:
            return
        cliente = cliente or {}
        fila = {"usuario": (usuario or "").strip()[:60] or "(vacío)", "exito": exito, "es_admin": es_admin,
                "origen": origen, "ip": cliente.get("ip"), "navegador": cliente.get("navegador"),
                "sistema": cliente.get("sistema")}
        if bloqueado:  # la columna llega con la migración 006: solo se envía cuando hace falta
            fila["bloqueado"] = True
        try:
            self.supabase.table("intentos_login").insert(fila).execute()
        except Exception as e:
            log.warning("No se pudo registrar el intento de acceso: %s", type(e).__name__)

    def intentos_recientes(self, usuario: str, minutos: int, es_admin: bool = False) -> List[Dict]:
        """Intentos de la cuenta (sin distinguir mayúsculas) en los últimos ``minutos``.

        Si no se pueden leer, devuelve ``[]``: una caída de la tabla no debe impedir el acceso.
        """
        usuario = (usuario or "").strip()
        # Solo nombres válidos: "*" y "%" son comodines en ilike y abarcarían otras cuentas
        if not self.supabase or not _NOMBRE_SEGURO.fullmatch(usuario):
            return []
        desde = (datetime.now(timezone.utc) - timedelta(minutes=minutos)).isoformat()
        try:
            consulta = (self.supabase.table("intentos_login").select("*")
                        .ilike("usuario", usuario.replace("_", r"\_"))
                        .eq("es_admin", es_admin).gte("creado_en", desde))
            return consulta.order("creado_en").execute().data or []
        except Exception as e:
            log.warning("No se pudieron leer los intentos de acceso: %s", type(e).__name__)
            return []
