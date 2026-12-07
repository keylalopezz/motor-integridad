"""Pruebas de humo de las páginas Streamlit (``streamlit.testing``) con los datos de Supabase simulados."""

import os
import sys
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(RAIZ)
from vista import cache

RUTAS = os.path.join(RAIZ, "vista", "rutas")
VIOLACIONES = [
    {"regla_id": "r1", "tipo": "unicidad", "motores_involucrados": "mongodb", "dato_afectado": {"_id": "U004"},
     "detectado_en": "2026-11-14T10:00:00+00:00", "reglas": {"tipo": "unicidad", "coleccion_origen": "usuarios"}},
    {"regla_id": "r2", "tipo": "referencial", "motores_involucrados": "cassandra,mongodb", "dato_afectado": {"id": "PA3"},
     "detectado_en": "2026-11-14T10:00:00+00:00"},
]
EVENTOS = [
    {"usuario": "Keyla", "accion": "escaneo", "creado_en": "2026-11-14T10:00:00+00:00",
     "detalle": {"anomalias": 2, "duracion_ms": 1500, "origen": "web"}},
    {"usuario": "Keyla", "accion": "escaneo", "creado_en": "2026-11-14T11:00:00+00:00",
     "detalle": {"anomalias": 2, "duracion_ms": 900, "origen": "cli"}},
    {"usuario": "Keyla", "accion": "reporte_excel", "creado_en": "2026-11-14T11:05:00+00:00", "detalle": {}},
]
REGLAS = [{"id": "r1", "tipo": "unicidad", "motor_origen": "mongodb", "coleccion_origen": "usuarios", "campo": "email",
           "creado_en": "2026-11-14T09:00:00"}]


@pytest.fixture
def datos(monkeypatch):
    """Sustituye las lecturas cacheadas por datos fijos (sin Supabase)."""
    monkeypatch.setattr(cache, "violaciones", lambda usuario: VIOLACIONES)
    monkeypatch.setattr(cache, "reglas", lambda usuario: REGLAS)
    monkeypatch.setattr(cache, "motores", lambda usuario: ["mongodb", "cassandra"])
    monkeypatch.setattr(cache, "github_configurado", lambda usuario: "org/repo")
    monkeypatch.setattr(cache, "eventos", lambda usuario, dias, todos: EVENTOS)
    monkeypatch.setattr(cache, "historial", lambda usuario, accion, limite=20: [e for e in EVENTOS if e["accion"] == accion])
    monkeypatch.setattr(cache, "invalidar", lambda: None)


def pagina(nombre: str) -> AppTest:
    app = AppTest.from_file(os.path.join(RUTAS, nombre), default_timeout=60)
    app.session_state["logged_in"] = True
    app.session_state["usuario"] = "Keyla"
    return app.run()


def sin_errores(app: AppTest) -> AppTest:
    assert not app.exception, [e.value for e in app.exception]
    return app


def test_reportes_ofrece_pdf_excel_y_github(datos):
    app = sin_errores(pagina("6_Reportes.py"))
    assert "Se detectaron 2 anomalía(s)" in app.warning[0].value
    assert any("Publicar en Issue de org/repo" in b.label for b in app.button)
    assert len(app.expander) == 2


def test_reportes_crea_el_issue(datos):
    app = pagina("6_Reportes.py")
    with patch("modelo.integraciones.github_issues.publicar_anomalias") as publicar:
        publicar.return_value = {"numero": 5, "url": "https://github.com/org/repo/issues/5", "accion": "creado"}
        boton = next(b for b in app.button if "Publicar en Issue" in b.label)
        app = sin_errores(boton.click().run())
    publicar.assert_called_once()
    assert "Issue #5 creado" in app.success[0].value


