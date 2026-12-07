"""Salud de la plataforma: estadísticas por motor, rendimiento frente al RNF y errores del log."""

import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo import salud


def ev(accion, **detalle):
    return {"accion": accion, "detalle": detalle, "creado_en": "2026-12-07T14:00:00+00:00"}


EVENTOS = [
    ev("escaneo", duracion_ms=2000, errores=0,
       por_motor={"mongodb": {"lecturas": 2, "registros": 100, "ms": 400.0, "errores": 0},
                  "redis": {"lecturas": 1, "registros": 10, "ms": 50.0, "errores": 1}}),
    ev("escaneo", duracion_ms=4000, errores=1,
       por_motor={"mongodb": {"lecturas": 2, "registros": 100, "ms": 600.0, "errores": 0}}),
    ev("prueba_conexion", motor="mongodb", ok=True, latencia_ms=80),
    ev("prueba_conexion", motor="mongodb", ok=True, latencia_ms=120),
    ev("prueba_conexion", motor="cassandra", ok=False, error="NoHostAvailable"),
    ev("diagnostico", motor="cassandra", ok=True),
    ev("validacion", duracion_ms=15), ev("validacion", duracion_ms=40), ev("validacion", duracion_ms=3500),
    ev("escaneo"),  # escaneo antiguo sin estadísticas por motor
]


def test_estadisticas_por_motor():
    filas = {f["Motor"]: f for f in salud.por_motor(EVENTOS)}
    assert list(filas) == ["cassandra", "mongodb", "redis"]
    mongo = filas["mongodb"]
    assert mongo["Escaneos"] == 2 and mongo["Lecturas"] == 4 and mongo["Registros leídos"] == 200
    assert mongo["Tiempo medio por lectura"] == "250 ms" and mongo["Éxito en escaneos"] == "100 %"
    assert mongo["Latencia media de conexión"] == "100 ms" and mongo["Éxito de conexión"] == "100 %"
    assert filas["redis"]["Éxito en escaneos"] == "50 %"
    assert filas["cassandra"]["Éxito de conexión"] == "50 %" and filas["cassandra"]["Escaneos"] == 0


def test_rendimiento_frente_al_rnf():
    r = salud.rendimiento(EVENTOS)
    assert r["validacion"]["Validaciones"] == "3" and r["validacion"]["Dentro de 3 s"] == "67 %"
    assert r["validacion"]["Máximo"] == "3 500 ms" and r["validacion"]["Cumple el RNF (< 3 s)"] == "❌ No"
    assert r["escaneo"]["Escaneos"] == "3" and r["escaneo"]["Tiempo medio"] == "3 000 ms"
    assert r["escaneo"]["Con reglas en error"] == "33 %"  # 1 de 3 escaneos registrados
    rapido = salud.rendimiento([ev("validacion", duracion_ms=10)])
    assert rapido["validacion"]["Cumple el RNF (< 3 s)"] == "✅ Sí"
    assert salud.rendimiento([])["validacion"]["Cumple el RNF (< 3 s)"] == "—"


def test_percentil():
    assert salud.percentil([1, 2, 3, 4], 50) == 2.5
    assert salud.percentil([], 95) is None
    assert salud.percentil([7], 95) == 7


def test_errores_del_log_saneados():
    registros = [
        {"fecha": "2026-12-07 10:00:00", "nivel": "ERROR", "modulo": "motor.verificador", "usuario": "Keyla",
         "mensaje": "No se pudo evaluar: mongodb+srv://admin:Sup3rSecreta@cluster0.abcde.mongodb.net/db falló"},
        {"fecha": "2026-12-07 10:01:00", "nivel": "INFO", "modulo": "motor.sesiones", "mensaje": "ok"},
        {"fecha": "2026-12-07 10:02:00", "nivel": "WARNING", "modulo": "motor.metricas", "mensaje": "tabla"},
    ]
    filas = salud.errores_recientes(registros)
    assert len(filas) == 2
    assert "Sup3rSecreta" not in filas[0]["Mensaje"] and "ad•••n:••••@cluster0.ab•••" in filas[0]["Mensaje"]
    resumen = salud.resumen_salud({"eventos": EVENTOS}, registros)
    assert resumen["kpis"] == {"Errores en el log": 1, "Advertencias en el log": 1}
