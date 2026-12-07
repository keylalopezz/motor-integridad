"""Pruebas del script que mantiene activos los servicios gratuitos (servicios simulados)."""

import os
import sys
from unittest.mock import MagicMock, patch

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(RAIZ, "scripts"))
import mantener_activo as ma


def test_reintenta_hasta_que_el_servicio_responde():
    llamadas = []

    def servicio():
        llamadas.append(1)
        if len(llamadas) < 2:
            raise ConnectionError("hibernado")
        return "ok"

    ok, detalle, _ = ma.con_reintentos(servicio, intentos=3, espera=0)
    assert ok and detalle == "ok" and len(llamadas) == 2
    ok, detalle, _ = ma.con_reintentos(lambda: 1 / 0, intentos=2, espera=0)
    assert not ok and "ZeroDivisionError" in detalle


def supabase_falso(conexiones):
    cliente = MagicMock()
    usuarios, conex = MagicMock(), MagicMock()
    usuarios.select.return_value.limit.return_value.execute.return_value.data = [{"id": 1}]
    conex.select.return_value.eq.return_value.execute.return_value.data = conexiones
    cliente.table.side_effect = lambda nombre: usuarios if nombre == "usuarios_sistema" else conex
    return cliente


def test_revisa_supabase_y_cada_motor_del_usuario():
    conexiones = [{"usuario": "Keyla", "motor": "mongodb"}, {"usuario": "Keyla", "motor": "cassandra"},
                  {"usuario": "Keyla", "motor": "github"}]
    adaptador = MagicMock()
    adaptador.verificar_salud.return_value = {"estado": "Disponible", "detalle": "tienda"}
    with patch("modelo.supabase_client.SupabaseClient") as sc, \
            patch("modelo.adaptadores.get_adapter", return_value=adaptador) as fabrica:
        sc.return_value.get_client.return_value = supabase_falso(conexiones)
        filas = ma.revisar_bases("Keyla")
    assert [f[0] for f in filas] == ["Supabase", "Mongodb (Keyla)", "Cassandra (Keyla)"]
    assert all(f[1] == "✅ activo" for f in filas)
    assert fabrica.call_count == 2 and adaptador.cerrar.call_count == 2


