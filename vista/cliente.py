"""Datos del navegador del visitante (``st.context``) para registrar la sesión."""

import os
import sys
from typing import Dict, Optional

import streamlit as st

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo.cliente_web import datos_cliente


def _contexto(atributo: str) -> Optional[str]:
    try:
        return getattr(st.context, atributo, None)
    except Exception:
        return None


def cliente_actual() -> Dict[str, Optional[str]]:
    """IP, navegador, sistema, dispositivo, idioma y zona horaria de quien usa la página."""
    try:
        cabeceras = dict(st.context.headers or {})
    except Exception:
        cabeceras = {}
    return datos_cliente(cabeceras, ip_directa=_contexto("ip_address"),
                         idioma=_contexto("locale"), zona_horaria=_contexto("timezone"))
