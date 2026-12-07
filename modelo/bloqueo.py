"""Bloqueo temporal de cuentas por intentos fallidos de inicio de sesión.

Regla: si una cuenta acumula ``max_intentos`` fallos dentro de la ventana de ``minutos`` (contando
solo desde su último acceso correcto), queda bloqueada hasta ``minutos`` después del último fallo.
Los intentos hechos durante el bloqueo se guardan con ``bloqueado = true`` y no cuentan: así nadie
puede mantener bloqueada indefinidamente la cuenta de otra persona.

Valores por defecto (configurables en los secretos):

- usuarios: 5 fallos -> 15 minutos (``BLOQUEO_INTENTOS``, ``BLOQUEO_MINUTOS``);
- administrador: 3 fallos -> 30 minutos (``ADMIN_BLOQUEO_INTENTOS``, ``ADMIN_BLOQUEO_MINUTOS``).
"""

import math
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Optional, Tuple

from .supabase_client import obtener_config


def politica(es_admin: bool = False) -> Tuple[int, int]:
    """``(max_intentos, minutos)`` de la cuenta normal o del administrador."""
    if es_admin:
        return (int(obtener_config("ADMIN_BLOQUEO_INTENTOS", "3") or 3),
                int(obtener_config("ADMIN_BLOQUEO_MINUTOS", "30") or 30))
    return int(obtener_config("BLOQUEO_INTENTOS", "5") or 5), int(obtener_config("BLOQUEO_MINUTOS", "15") or 15)


def _fecha(valor) -> Optional[datetime]:
    if not valor:
        return None
    if isinstance(valor, datetime):
        return valor
    fecha = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)


def bloqueado_hasta(intentos: Iterable[Dict], max_intentos: int, minutos: int,
                    ahora: Optional[datetime] = None) -> Optional[datetime]:
    """Fecha en que termina el bloqueo de la cuenta, o ``None`` si puede intentar entrar."""
    ahora = ahora or datetime.now(timezone.utc)
    ventana = ahora - timedelta(minutes=minutos)
    fallos = []
    for intento in sorted(intentos, key=lambda i: str(i.get("creado_en") or "")):
        fecha = _fecha(intento.get("creado_en"))
        if not fecha or fecha < ventana or intento.get("bloqueado"):
            continue
        if intento.get("exito"):
            fallos = []  # un acceso correcto reinicia la cuenta
        else:
            fallos.append(fecha)
    if len(fallos) < max_intentos:
        return None
    hasta = fallos[-1] + timedelta(minutes=minutos)
    return hasta if hasta > ahora else None


def mensaje_bloqueo(hasta: datetime, ahora: Optional[datetime] = None, es_admin: bool = False) -> str:
    """Texto para la persona bloqueada, con los minutos que faltan (redondeados hacia arriba)."""
    ahora = ahora or datetime.now(timezone.utc)
    restantes = max(1, math.ceil((hasta - ahora).total_seconds() / 60))
    sujeto = "Acceso de administrador bloqueado" if es_admin else "Cuenta bloqueada"
    return (f"{sujeto} temporalmente por demasiados intentos fallidos. "
            f"Intenta de nuevo en {restantes} minuto{'s' if restantes != 1 else ''}.")