def test_sin_secretos_y_sin_app_no_falla(monkeypatch, tmp_path):
    for variable in ("SUPABASE_URL", "SUPABASE_KEY", "ENCRYPTION_KEY", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(ma, "SALIDA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["mantener_activo.py", "--sin-app"])
    assert ma.main() == 0
    assert "Faltan los secretos" in (tmp_path / "reporte.md").read_text(encoding="utf-8")


def test_un_servicio_caido_hace_fallar_el_flujo(monkeypatch, tmp_path):
    monkeypatch.setenv("SUPABASE_URL", "x")
    monkeypatch.setenv("SUPABASE_KEY", "x")
    monkeypatch.setenv("ENCRYPTION_KEY", "x")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(ma, "SALIDA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["mantener_activo.py", "--sin-app"])
    monkeypatch.setattr(ma, "revisar_bases", lambda usuario: [("Supabase", "❌ error", "pausado", 0.0)])
    assert ma.main() == 1


def test_lee_un_registro_real_ademas_del_ping():
    adaptador = MagicMock()
    adaptador.listar_recursos.return_value = [{"nombre": "pagos"}, {"nombre": "pedidos"}]
    assert ma.actividad_real(adaptador) == "lectura en «pagos»"
    adaptador.obtener_muestra.assert_called_once_with("pagos", 1)
    adaptador.listar_recursos.side_effect = RuntimeError("sin permisos")
    assert ma.actividad_real(adaptador) == "sin lectura (RuntimeError)"


def bundle_astra(host="0a1b2c3d-1111-2222-3333-444455556666-us-east1.db.astra.datastax.com"):
    import base64, io, json, zipfile
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as z:
        z.writestr("config.json", json.dumps({"host": host, "port": 29042}))
    return base64.b64encode(salida.getvalue()).decode()


def test_id_de_la_base_astra_desde_el_bundle():
    assert ma.id_base_astra(bundle_astra()) == "0a1b2c3d-1111-2222-3333-444455556666"


def test_reanuda_astra_con_el_token_de_la_conexion(monkeypatch):
    monkeypatch.delenv("ASTRA_TOKEN", raising=False)
    config = {"CASSANDRA_BUNDLE_B64": bundle_astra(), "CASSANDRA_CLIENT_ID": "token",
              "CASSANDRA_CLIENT_SECRET": "AstraCS:abc"}
    respuesta = MagicMock(status=202)
    respuesta.__enter__.return_value = respuesta
    with patch("modelo.gestor_conexiones.GestorConexiones") as gestor, \
            patch.object(ma.urllib.request, "urlopen", return_value=respuesta) as urlopen:
        gestor.return_value.obtener_conexion.return_value = config
        resultado = ma.reanudar_astra("Keyla")
    peticion = urlopen.call_args[0][0]
    assert peticion.full_url == "https://api.astra.datastax.com/v2/databases/0a1b2c3d-1111-2222-3333-444455556666/resume"
    assert peticion.get_header("Authorization") == "Bearer AstraCS:abc" and "HTTP 202" in resultado


def test_reanudar_sin_permiso_explica_que_hacer(monkeypatch):
    monkeypatch.delenv("ASTRA_TOKEN", raising=False)
    import urllib.error
    config = {"CASSANDRA_BUNDLE_B64": bundle_astra(), "CASSANDRA_CLIENT_SECRET": "AstraCS:abc"}
    error = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
    with patch("modelo.gestor_conexiones.GestorConexiones") as gestor, \
            patch.object(ma.urllib.request, "urlopen", side_effect=error):
        gestor.return_value.obtener_conexion.return_value = config
        assert "no tiene permiso" in ma.reanudar_astra("Keyla")
    with patch("modelo.gestor_conexiones.GestorConexiones") as gestor:
        gestor.return_value.obtener_conexion.return_value = {"CASSANDRA_BUNDLE_B64": bundle_astra(),
                                                             "CASSANDRA_CLIENT_SECRET": "secreto-normal"}
        assert "falta un token AstraCS" in ma.reanudar_astra("Keyla")


def test_cassandra_caida_intenta_reanudar(monkeypatch):
    # 1.ª llamada: Supabase responde; 2.ª: el ping a Cassandra falla
    resultados = iter([(True, "1 fila", 1.0), (False, "DriverException", 0.0)])
    monkeypatch.setattr(ma, "con_reintentos", lambda funcion, *a, **k: next(resultados))
    monkeypatch.setattr(ma, "reanudar_astra", lambda usuario: "reanudación solicitada")
    with patch("modelo.supabase_client.SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase_falso([{"usuario": "Keyla", "motor": "cassandra"}])
        filas = ma.revisar_bases("Keyla")
    assert filas[-1] == ("Cassandra (Keyla)", "❌ error", "DriverException · reanudación solicitada", 0.0)


def _en_actions(monkeypatch, tmp_path, filas):
    for variable in ("SUPABASE_URL", "SUPABASE_KEY", "ENCRYPTION_KEY"):
        monkeypatch.setenv(variable, "x")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "org/repo")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(ma, "SALIDA", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["mantener_activo.py", "--sin-app"])
    monkeypatch.setattr(ma, "revisar_bases", lambda usuario: filas)


def test_servicio_caido_abre_una_sola_issue_y_no_falla(monkeypatch, tmp_path):
    _en_actions(monkeypatch, tmp_path, [("Cassandra (Keyla)", "❌ error", "hibernada", 0.0)])
    llamadas = []

    def github(metodo, ruta, datos=None):
        llamadas.append((metodo, ruta, datos))
        return [] if metodo == "GET" else {"number": 9}
    monkeypatch.setattr(ma, "_github", github)
    assert ma.main() == 0
    assert [(m, r) for m, r, _ in llamadas] == [("GET", "/issues?state=open&labels=servicio-caido&per_page=10"),
                                                 ("POST", "/issues")]
    assert "Cassandra (Keyla)" in llamadas[1][2]["body"] and llamadas[1][2]["labels"] == ["servicio-caido"]

    # En la siguiente revisión solo se edita el cuerpo (no envía correos)
    llamadas.clear()
    monkeypatch.setattr(ma, "_github", lambda m, r, d=None: llamadas.append((m, r, d)) or ([{"number": 9}] if m == "GET" else {}))
    assert ma.main() == 0
    assert [(m, r) for m, r, _ in llamadas][1] == ("PATCH", "/issues/9")


def test_servicios_recuperados_cierran_la_issue(monkeypatch, tmp_path):
    _en_actions(monkeypatch, tmp_path, [("Supabase", "✅ activo", "ok", 1.0)])
    llamadas = []
    monkeypatch.setattr(ma, "_github", lambda m, r, d=None: llamadas.append((m, r, d)) or ([{"number": 9}] if m == "GET" else {}))
    assert ma.main() == 0
    assert llamadas[-1] == ("PATCH", "/issues/9", {"state": "closed"})


def test_si_no_se_puede_crear_la_issue_el_flujo_falla(monkeypatch, tmp_path):
    _en_actions(monkeypatch, tmp_path, [("Supabase", "❌ error", "pausado", 0.0)])
    monkeypatch.setattr(ma, "_github", MagicMock(side_effect=RuntimeError("sin permiso")))
    assert ma.main() == 1


def test_la_issue_menciona_al_dueno_y_recuerda_una_vez_al_dia(monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setenv("GITHUB_REPOSITORY", "keyla/motor")
    monkeypatch.delenv("GITHUB_REPOSITORY_OWNER", raising=False)
    ahora = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
    llamadas = []

    def github(abierta):
        def llamar(metodo, ruta, datos=None):
            llamadas.append((metodo, ruta, datos))
            return ([abierta] if abierta else []) if metodo == "GET" else {"number": 9}
        return llamar

    # Se abre: el cuerpo menciona al dueño (correo) y guarda la hora del aviso
    monkeypatch.setattr(ma, "_github", github(None))
    ma.avisar_en_issue(["Cassandra (Keyla)"], "reporte", ahora)
    cuerpo = llamadas[-1][2]["body"]
    assert cuerpo.startswith("@keyla ") and ma._ultimo_aviso(cuerpo) == ahora

    # 4 horas después: solo se edita (sin comentario, sin correo)
    llamadas.clear()
    monkeypatch.setattr(ma, "_github", github({"number": 9, "body": cuerpo}))
    ma.avisar_en_issue(["Cassandra (Keyla)"], "reporte", ahora + timedelta(hours=4))
    assert [m for m, _, _ in llamadas] == ["GET", "PATCH"]
    assert ma._ultimo_aviso(llamadas[-1][2]["body"]) == ahora

    # 24 horas después: un comentario recordatorio con mención y se renueva la hora
    llamadas.clear()
    ma.avisar_en_issue(["Cassandra (Keyla)"], "reporte", ahora + timedelta(hours=24))
    assert [m for m, _, _ in llamadas] == ["GET", "POST", "PATCH"]
    assert llamadas[1][2]["body"].startswith("@keyla recordatorio")
    assert ma._ultimo_aviso(llamadas[2][2]["body"]) == ahora + timedelta(hours=24)

    # Recuperado: comentario con mención y cierre
    llamadas.clear()
    ma.avisar_en_issue([], "reporte", ahora + timedelta(hours=30))
    assert llamadas[1][2]["body"].startswith("@keyla ✅") and llamadas[2][2] == {"state": "closed"}