def test_dashboard_muestra_utilizacion_y_telemetria(datos):
    app = sin_errores(pagina("3_Dashboard.py"))
    metricas = {m.label: m.value for m in app.metric}
    assert metricas["Anomalías Detectadas"] == "2"
    assert metricas["Acciones desde la CLI"] == "1"
    assert metricas["Duración media del escaneo"] == "1.2 s"
    assert metricas["Reportes exportados"] == "1"


def test_ejecucion_muestra_el_historial_de_escaneos(datos):
    app = sin_errores(pagina("2_Verificacion.py"))
    assert app.checkbox[0].label.startswith("Publicar el resultado como Issue")
    assert len(app.dataframe) == 1


def test_conexiones_incluye_la_integracion_con_github(datos):
    app = pagina("0_Conexiones.py")
    app.selectbox[0].select("GitHub (integración)")
    app = sin_errores(app.run())
    assert any("Repositorio" in t.label for t in app.text_input)


def test_reglas_y_monitor_cargan(datos):
    sin_errores(pagina("1_Reglas.py"))
    app = sin_errores(pagina("5_Monitor.py"))
    assert any("Logs de tu actividad" in s.value for s in app.subheader)


def test_app_sin_supabase_muestra_error_controlado():
    app = AppTest.from_file(os.path.join(RAIZ, "vista", "app.py"), default_timeout=60).run()
    assert not app.exception
    assert "No se pudo conectar con Supabase" in app.error[0].value


@pytest.fixture
def supabase_simulado():
    from unittest.mock import MagicMock
    from modelo.supabase_client import SupabaseClient
    cliente = MagicMock()
    with patch.object(SupabaseClient, "get_client", return_value=cliente):
        yield cliente


def app_con_sesion(**estado) -> AppTest:
    app = AppTest.from_file(os.path.join(RAIZ, "vista", "app.py"), default_timeout=60)
    app.session_state["logged_in"] = True
    app.session_state["usuario"] = "Keyla"
    for clave, valor in estado.items():
        app.session_state[clave] = valor
    return app.run()


def test_sesion_activa_muestra_su_duracion(datos, supabase_simulado):
    import time
    app = sin_errores(app_con_sesion(inicio_sesion=time.time() - 600))
    assert any("Sesión activa hace 10 min" in c.value for c in app.sidebar.caption)


def test_sesion_expira_por_inactividad(datos, supabase_simulado):
    import time
    app = sin_errores(app_con_sesion(inicio_sesion=time.time() - 7200, ultima_interaccion=time.time() - 3600))
    assert app.session_state["logged_in"] is False
    assert "expiró" in app.warning[0].value
    insertados = [c.args[0] for c in supabase_simulado.table.return_value.insert.call_args_list]
    assert any(fila.get("accion") == "sesion_expirada" for fila in insertados)


# --------------------------------------------------------------------------- panel de administrador

def pagina_admin(**estado) -> AppTest:
    app = AppTest.from_file(os.path.join(RUTAS, "7_Administrador.py"), default_timeout=60)
    for clave, valor in estado.items():
        app.session_state[clave] = valor
    return app.run()


@pytest.fixture
def datos_admin(monkeypatch):
    from tests.test_panel_admin import DATOS
    monkeypatch.setattr(cache, "datos_admin", lambda dias: DATOS)
    return DATOS


def test_panel_admin_bloquea_a_usuarios_normales(datos_admin):
    app = sin_errores(pagina_admin(logged_in=True, usuario="Keyla"))
    assert "solo para el administrador" in app.error[0].value
    assert not app.dataframe


def test_panel_admin_muestra_usuarios_y_ficha(datos_admin):
    app = sin_errores(pagina_admin(logged_in=True, es_admin=True, admin_seccion="ficha"))
    metricas = {m.label: m.value for m in app.metric}
    assert metricas["Usuarios registrados"] == "2"
    assert metricas["Intentos fallidos"] == "2"
    assert app.selectbox(key="admin_usuario_ficha").value == "Keyla"
    assert len(app.dataframe) > 10  # resumen, perfil y secciones de la ficha


