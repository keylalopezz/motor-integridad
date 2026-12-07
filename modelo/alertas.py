"""Alertas de seguridad del panel de administrador (solo las ve el administrador).

Se calculan sobre los intentos de acceso y las sesiones ya cargados por ``PanelAdmin``:

- Crítica: cuentas que llegaron al bloqueo temporal; ataques al acceso de administrador.
- Alta: muchos fallos desde una misma IP (posible fuerza bruta); acceso correcto justo después
  de varios fallos (posible contraseña adivinada).
- Media: intentos con nombres que no existen (posible enumeración de cuentas); una cuenta usada
  desde dos IP distintas en menos de una hora.
"""

from collections import defaultdict
from datetime import timedelta
from typing import Any, Dict, List, Optional

from .bloqueo import politica
from .panel_admin import a_fecha, fecha_local

NIVELES = {"critica": "🔴 Crítica", "alta": "🟠 Alta", "media": "🟡 Media"}
_ORDEN = {"critica": 0, "alta": 1, "media": 2}

IP_FALLOS = 5            # fallos desde una IP para sospechar fuerza bruta
INEXISTENTES = 3         # intentos con nombres que no existen
FALLOS_PREVIOS = 3       # fallos antes de un acceso correcto
VENTANA_PREVIA = timedelta(minutes=30)
CAMBIO_IP = timedelta(hours=1)


def _alerta(nivel: str, fecha: Any, titulo: str, detalle: str) -> Dict[str, Any]:
    return {"Nivel": NIVELES[nivel], "Fecha": fecha_local(fecha), "Alerta": titulo, "Detalle": detalle,
            "_nivel": nivel, "_fecha": str(fecha or "")}


def _bloqueos(intentos: List[Dict], es_admin: bool) -> List[Dict]:
    """Momentos en que una cuenta alcanzó el máximo de fallos dentro de la ventana del bloqueo."""
    maximo, minutos = politica(es_admin)
    por_cuenta: Dict[str, List[Dict]] = defaultdict(list)
    for i in intentos:
        if bool(i.get("es_admin")) == es_admin and not i.get("bloqueado"):
            por_cuenta[(i.get("usuario") or "").lower()].append(i)
    alertas = []
    for cuenta, lista in por_cuenta.items():
        fallos: List[Dict] = []
        for intento in sorted(lista, key=lambda i: i.get("creado_en") or ""):
            fecha = a_fecha(intento.get("creado_en"))
            if intento.get("exito") or not fecha:
                fallos = []
                continue
            fallos = [f for f in fallos if fecha - a_fecha(f["creado_en"]) <= timedelta(minutes=minutos)] + [intento]
            if len(fallos) == maximo:
                ips = sorted({f.get("ip") or "?" for f in fallos})
                quien = "del administrador" if es_admin else f"«{cuenta}»"
                alertas.append(_alerta("critica", intento.get("creado_en"), f"Cuenta {quien} bloqueada",
                                       f"{maximo} intentos fallidos en {minutos} min desde {', '.join(ips)}; "
                                       f"bloqueo de {minutos} min."))
                fallos = []
    return alertas


