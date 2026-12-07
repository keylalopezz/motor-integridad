"""Salud de la plataforma para el administrador, sin conectarse a las bases de datos de los usuarios.

Todo sale de lo que ya está registrado:

- por motor: lecturas, registros y tiempos de los escaneos (``por_motor`` del evento ``escaneo``),
  reglas que fallaron y resultado y latencia de las pruebas de conexión y diagnósticos;
- rendimiento frente a los requisitos: validación pre-escritura en menos de 3 s (RNF) y duración
  de los escaneos;
- errores recientes del log de la aplicación (búfer en memoria de ``registro_logs``), con
  cualquier URI con credenciales enmascarada.
"""

import re
from collections import defaultdict
from statistics import mean
from typing import Any, Dict, List, Optional

from .enmascarar import limpiar_uri
from .gestor_conexiones import MOTORES_NOSQL
from .panel_admin import fecha_local

LIMITE_VALIDACION_MS = 3000   # RNF: la validación pre-escritura responde en menos de 3 s
_URI = re.compile(r"\b[a-zA-Z][\w+.-]*://[^\s'\"<>]+")


def percentil(valores: List[float], p: float) -> Optional[float]:
    """Percentil ``p`` (0-100) por interpolación lineal; ``None`` sin valores."""
    if not valores:
        return None
    ordenados = sorted(valores)
    posicion = (len(ordenados) - 1) * p / 100
    bajo = int(posicion)
    alto = min(bajo + 1, len(ordenados) - 1)
    return round(ordenados[bajo] + (ordenados[alto] - ordenados[bajo]) * (posicion - bajo), 1)


def _porcentaje(parte: int, total: int) -> str:
    return f"{round(100 * parte / total)} %" if total else "—"


def _ms(valor: Optional[float]) -> str:
    return "—" if valor is None else f"{valor:,.0f} ms".replace(",", " ")


def por_motor(eventos: List[Dict]) -> List[Dict]:
    """Éxito, errores y tiempos de cada motor a partir de escaneos, pruebas de conexión y diagnósticos."""
    datos: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
        "escaneos": 0, "lecturas": 0, "registros": 0, "ms": 0.0, "errores": 0,
        "pruebas_ok": 0, "pruebas_error": 0, "latencias": [], "diag_ok": 0, "diag_error": 0})
    for e in eventos:
        d = e.get("detalle") if isinstance(e.get("detalle"), dict) else {}
        accion = e.get("accion")
        if accion == "escaneo":
            for motor, est in (d.get("por_motor") or {}).items():
                m = datos[motor]
                m["escaneos"] += 1
                m["lecturas"] += int(est.get("lecturas") or 0)
                m["registros"] += int(est.get("registros") or 0)
                m["ms"] += float(est.get("ms") or 0)
                m["errores"] += int(est.get("errores") or 0)
        elif accion in ("prueba_conexion", "diagnostico") and d.get("motor"):
            m = datos[d["motor"]]
            prefijo = "pruebas" if accion == "prueba_conexion" else "diag"
            m[f"{prefijo}_ok" if d.get("ok") else f"{prefijo}_error"] += 1
            if accion == "prueba_conexion" and d.get("ok") and d.get("latencia_ms") is not None:
                m["latencias"].append(float(d["latencia_ms"]))
    filas = []
    for motor in sorted(datos, key=lambda m: (m not in MOTORES_NOSQL, m)):
        m = datos[motor]
        intentos = m["lecturas"] + m["errores"]
        conexiones = m["pruebas_ok"] + m["pruebas_error"] + m["diag_ok"] + m["diag_error"]
        filas.append({
            "Motor": motor,
            "Escaneos": m["escaneos"],
            "Lecturas": m["lecturas"],
            "Registros leídos": m["registros"],
            "Tiempo medio por lectura": _ms(m["ms"] / m["lecturas"] if m["lecturas"] else None),
            "Reglas con error": m["errores"],
            "Éxito en escaneos": _porcentaje(m["lecturas"], intentos),
            "Pruebas y diagnósticos": f"{m['pruebas_ok'] + m['diag_ok']} ✅ / {m['pruebas_error'] + m['diag_error']} ❌",
            "Éxito de conexión": _porcentaje(m["pruebas_ok"] + m["diag_ok"], conexiones),
            "Latencia media de conexión": _ms(mean(m["latencias"]) if m["latencias"] else None),
        })
    return filas


def rendimiento(eventos: List[Dict]) -> Dict[str, Dict[str, str]]:
    """Tiempos de validación (frente al RNF de 3 s) y de escaneo."""
    def duraciones(accion: str) -> List[float]:
        return [float(e["detalle"]["duracion_ms"]) for e in eventos if e.get("accion") == accion
                and isinstance(e.get("detalle"), dict) and e["detalle"].get("duracion_ms") is not None]

    validaciones = duraciones("validacion")
    dentro = sum(1 for v in validaciones if v < LIMITE_VALIDACION_MS)
    p95 = percentil(validaciones, 95)
    escaneos = duraciones("escaneo")
    todos = [e for e in eventos if e.get("accion") == "escaneo"]
    con_error = sum(1 for e in todos if (e.get("detalle") or {}).get("errores"))
    return {
        "validacion": {
            "Validaciones": str(len(validaciones)),
            "Dentro de 3 s": _porcentaje(dentro, len(validaciones)),
            "Tiempo medio": _ms(mean(validaciones) if validaciones else None),
            "Percentil 95": _ms(p95),
            "Máximo": _ms(max(validaciones) if validaciones else None),
            "Cumple el RNF (< 3 s)": "—" if p95 is None else ("✅ Sí" if dentro == len(validaciones) else
                                                              "⚠️ Casi siempre" if p95 < LIMITE_VALIDACION_MS else "❌ No"),
        },
        "escaneo": {
            "Escaneos": str(len(todos)),
            "Tiempo medio": _ms(mean(escaneos) if escaneos else None),
            "Percentil 95": _ms(percentil(escaneos, 95)),
            "Máximo": _ms(max(escaneos) if escaneos else None),
            "Con reglas en error": _porcentaje(con_error, len(todos)),
        },
    }


def sanear(texto: str) -> str:
    """Enmascara las URIs (con credenciales o no) que aparezcan en un mensaje de log."""
    return _URI.sub(lambda m: limpiar_uri(m.group(0)), texto or "")


def errores_recientes(registros: List[Dict], limite: int = 100) -> List[Dict]:
    """Advertencias y errores del log en memoria, más recientes primero, ya saneados."""
    filas = [r for r in registros if r.get("nivel") in ("WARNING", "ERROR", "CRITICAL")]
    return [{"Fecha (servidor)": r.get("fecha") or "—", "Nivel": r.get("nivel"), "Módulo": r.get("modulo"),
             "Usuario": r.get("usuario") or "—", "Mensaje": sanear(r.get("mensaje", ""))[:500]}
            for r in filas[:limite]]


def resumen_salud(datos: Dict[str, Any], registros_log: List[Dict]) -> Dict[str, Any]:
    """Todo lo que muestra la pestaña de salud de la plataforma."""
    eventos = datos.get("eventos", [])
    errores = errores_recientes(registros_log)
    return {
        "motores": por_motor(eventos),
        "rendimiento": rendimiento(eventos),
        "errores_log": errores,
        "kpis": {
            "Errores en el log": sum(1 for e in errores if e["Nivel"] in ("ERROR", "CRITICAL")),
            "Advertencias en el log": sum(1 for e in errores if e["Nivel"] == "WARNING"),
        },
        "generado_en": fecha_local(datos.get("generado_en")),
    }