def test_panel_admin_filtra_y_prepara_exportaciones(datos_admin):
    app = pagina_admin(logged_in=True, es_admin=True, admin_seccion="usuarios")
    app.text_input(key="admin_buscar").input("adrian")
    app = sin_errores(app.run())
    assert any("1 de 2 usuarios" in c.value for c in app.caption)
    boton = next(b for b in app.button if b.label == "📦 Preparar Excel y PDF")
    app = sin_errores(boton.click().run())
    assert len(app.get("download_button")) == 2


def login_app() -> AppTest:
    return AppTest.from_file(os.path.join(RAIZ, "vista", "login.py"), default_timeout=60).run()


def test_login_unico_reconoce_al_administrador():
    with patch("controlador.controlador_auth.ControladorAuth.ingresar", return_value=(True, "ok", None, True)) as ingresar:
        app = login_app()
        assert not app.tabs
        app.text_input(key="usuario_login").input("admin")
        app.text_input(key="password_login").input("ClaveSegura2026")
        app = sin_errores(next(b for b in app.button if b.label == "Ingresar").click().run())
    assert ingresar.call_args.args[:2] == ("admin", "ClaveSegura2026")
    assert app.session_state["es_admin"] is True and app.session_state["usuario"] is None


def test_login_unico_abre_la_sesion_del_usuario():
    with patch("controlador.controlador_auth.ControladorAuth.ingresar", return_value=(True, "ok", "Keyla", False)), \
            patch("controlador.controlador_auth.ControladorAuth.iniciar_sesion", return_value="s1"):
        app = login_app()
        app.text_input(key="usuario_login").input("keyla")
        app.text_input(key="password_login").input("secreto1")
        app = sin_errores(next(b for b in app.button if b.label == "Ingresar").click().run())
    assert app.session_state["usuario"] == "Keyla" and app.session_state["sesion_id"] == "s1"
    assert "es_admin" not in app.session_state


def test_login_muestra_el_error_sin_revelar_la_cuenta():
    with patch("controlador.controlador_auth.ControladorAuth.ingresar",
               return_value=(False, "Usuario o contraseña incorrectos.", None, False)):
        app = login_app()
        app.text_input(key="usuario_login").input("admin")
        app.text_input(key="password_login").input("mala")
        app = sin_errores(next(b for b in app.button if b.label == "Ingresar").click().run())
    assert "incorrectos" in app.error[0].value and "logged_in" not in app.session_state


def test_login_y_registro_se_alternan_con_botones():
    app = login_app()
    app = sin_errores(app.button(key="ir_registro").click().run())
    assert any(b.label == "Registrarse" for b in app.button)
    app = sin_errores(app.button(key="ir_login").click().run())
    assert any(b.label == "Ingresar" for b in app.button)


def test_app_registra_la_pagina_visitada(datos, supabase_simulado):
    app = sin_errores(app_con_sesion())
    insertados = [c.args[0] for c in supabase_simulado.table.return_value.insert.call_args_list]
    assert {"usuario": "Keyla", "accion": "pagina", "detalle": {"pagina": "Dashboard"}} in insertados
    assert app.session_state["pagina_actual"] == "Dashboard"


def test_app_admin_solo_ve_el_panel(datos_admin, supabase_simulado):
    app = AppTest.from_file(os.path.join(RAIZ, "vista", "app.py"), default_timeout=60)
    app.session_state["logged_in"] = True
    app.session_state["es_admin"] = True
    app = sin_errores(app.run())
    assert app.title[0].value == "🛡️ Panel de administración"
    assert any("bitácora" in c.value for c in app.sidebar.caption)
    assert app.session_state["admin_seccion"] == "dashboard"
    assert app.header[0].value == "📊 Dashboard global"


@pytest.mark.parametrize("seccion, titulo", [("usuarios", "👥 Usuarios"), ("alertas", "🚨 Alertas de seguridad"),
                                             ("intentos", "🔐 Intentos fallidos"), ("salud", "🩺 Salud de la plataforma"),
                                             ("bitacora", "📜 Bitácora del administrador")])
