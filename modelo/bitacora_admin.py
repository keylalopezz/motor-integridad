"""Bitácora del administrador (tabla ``bitacora_admin``): qué consultó, exportó y cambió.

Da trazabilidad al acceso a datos personales (Ley 29733): cada ingreso al panel, cada ficha de
usuario consultada, cada exportación, cada cuenta eliminada y cada contraseña restablecida quedan registrados con fecha e IP. La aplicación solo
inserta y lee; no ofrece forma de editar ni borrar estos registros.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from .registro_logs import obtener_logger
from .supabase_client import SupabaseClient, obtener_config

log = obtener_logger("administrador")

ACCIONES_ADMIN = {
    "inicio_sesion": "Inicio de sesión",
    "cierre_sesion": "Cierre de sesión",
    "sesion_expirada": "Sesión expirada",
    "ver_ficha": "Consultó la ficha de un usuario",
    "preparar_exportacion": "Generó una exportación",
    "descargar": "Descargó un archivo",
    "eliminar_usuario": "Eliminó una cuenta",
    "restablecer_password": "Restableció una contraseña",
}


class BitacoraAdmin:
    """Registra y consulta las acciones del administrador."""

    def __init__(self, administrador: Optional[str] = None):
        self.administrador = administrador or obtener_config("ADMIN_USUARIO") or "administrador"
        self.supabase = SupabaseClient().get_client()

    def registrar(self, accion: str, detalle: Optional[Dict] = None, ip: Optional[str] = None) -> None:
        """Guarda una acción; si la tabla no existe la aplicación sigue funcionando."""
        if not self.supabase:
            return
        try:
            self.supabase.table("bitacora_admin").insert({
                "administrador": self.administrador, "accion": accion, "detalle": detalle or {}, "ip": ip}).execute()
        except Exception as e:
            log.warning("No se pudo registrar en la bitácora del administrador: %s", type(e).__name__)

    def obtener(self, dias: int = 30, limite: int = 2000) -> Optional[List[Dict]]:
        """Acciones de los últimos ``dias``, más recientes primero (``None`` si la tabla no existe)."""
        if not self.supabase:
            return None
        desde = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
        try:
            return (self.supabase.table("bitacora_admin").select("administrador, accion, detalle, ip, creado_en")
                    .gte("creado_en", desde).order("creado_en", desc=True).limit(limite).execute().data or [])
        except Exception:
            return None


def describir(fila: Dict) -> str:
    """Frase legible de una acción de la bitácora."""
    d = fila.get("detalle") or {}
    accion = fila.get("accion")
    if accion == "ver_ficha":
        return f"Consultó la ficha de «{d.get('usuario', '—')}» ({d.get('dias', '—')} días)"
    if accion in ("preparar_exportacion", "descargar"):
        verbo = "Generó" if accion == "preparar_exportacion" else "Descargó"
        objeto = f"la ficha de «{d['usuario']}»" if d.get("usuario") else "el resumen general"
        formato = f" en {d['formato']}" if d.get("formato") else " (Excel y PDF)"
        return f"{verbo} {objeto}{formato} ({d.get('dias', '—')} días)"
    if accion == "eliminar_usuario":
        datos = ", ".join(f"{v} {k}" for k, v in (d.get("datos") or {}).items() if v)
        return f"Eliminó la cuenta «{d.get('usuario', '—')}»" + (f" ({datos})" if datos else "")
    if accion == "restablecer_password":
        return f"Restableció la contraseña de «{d.get('usuario', '—')}»"
    if accion in ("cierre_sesion", "sesion_expirada"):
        return f"{ACCIONES_ADMIN[accion]} tras {d.get('duracion_min', 0)} min"
    return ACCIONES_ADMIN.get(accion, accion or "—")
