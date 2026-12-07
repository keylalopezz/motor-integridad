"""Estadísticas anónimas de la comunidad (página Comunidad)."""

import json
import os
import sys
from datetime import datetime, timezone
from unittest.mock import patch

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo import estadisticas_comunidad as mod

AHORA = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
DATOS = {
    "dias": 7,
    "generado_en": AHORA.isoformat(),
    "conexiones": [{"motor": "mongodb"}, {"motor": "mongodb"}, {"motor": "redis"}, {"motor": "github"}],
    "reglas": [{"id": "r1", "tipo": "unicidad", "motor_origen": "mongodb"},
               {"id": "r2", "tipo": "unicidad", "motor_origen": "mongodb"},
               {"id": "r3", "tipo": "referencial", "motor_origen": "cassandra"}],
    "violaciones": [{"regla_id": "r1", "tipo": "unicidad", "motores_involucrados": "mongodb"},
                    {"regla_id": "r3", "tipo": "referencial", "motores_involucrados": "cassandra,mongodb"},
                    {"regla_id": "r3", "tipo": "referencial", "motores_involucrados": "cassandra,mongodb"},
                    {"regla_id": "r3", "tipo": "referencial", "motores_involucrados": "cassandra,mongodb"}],
    "escaneos": [{"accion": "escaneo", "detalle": {"anomalias": 4}, "creado_en": "2026-12-07T14:00:00+00:00"},
                 {"accion": "escaneo", "detalle": {"anomalias": 1}, "creado_en": "2026-12-06T14:00:00+00:00"},
                 {"accion": "escaneo", "detalle": {}, "creado_en": "2026-12-07T03:00:00+00:00"}],  # 22:00 del 6 en Perú
}


def test_indicadores_de_la_comunidad():
    r = mod.estadisticas(DATOS, AHORA)
    assert r["kpis"] == {"Motor más conectado": "MongoDB", "Regla más usada": "Unicidad",
                         "Anomalía más frecuente": "Referencial", "Escaneos en el periodo": 3,
                         "Anomalías encontradas": 5}
    assert r["motores"] == [{"Motor": "MongoDB", "Conexiones": 2}, {"Motor": "Redis", "Conexiones": 1}]


def test_anomalias_por_motor_y_por_dia():
    r = mod.estadisticas(DATOS, AHORA)
    por_motor = {f["Motor"]: f for f in r["anomalias_por_motor"]}
    assert por_motor["MongoDB"]["Total"] == 4 and por_motor["MongoDB"]["Referencial"] == 3
    assert por_motor["Cassandra"]["Total"] == 3
    assert r["escaneos_por_dia"][-2:] == [{"Fecha": "2026-12-06", "Escaneos": 2}, {"Fecha": "2026-12-07", "Escaneos": 1}]
    assert r["anomalias_por_dia"][-1] == {"Fecha": "2026-12-07", "Anomalías": 4}
    assert len(r["escaneos_por_dia"]) == 7


def test_reglas_mas_efectivas():
    efectividad = mod.estadisticas(DATOS, AHORA)["efectividad"]
    assert efectividad[0] == {"Regla": "Referencial en Cassandra", "Reglas": 1, "Anomalías detectadas": 3,
                              "Anomalías por regla": 3.0}
    assert efectividad[1]["Anomalías por regla"] == 0.5


def test_sin_datos_no_falla():
    r = mod.estadisticas({"dias": 7, "generado_en": AHORA.isoformat()}, AHORA)
    assert r["kpis"]["Motor más conectado"] == "—" and r["efectividad"] == []


def test_lectura_solo_pide_columnas_anonimas():
    with patch.object(mod, "PanelAdmin") as lector:
        lector.return_value._leer.return_value = []
        mod.leer_datos(7)
    columnas = " ".join(str(c.args[1]) for c in lector.return_value._leer.call_args_list)
    assert "usuario" not in columnas and "dato_afectado" not in columnas and "config" not in columnas


def test_pagina_comunidad_muestra_estadisticas(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from vista import cache
    monkeypatch.setattr(cache, "comunidad", lambda dias: DATOS)
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with patch("controlador.controlador_auth.ControladorAuth.obtener_usuarios_activos", return_value=["Keyla"]):
        app = AppTest.from_file(os.path.join(raiz, "vista", "rutas", "4_Comunidad.py"), default_timeout=60)
        app.session_state["usuario"] = "Keyla"
        app = app.run()
    assert not app.exception, [e.value for e in app.exception]
    metricas = {m.label: m.value for m in app.metric}
    assert metricas["Motor más conectado"] == "MongoDB" and metricas["Anomalías encontradas"] == "5"
    assert len(app.dataframe) == 2