def test_panel_admin_muestra_solo_la_seccion_elegida(datos_admin, seccion, titulo):
    app = sin_errores(pagina_admin(logged_in=True, es_admin=True, admin_seccion=seccion))
    assert [h.value for h in app.header] == [titulo]
    assert not any(c.label == "Usuarios activos por día" for c in app.metric)


def test_panel_admin_dibuja_el_dashboard_global(datos_admin):
    app = sin_errores(pagina_admin(logged_in=True, es_admin=True))
    metricas = {m.label: m.value for m in app.metric}
    assert metricas["Anomalías detectadas"] == "3"
    assert len(app.get("vega_lite_chart")) + len(app.get("arrow_vega_lite_chart")) >= 10


def test_panel_admin_registra_fichas_y_exportaciones_en_la_bitacora(datos_admin):
    from modelo.bitacora_admin import BitacoraAdmin
    with patch.object(BitacoraAdmin, "registrar") as registrar, \
            patch.object(BitacoraAdmin, "obtener", return_value=[{"accion": "ver_ficha", "detalle": {"usuario": "Keyla", "dias": 30},
                                                                   "ip": "1.2.3.4", "creado_en": "2026-12-07T14:00:00+00:00"}]):
        app = sin_errores(pagina_admin(logged_in=True, es_admin=True, admin_ip="1.2.3.4", admin_seccion="ficha"))
        registrar.assert_called_once_with("ver_ficha", {"usuario": "Keyla", "dias": 30}, "1.2.3.4")
        app = sin_errores(app.run())  # recargar la página no repite el registro
        assert registrar.call_count == 1
        botones = [b for b in app.button if b.label == "📦 Preparar Excel y PDF"]
        app = sin_errores(botones[-1].click().run())  # exportar la ficha
        registrar.assert_called_with("preparar_exportacion", {"usuario": "Keyla", "dias": 30}, "1.2.3.4")
        app.session_state["admin_seccion"] = "bitacora"
        app = sin_errores(app.run())
    assert any("Consultó la ficha de «Keyla»" in str(df.value.values.tolist()) for df in app.dataframe)


def test_panel_admin_muestra_alertas_de_seguridad(datos_admin):
    app = sin_errores(pagina_admin(logged_in=True, es_admin=True))
    assert "alerta(s) de seguridad crítica(s)" in app.error[0].value
    metricas = {m.label: m.value for m in app.metric}
    assert int(metricas["Alertas de seguridad"]) >= 1


def test_panel_admin_muestra_la_salud_de_la_plataforma(datos_admin):
    app = sin_errores(pagina_admin(logged_in=True, es_admin=True, admin_seccion="salud"))
    assert any("Validación pre-escritura" in m.value for m in app.markdown)
    assert "Errores en el log" in {m.label for m in app.metric}
    assert any("IP que se guarda" in m.value for m in app.markdown)


def test_registro_requiere_la_casilla_de_privacidad():
    with patch("controlador.controlador_auth.ControladorAuth.registrar", return_value=(True, "ok")) as registrar:
        app = sin_errores(login_app().button(key="ir_registro").click().run())
        boton = next(b for b in app.button if b.label == "Registrarse")
        assert boton.disabled
        campos = {t.label: t for t in app.text_input}
        campos["Nombre de usuario"].input("Nuevo")
        campos["Contraseña"].input("secreto1")
        app.checkbox(key="acepta_privacidad").check()
        app = sin_errores(app.run())
        boton = next(b for b in app.button if b.label == "Registrarse")
        assert not boton.disabled
        app = sin_errores(boton.click().run())
    registrar.assert_called_once_with("Nuevo", "secreto1", True)
    # Vuelve al login con el aviso y el nombre ya escrito
    assert "Cuenta creada" in app.success[0].value
    assert app.text_input(key="usuario_login").value == "Nuevo"


