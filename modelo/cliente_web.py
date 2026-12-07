"""Datos del cliente de una sesión web: IP, navegador, sistema operativo y tipo de dispositivo.

Streamlit Community Cloud está detrás de un proxy, por eso la IP real del visitante llega en la
cabecera ``X-Forwarded-For`` u otras similares; se toma la primera dirección pública. El navegador y el sistema se
deducen del ``User-Agent`` con reglas simples, sin dependencias externas.
"""

import ipaddress
import re
from typing import Dict, List, Mapping, Optional

# El orden importa: Edge y Opera también se anuncian como Chrome, y Chrome como Safari.
_NAVEGADORES = (
    ("Edge", r"Edg(?:e|A|iOS)?/([\d.]+)"),
    ("Opera", r"(?:OPR|Opera)/([\d.]+)"),
    ("Samsung Internet", r"SamsungBrowser/([\d.]+)"),
    ("Firefox", r"(?:Firefox|FxiOS)/([\d.]+)"),
    ("Chrome", r"(?:Chrome|CriOS)/([\d.]+)"),
    ("Safari", r"Version/([\d.]+).*Safari/"),
)

_SISTEMAS = (
    ("Android", r"Android ([\d.]+)"),
    ("iOS", r"(?:iPhone|iPad|iPod).*? OS ([\d_]+)"),
    ("Windows", r"Windows NT ([\d.]+)"),
    ("macOS", r"Mac OS X ([\d_.]+)"),
    ("ChromeOS", r"CrOS \S+ ([\d.]+)"),
    ("Linux", r"Linux()"),
)

_WINDOWS = {"10.0": "10/11", "6.3": "8.1", "6.2": "8", "6.1": "7"}


def _mayor(version: str) -> str:
    """Versión principal: ``120.0.6099`` -> ``120``; ``17_1`` -> ``17``."""
    return re.split(r"[._]", version)[0] if version else ""


def analizar_user_agent(user_agent: Optional[str]) -> Dict[str, str]:
    """Devuelve ``navegador``, ``sistema`` y ``dispositivo`` (Computadora, Celular o Tablet)."""
    ua = user_agent or ""
    navegador = "Desconocido"
    for nombre, patron in _NAVEGADORES:
        m = re.search(patron, ua)
        if m:
            navegador = f"{nombre} {_mayor(m.group(1))}".strip()
            break

    sistema = "Desconocido"
    for nombre, patron in _SISTEMAS:
        m = re.search(patron, ua)
        if m:
            version = m.group(1)
            if nombre == "Windows":
                version = _WINDOWS.get(version, version)
            elif nombre in ("iOS", "macOS", "Android"):
                version = _mayor(version)
            sistema = f"{nombre} {version}".strip()
            break

    if re.search(r"iPad|Tablet", ua) or ("Android" in ua and "Mobile" not in ua):
        dispositivo = "Tablet"
    elif re.search(r"Mobi|iPhone|iPod", ua):
        dispositivo = "Celular"
    elif ua:
        dispositivo = "Computadora"
    else:
        dispositivo = "Desconocido"
    return {"navegador": navegador, "sistema": sistema, "dispositivo": dispositivo}


# Cabeceras donde los proxys suelen dejar la IP del visitante, de más a menos fiable
CABECERAS_IP = ("x-forwarded-for", "x-real-ip", "cf-connecting-ip", "true-client-ip", "x-client-ip", "forwarded")


def _direcciones(valor: str) -> List[str]:
    """Direcciones de una cabecera: listas separadas por comas y ``Forwarded: for=...``."""
    salida = []
    for parte in (valor or "").split(","):
        parte = parte.strip()
        m = re.search(r'for="?\[?([^\]";]+)', parte, re.IGNORECASE)
        if m:
            parte = m.group(1)
        if parte.count(":") == 1:  # IPv4 con puerto
            parte = parte.split(":")[0]
        if parte:
            salida.append(parte)
    return salida


def candidatas_ip(cabeceras: Mapping[str, str], ip_directa: Optional[str] = None) -> List[str]:
    """Todas las IP válidas que aparecen en las cabeceras del proxy y en la conexión directa, en orden."""
    encontradas = {k.lower(): v for k, v in (cabeceras or {}).items()}
    valores = [d for nombre in CABECERAS_IP for d in _direcciones(encontradas.get(nombre, ""))] + [ip_directa or ""]
    validas = []
    for valor in valores:
        try:
            ip = str(ipaddress.ip_address(valor.strip()))
        except ValueError:
            continue
        if ip not in validas:
            validas.append(ip)
    return validas


def ip_desde_cabeceras(cabeceras: Mapping[str, str], ip_directa: Optional[str] = None) -> Optional[str]:
    """IP del visitante: la primera dirección pública que llega del proxy.

    Streamlit Community Cloud pasa por varios proxys internos (10.x, 172.16.x...): esas direcciones
    son del servidor, no del visitante, así que solo se usan si no aparece ninguna pública.
    """
    candidatas = candidatas_ip(cabeceras, ip_directa)
    publicas = [ip for ip in candidatas if ipaddress.ip_address(ip).is_global]
    return (publicas or candidatas or [None])[0]


def datos_cliente(cabeceras: Mapping[str, str], ip_directa: Optional[str] = None,
                  idioma: Optional[str] = None, zona_horaria: Optional[str] = None) -> Dict[str, Optional[str]]:
    """Reúne todos los datos del cliente de una sesión web en un diccionario listo para guardar."""
    encontradas = {k.lower(): v for k, v in (cabeceras or {}).items()}
    user_agent = encontradas.get("user-agent", "")
    return {
        "ip": ip_desde_cabeceras(cabeceras, ip_directa),
        **analizar_user_agent(user_agent),
        "idioma": idioma or (encontradas.get("accept-language", "").split(",")[0] or None),
        "zona_horaria": zona_horaria,
        "user_agent": user_agent[:400] or None,
    }
