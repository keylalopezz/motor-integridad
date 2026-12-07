"""Estadísticas agregadas y anónimas de la comunidad (página Comunidad, visible para todos).

Solo se leen las columnas necesarias para contar (nunca el usuario, credenciales ni los datos
afectados) y el resultado son totales por motor, tipo de regla, tipo de anomalía y día.
"""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .gestor_conexiones import MOTORES_NOSQL
from .panel_admin import ZONA_LOCAL, PanelAdmin, a_fecha

TIPOS_REGLA = {"esquema": "Esquema", "unicidad": "Unicidad", "referencial": "Referencial", "consistencia": "Consistencia"}
MOTORES = {"mongodb": "MongoDB", "redis": "Redis", "cassandra": "Cassandra"}


def leer_datos(dias: int = 30) -> Dict[str, Any]:
    """Lee de Supabase solo las columnas que se agregan (sin usuarios ni contenido)."""
    lector = PanelAdmin()
    desde = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
    return {
        "dias": dias,
        "generado_en": datetime.now(timezone.utc).isoformat(),
        "conexiones": lector._leer("conexiones_motores", "motor"),
        "reglas": lector._leer("reglas", "id, tipo, motor_origen"),
        "violaciones": lector._leer("auditoria_violaciones", "regla_id, tipo, motores_involucrados"),
        "escaneos": [e for e in lector._leer("eventos_uso", "accion, detalle, creado_en", desde=desde)
                     if e.get("accion") == "escaneo"],
    }


def _nombre_motor(motor: str) -> str:
    return MOTORES.get(motor, motor)


def _nombre_tipo(tipo: str) -> str:
    return TIPOS_REGLA.get(tipo, tipo)


def estadisticas(datos: Dict[str, Any], ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """Totales de la comunidad: motores, reglas, anomalías, actividad diaria y reglas más efectivas."""
    ahora = ahora or a_fecha(datos.get("generado_en")) or datetime.now(timezone.utc)
    dias = int(datos.get("dias") or 30)

    motores = Counter(_nombre_motor(c["motor"]) for c in datos.get("conexiones", []) if c.get("motor") in MOTORES_NOSQL)
    reglas = datos.get("reglas", [])
    tipos_regla = Counter(_nombre_tipo(r.get("tipo")) for r in reglas if r.get("tipo"))
    violaciones = datos.get("violaciones", [])
    tipos_anomalia = Counter(_nombre_tipo(v.get("tipo")) for v in violaciones if v.get("tipo"))

    por_motor: Dict[str, Counter] = defaultdict(Counter)
    for v in violaciones:
        for motor in filter(None, (v.get("motores_involucrados") or "").split(",")):
            por_motor[_nombre_motor(motor.strip())][_nombre_tipo(v.get("tipo"))] += 1
    anomalias_por_motor = [{"Motor": m, **{t: c.get(t, 0) for t in TIPOS_REGLA.values()}, "Total": sum(c.values())}
                           for m, c in sorted(por_motor.items(), key=lambda kv: -sum(kv[1].values()))]

    # Escaneos y anomalías por día (hora de Perú): dos medidas, dos gráficos
    final = ahora.astimezone(ZONA_LOCAL).date()
    escaneos_dia, anomalias_dia = Counter(), Counter()
    for e in datos.get("escaneos", []):
        fecha = a_fecha(e.get("creado_en"))
        if fecha:
            dia = fecha.astimezone(ZONA_LOCAL).date().isoformat()
            escaneos_dia[dia] += 1
            anomalias_dia[dia] += int((e.get("detalle") or {}).get("anomalias") or 0)
    serie = [(final - timedelta(days=n)).isoformat() for n in range(dias - 1, -1, -1)]

    # Efectividad: anomalías actuales por regla, agrupadas por tipo de regla y motor de origen
    regla_de = {str(r.get("id")): r for r in reglas}
    grupos: Dict[tuple, Dict[str, int]] = defaultdict(lambda: {"reglas": 0, "anomalias": 0})
    for r in reglas:
        grupos[(r.get("tipo"), r.get("motor_origen"))]["reglas"] += 1
    for v in violaciones:
        r = regla_de.get(str(v.get("regla_id")))
        if r:
            grupos[(r.get("tipo"), r.get("motor_origen"))]["anomalias"] += 1
    efectividad = sorted(({
        "Regla": f"{_nombre_tipo(t)} en {_nombre_motor(m)}", "Reglas": g["reglas"], "Anomalías detectadas": g["anomalias"],
        "Anomalías por regla": round(g["anomalias"] / g["reglas"], 1) if g["reglas"] else 0.0,
    } for (t, m), g in grupos.items() if t and m), key=lambda f: (-f["Anomalías por regla"], -f["Reglas"]))

    def mas_frecuente(conteo: Counter) -> str:
        return conteo.most_common(1)[0][0] if conteo else "—"

    return {
        "kpis": {
            "Motor más conectado": mas_frecuente(motores),
            "Regla más usada": mas_frecuente(tipos_regla),
            "Anomalía más frecuente": mas_frecuente(tipos_anomalia),
            "Escaneos en el periodo": sum(escaneos_dia.values()),
            "Anomalías encontradas": sum(anomalias_dia.values()),
        },
        "motores": [{"Motor": k, "Conexiones": v} for k, v in motores.most_common()],
        "tipos_regla": [{"Tipo de regla": k, "Reglas": v} for k, v in tipos_regla.most_common()],
        "tipos_anomalia": [{"Tipo de anomalía": k, "Anomalías": v} for k, v in tipos_anomalia.most_common()],
        "anomalias_por_motor": anomalias_por_motor,
        "escaneos_por_dia": [{"Fecha": d, "Escaneos": escaneos_dia.get(d, 0)} for d in serie],
        "anomalias_por_dia": [{"Fecha": d, "Anomalías": anomalias_dia.get(d, 0)} for d in serie],
        "efectividad": efectividad,
    }