def test_login_abre_la_politica_de_privacidad():
    app = AppTest.from_file(os.path.join(RAIZ, "vista", "login.py"), default_timeout=60).run()
    app = sin_errores(app.button(key="politica_pie").click().run())
    assert any("Ley N.° 29733" in m.value for m in app.markdown)


# --------------------------------------------------------------------------- gestión de usuarios

@pytest.fixture
def datos_gestion(monkeypatch):
    from tests.test_panel_admin import DATOS
    datos = {**DATOS, "usuarios": [{**u, "id": n} for n, u in enumerate(DATOS["usuarios"], 1)]
             + [{"id": 3, "usuario": "Keyla ", "creado_en": "2026-11-03T10:00:00+00:00"}]}
    lector = lambda dias: datos  # noqa: E731
    lector.clear = lambda: None  # como st.cache_data
    monkeypatch.setattr(cache, "datos_admin", lector)
    return datos


def test_gestion_avisa_de_nombres_casi_iguales(datos_gestion):
    app = sin_errores(pagina_admin(logged_in=True, es_admin=True, admin_seccion="gestion"))
    assert "«Keyla»" in app.warning[0].value and "«Keyla␣»" in app.warning[0].value
    assert app.selectbox(key="admin_gestion_usuario").value == 1


def test_gestion_elimina_solo_tras_confirmar(datos_gestion):
    from modelo.bitacora_admin import BitacoraAdmin
    from modelo.gestion_usuarios import GestionUsuarios
    with patch.object(GestionUsuarios, "__init__", lambda self: None), \
            patch.object(GestionUsuarios, "eliminar", return_value=(True, "Cuenta «Keyla␣» eliminada con todos sus datos.", "Keyla ")) as eliminar, \
            patch.object(BitacoraAdmin, "registrar") as registrar:
        app = pagina_admin(logged_in=True, es_admin=True, admin_seccion="gestion", admin_ip="1.2.3.4")
        app.selectbox(key="admin_gestion_usuario").set_value(3)
        app = sin_errores(app.run())
        assert app.button(key="eliminar_3").disabled
        app.checkbox(key="entiende_3").check()
        app.text_input(key="confirmar_3").input("eliminar")
        app = sin_errores(app.run())
        assert not app.button(key="eliminar_3").disabled
        app = sin_errores(app.button(key="eliminar_3").click().run())
        eliminar.assert_called_once_with(3)
        assert registrar.call_args.args[0] == "eliminar_usuario" and registrar.call_args.args[1]["usuario"] == "Keyla "
    assert "eliminada" in app.success[0].value


def test_gestion_restablece_y_muestra_la_temporal_una_vez(datos_gestion):
    from modelo.bitacora_admin import BitacoraAdmin
    from modelo.gestion_usuarios import GestionUsuarios
    with patch.object(GestionUsuarios, "__init__", lambda self: None), \
            patch.object(GestionUsuarios, "restablecer_password", return_value=(True, "ok", "Keyla", "TempClave234")), \
            patch.object(BitacoraAdmin, "registrar") as registrar:
        app = pagina_admin(logged_in=True, es_admin=True, admin_seccion="gestion")
        app = sin_errores(app.button(key="restablecer_1").click().run())
        registrar.assert_called_with("restablecer_password", {"usuario": "Keyla"}, None)
        assert app.code[0].value == "TempClave234"
        app.session_state["admin_seccion"] = "usuarios"
        app = sin_errores(app.run())
    assert "admin_temporal" not in app.session_state


def test_cuenta_eliminada_cierra_la_sesion_del_usuario(datos, supabase_simulado):
    supabase_simulado.table.return_value.update.return_value.eq.return_value.execute.return_value.data = []
    app = sin_errores(app_con_sesion())
    assert app.session_state["logged_in"] is False
    assert "eliminada por el administrador" in app.warning[0].value