def generar_alertas(datos: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Alertas del periodo, de la más grave y reciente a la menos grave."""
    intentos = datos.get("intentos", [])
    existentes = {(u.get("usuario") or "").lower() for u in datos.get("usuarios", [])}
    alertas = _bloqueos(intentos, es_admin=False) + _bloqueos(intentos, es_admin=True)

    bloqueados = [i for i in intentos if i.get("bloqueado")]
    if bloqueados:
        cuentas = sorted({i.get("usuario") for i in bloqueados})
        alertas.append(_alerta("alta", max(i.get("creado_en") or "" for i in bloqueados),
                               "Intentos durante un bloqueo",
                               f"{len(bloqueados)} intento(s) rechazados por bloqueo en: {', '.join(cuentas)}."))

    fallos_admin = [i for i in intentos if i.get("es_admin") and not i.get("exito")]
    if fallos_admin:
        alertas.append(_alerta("critica", max(i.get("creado_en") or "" for i in fallos_admin),
                               "Intentos fallidos en el acceso de administrador",
                               f"{len(fallos_admin)} intento(s) desde {', '.join(sorted({i.get('ip') or '?' for i in fallos_admin}))}."))

    por_ip: Dict[str, List[Dict]] = defaultdict(list)
    for i in intentos:
        if not i.get("exito") and i.get("ip"):
            por_ip[i["ip"]].append(i)
    for ip, lista in por_ip.items():
        if len(lista) >= IP_FALLOS:
            cuentas = sorted({(i.get("usuario") or "").lower() for i in lista})
            alertas.append(_alerta("alta", max(i.get("creado_en") or "" for i in lista),
                                   f"Posible fuerza bruta desde {ip}",
                                   f"{len(lista)} intentos fallidos contra {len(cuentas)} cuenta(s): {', '.join(cuentas[:8])}."))

    inexistentes = [i for i in intentos if not i.get("es_admin") and not i.get("exito")
                    and (i.get("usuario") or "").lower() not in existentes]
    if len(inexistentes) >= INEXISTENTES:
        nombres = sorted({i.get("usuario") for i in inexistentes})
        alertas.append(_alerta("media", max(i.get("creado_en") or "" for i in inexistentes),
                               "Intentos con usuarios que no existen",
                               f"{len(inexistentes)} intentos con {len(nombres)} nombre(s): {', '.join(nombres[:8])}."))

    # Acceso correcto tras varios fallos seguidos de la misma cuenta
    por_cuenta: Dict[str, List[Dict]] = defaultdict(list)
    for i in intentos:
        if not i.get("es_admin") and not i.get("bloqueado"):
            por_cuenta[(i.get("usuario") or "").lower()].append(i)
    for cuenta, lista in por_cuenta.items():
        fallos: List[Dict] = []
        for intento in sorted(lista, key=lambda i: i.get("creado_en") or ""):
            if not intento.get("exito"):
                fallos.append(intento)
                continue
            fecha = a_fecha(intento.get("creado_en"))
            recientes = [f for f in fallos if fecha and fecha - a_fecha(f["creado_en"]) <= VENTANA_PREVIA]
            if len(recientes) >= FALLOS_PREVIOS:
                ips = sorted({f.get("ip") or "?" for f in recientes} | {intento.get("ip") or "?"})
                alertas.append(_alerta("alta", intento.get("creado_en"), f"Acceso de «{cuenta}» tras {len(recientes)} fallos",
                                       f"Entró tras varios intentos fallidos (IP: {', '.join(ips)}). "
                                       "Si no fue la persona, su contraseña podría estar comprometida."))
            fallos = []

    # Una misma cuenta desde dos IP distintas en menos de una hora
    sesiones = defaultdict(list)
    for s in datos.get("sesiones", []):
        if s.get("ip"):
            sesiones[s.get("usuario")].append(s)
    for usuario, lista in sesiones.items():
        lista.sort(key=lambda s: s.get("inicio") or "")
        for anterior, actual in zip(lista, lista[1:]):
            inicio, previo = a_fecha(actual.get("inicio")), a_fecha(anterior.get("inicio"))
            if inicio and previo and actual["ip"] != anterior["ip"] and inicio - previo <= CAMBIO_IP:
                alertas.append(_alerta("media", actual.get("inicio"), f"«{usuario}» desde dos IP en menos de 1 hora",
                                       f"{anterior['ip']} ({anterior.get('navegador') or '—'}) → "
                                       f"{actual['ip']} ({actual.get('navegador') or '—'})."))

    alertas.sort(key=lambda a: a["_fecha"], reverse=True)
    alertas.sort(key=lambda a: _ORDEN[a["_nivel"]])
    return alertas


def para_mostrar(alertas: List[Dict[str, Any]], nivel: Optional[str] = None) -> List[Dict[str, Any]]:
    """Filas sin los campos internos de orden (opcionalmente de un solo nivel)."""
    return [{k: v for k, v in a.items() if not k.startswith("_")} for a in alertas
            if nivel is None or a["_nivel"] == nivel]
