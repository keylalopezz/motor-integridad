"""Datos del cliente de una sesión web: IP, navegador, sistema operativo y tipo de dispositivo.

Streamlit Community Cloud está detrás de un proxy, por eso la IP real del visitante llega en la
cabecera ``X-Forwarded-For`` (la primera dirección de la lista). El navegador y el sistema se
deducen del ``User-Agent`` con reglas simples, sin dependencias externas.
"""

import re
from typing import Dict, Mapping, Optional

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


def ip_desde_cabeceras(cabeceras: Mapping[str, str], ip_directa: Optional[str] = None) -> Optional[str]:
    """IP del visitante: primera dirección de ``X-Forwarded-For``, luego ``X-Real-Ip`` o la conexión directa."""
    encontradas = {k.lower(): v for k, v in (cabeceras or {}).items()}
    reenviada = encontradas.get("x-forwarded-for", "")
    if reenviada.strip():
        return reenviada.split(",")[0].strip()
    return (encontradas.get("x-real-ip") or "").strip() or ip_directa or None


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
