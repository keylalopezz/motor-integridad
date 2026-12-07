"""Pruebas del panel de administrador: enmascarado, datos del cliente, cálculos, exportación y acceso."""

import io
import json
import os
import sys
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo import administrador, exportar_admin, panel_admin
from modelo.cliente_web import analizar_user_agent, datos_cliente, ip_desde_cabeceras
from modelo.enmascarar import (SECRETO_GUARDADO, enmascarar_host, enmascarar_ip, enmascarar_texto, limpiar_uri,
                               resumen_conexion)
from modelo.metricas_uso import ACCIONES, recortar

SECRETOS = ["Sup3rSecreta", "pwRedis99", "AstraCS:tokensecreto", "github_pat_ABC123", "clientesecreto"]

UA_CHROME_WIN = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Chrome/131.0.0.0 Safari/537.36")
UA_SAFARI_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                    "Version/17.5 Mobile/15E148 Safari/604.1")
UA_EDGE = UA_CHROME_WIN + " Edg/131.0.2903.70"
UA_FIREFOX_ANDROID = "Mozilla/5.0 (Android 14; Mobile; rv:133.0) Gecko/133.0 Firefox/133.0"
UA_TABLET = ("Mozilla/5.0 (Linux; Android 13; SM-X200) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/130.0.0.0 Safari/537.36")


# --------------------------------------------------------------------------- cliente web

@pytest.mark.parametrize("ua, navegador, sistema, dispositivo", [
    (UA_CHROME_WIN, "Chrome 131", "Windows 10/11", "Computadora"),
    (UA_SAFARI_IPHONE, "Safari 17", "iOS 17", "Celular"),
    (UA_EDGE, "Edge 131", "Windows 10/11", "Computadora"),
    (UA_FIREFOX_ANDROID, "Firefox 133", "Android 14", "Celular"),
    (UA_TABLET, "Chrome 130", "Android 13", "Tablet"),
    ("", "Desconocido", "Desconocido", "Desconocido"),
])
def test_user_agent(ua, navegador, sistema, dispositivo):
    assert analizar_user_agent(ua) == {"navegador": navegador, "sistema": sistema, "dispositivo": dispositivo}


def test_ip_real_detras_del_proxy_de_streamlit():
    assert ip_desde_cabeceras({"X-Forwarded-For": "190.12.34.56, 10.0.0.1"}) == "190.12.34.56"
    assert ip_desde_cabeceras({"x-real-ip": "200.1.1.1"}) == "200.1.1.1"
    assert ip_desde_cabeceras({}, "127.0.0.1") == "127.0.0.1"
    assert ip_desde_cabeceras({}) is None


def test_ip_ignora_los_proxys_internos_de_streamlit_cloud():
    # Los proxys internos (10.x) van delante o detrás: se guarda la primera IP pública
    assert ip_desde_cabeceras({"X-Forwarded-For": "10.13.179.5, 190.12.34.56"}) == "190.12.34.56"
    assert ip_desde_cabeceras({"X-Forwarded-For": "10.13.179.5"}, "172.17.0.1") == "10.13.179.5"
    assert ip_desde_cabeceras({}, "10.13.179.5") == "10.13.179.5"
    assert ip_desde_cabeceras({"Forwarded": 'for=10.0.0.2, for="201.240.1.2:4711"'}) == "201.240.1.2"
    assert ip_desde_cabeceras({"CF-Connecting-IP": "2800:200:e840::1"}, "10.0.0.1") == "2800:200:e840::1"
    assert ip_desde_cabeceras({"X-Forwarded-For": "basura, unknown"}, "127.0.0.1") == "127.0.0.1"


def test_datos_cliente_completos():
    datos = datos_cliente({"User-Agent": UA_CHROME_WIN, "X-Forwarded-For": "190.12.34.56",
                           "Accept-Language": "es-PE,es;q=0.9"}, zona_horaria="America/Lima")
    assert datos["ip"] == "190.12.34.56" and datos["navegador"] == "Chrome 131"
    assert datos["idioma"] == "es-PE" and datos["zona_horaria"] == "America/Lima"


# --------------------------------------------------------------------------- enmascarado

def test_enmascarar_textos_hosts_e_ips():
    assert enmascarar_texto("administrador") == "ad•••r"
    assert enmascarar_texto("ana") == "•••"
    assert enmascarar_texto(None) == "—"
    assert enmascarar_host("cluster0.abcde.mongodb.net") == "cluster0.ab•••.mongodb.net"
    assert enmascarar_host("immense-gannet-94442.upstash.io") == "im•••.upstash.io"
    assert enmascarar_host("localhost") == "localhost"
    assert enmascarar_host("190.12.34.56") == "190.12.•••.•••"
    assert enmascarar_ip("2800:200:abcd::1") == "2800:200:•••"


def test_limpiar_uri_quita_la_contrasena():
    uri = "mongodb+srv://admin:Sup3rSecreta@cluster0.abcde.mongodb.net/tienda?retryWrites=true"
    limpia = limpiar_uri(uri)
    assert limpia == "mongodb+srv://ad•••n:••••@cluster0.ab•••.mongodb.net/tienda"
    assert "Sup3rSecreta" not in limpia
    redis = limpiar_uri("rediss://default:pwRedis99@immense-gannet-94442.upstash.io:6379")
    assert redis == "rediss://de•••t:••••@im•••.upstash.io:6379" and "pwRedis99" not in redis


CONFIGS = {
    "mongodb": {"MONGO_URI": "mongodb+srv://admin:Sup3rSecreta@cluster0.abcde.mongodb.net/?retryWrites=true",
                "MONGO_DB": "ecommerce"},
    "redis": {"REDIS_HOST": "immense-gannet-94442.upstash.io", "REDIS_PORT": 6379, "REDIS_DB": 0,
              "REDIS_PASSWORD": "pwRedis99"},
    "cassandra": {"CASSANDRA_KEYSPACE": "pagos", "CASSANDRA_BUNDLE_B64": "UEsDBBQ=",
                  "CASSANDRA_CLIENT_ID": "token", "CASSANDRA_CLIENT_SECRET": "AstraCS:tokensecreto"},
    "github": {"GITHUB_TOKEN": "github_pat_ABC123", "GITHUB_REPO": "org/repo"},
}


@pytest.mark.parametrize("motor", list(CONFIGS))
def test_resumen_de_conexion_nunca_expone_secretos(motor):
    ficha = resumen_conexion(motor, CONFIGS[motor])
    texto = json.dumps(ficha, ensure_ascii=False)
    assert not any(s in texto for s in SECRETOS)
    assert "UEsDBBQ=" not in texto  # el bundle tampoco
    assert ficha["Contraseña"].startswith("••••")


def test_resumen_de_conexion_muestra_lo_permitido():
    mongo = resumen_conexion("mongodb", CONFIGS["mongodb"])
    assert mongo["Proveedor"] == "MongoDB Atlas" and mongo["Base de datos"] == "ecommerce"
    assert mongo["Host"] == "cluster0.ab•••.mongodb.net" and mongo["Usuario de BD"] == "ad•••n"
    assert mongo["Contraseña"] == SECRETO_GUARDADO
    redis = resumen_conexion("redis", CONFIGS["redis"])
    assert redis["Proveedor"] == "Upstash" and redis["Puerto"] == "6379"
    cassandra = resumen_conexion("cassandra", CONFIGS["cassandra"])
    assert cassandra["Proveedor"] == "DataStax Astra DB" and cassandra["Base de datos"] == "Keyspace pagos"
    # URL redis:// pegada en el campo host: se limpia igual
    pegada = resumen_conexion("redis", {"REDIS_HOST": "redis://default:pwRedis99@redis-1.redis-cloud.com:1234"})
    assert "pwRedis99" not in json.dumps(pegada) and pegada["Proveedor"] == "Redis Cloud"


def test_recortar_limita_el_tamano():
    assert recortar({"a": 1}) == {"a": 1}
    largo = recortar({"x": "y" * 5000}, 100)
    assert isinstance(largo, str) and largo.endswith("(recortado)")


# --------------------------------------------------------------------------- datos de ejemplo

AHORA = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)


def evento(usuario, accion, minuto, **detalle):
    return {"usuario": usuario, "accion": accion, "detalle": detalle,
            "creado_en": f"2026-12-07T14:{minuto:02d}:00+00:00"}


DATOS = {
    "dias": 30,
    "generado_en": AHORA.isoformat(),
    "usuarios": [
        {"usuario": "Keyla", "creado_en": "2026-11-01T10:00:00+00:00", "ultimo_acceso": "2026-12-07T14:58:00+00:00"},
        {"usuario": "Adrian", "creado_en": "2026-11-02T10:00:00+00:00", "ultimo_acceso": "2026-12-01T10:00:00+00:00"},
    ],
    "sesiones": [
        {"usuario": "Keyla", "inicio": "2026-12-06T10:00:00+00:00", "fin": "2026-12-06T10:45:00+00:00",
         "ultima_actividad": "2026-12-06T10:45:00+00:00", "motivo_cierre": "logout", "ip": "190.12.34.56",
         "navegador": "Chrome 131", "sistema": "Windows 10/11", "dispositivo": "Computadora"},
        {"usuario": "Keyla", "inicio": "2026-12-07T14:00:00+00:00", "fin": None,
         "ultima_actividad": "2026-12-07T14:58:00+00:00", "ip": "181.65.1.2",
         "navegador": "Safari 17", "sistema": "iOS 17", "dispositivo": "Celular"},
    ],
    "intentos": [
        {"usuario": "keyla", "exito": False, "es_admin": False, "ip": "45.1.1.1", "creado_en": "2026-12-07T13:59:00+00:00"},
        {"usuario": "Keyla", "exito": True, "es_admin": False, "ip": "181.65.1.2", "creado_en": "2026-12-07T14:00:00+00:00"},
        {"usuario": "root", "exito": False, "es_admin": True, "ip": "45.1.1.1", "creado_en": "2026-12-07T12:00:00+00:00"},
    ],
    "eventos": [
        evento("Keyla", "login", 0),
        evento("Keyla", "pagina", 0, pagina="Dashboard"),
        evento("Keyla", "pagina", 10, pagina="Bases de Datos"),
        evento("Keyla", "prueba_conexion", 11, motor="mongodb", ok=False, error="ServerSelectionTimeoutError"),
        evento("Keyla", "conexion", 12, motor="mongodb", cambio="nueva",
               ficha=resumen_conexion("mongodb", CONFIGS["mongodb"])),
        evento("Keyla", "pagina", 15, pagina="Reglas"),
        evento("Keyla", "regla", 16, tipo="esquema", motor="mongodb",
               configuracion={"tipo": "esquema", "motor_origen": "mongodb", "coleccion_origen": "usuarios",
                              "campo": "(documento)", "schema": {"type": "object", "required": ["email"]}}),
        evento("Keyla", "regla_eliminada", 17, tipo="unicidad", motor="redis",
               configuracion={"tipo": "unicidad", "motor_origen": "redis", "coleccion_origen": "sesiones", "campo": "id"}),
        evento("Keyla", "pagina", 20, pagina="Ejecución"),
        evento("Keyla", "validacion", 21, motor="mongodb", coleccion="usuarios", valido=False,
               mensaje="Falta email", registro={"_id": 1}, duracion_ms=12.5, origen="web"),
        evento("Keyla", "escaneo", 22, anomalias=3, errores=1, registros=120, duracion_ms=2500, origen="cli",
               por_tipo={"esquema": 3}, detalle_errores=["Regla esquema en redis.x: ConnectionError"]),
        evento("Keyla", "exploracion", 23, motor="mongodb", coleccion="usuarios", registros=10),
        evento("Keyla", "reporte_pdf", 24, anomalias=3),
        evento("Keyla", "issue_github", 25, anomalias=3, issue=7),
        evento("Keyla", "logout", 30, duracion_min=30),
    ],
    "reglas": [{"id": "r1", "usuario": "Keyla", "tipo": "esquema", "motor_origen": "mongodb",
                "coleccion_origen": "usuarios", "campo": "(documento)", "schema": {"type": "object"},
                "creado_en": "2026-12-07T14:16:00+00:00"}],
    "violaciones": [{"usuario": "Keyla", "tipo": "esquema", "motores_involucrados": "mongodb",
                     "dato_afectado": {"_id": "U003"}, "detectado_en": "2026-12-07T14:22:00+00:00"}],
    "conexiones": [{"usuario": "Keyla", "motor": "mongodb", "actualizado_en": "2026-12-07T14:12:00+00:00",
                    "ficha": resumen_conexion("mongodb", CONFIGS["mongodb"])},
                   {"usuario": "Keyla", "motor": "github", "actualizado_en": "2026-12-07T14:12:00+00:00",
                    "ficha": resumen_conexion("github", CONFIGS["github"])}],
    "avisos": [],
}


# --------------------------------------------------------------------------- cálculos del panel

def test_resumen_por_usuario():
    filas = {f["Usuario"]: f for f in panel_admin.resumen_usuarios(DATOS, AHORA)}
    keyla = filas["Keyla"]
    assert keyla["Estado"].startswith("🟢") and filas["Adrian"]["Estado"].startswith("⚪")
    assert keyla["Sesiones"] == 2 and keyla["Tiempo de uso"] == "1 h 43 min"  # 45 + 58 minutos
    assert keyla["Última IP"] == "181.65.1.2" and keyla["Navegador"] == "Safari 17"
    assert keyla["Motores conectados"] == "mongodb"  # GitHub es integración, no motor
    assert keyla["Reglas"] == 1 and keyla["Escaneos"] == 1 and keyla["Anomalías actuales"] == 1
    assert keyla["Intentos fallidos"] == 1 and keyla["Errores"] == 2
    assert filas["Adrian"]["Sesiones"] == 0 and filas["Adrian"]["Tiempo de uso"] == "—"


def test_tiempo_por_pagina():
    paginas = {p["Página"]: p for p in panel_admin.tiempo_por_pagina(DATOS["eventos"])}
    assert paginas["Dashboard"]["Minutos"] == 10
    assert paginas["Bases de Datos"]["Minutos"] == 5
    assert paginas["Ejecución"]["Minutos"] == 10  # hasta el cierre de sesión


def test_tiempo_por_pagina_tiene_tope_para_pestanas_olvidadas():
    eventos = [{"accion": "pagina", "detalle": {"pagina": "Monitor"}, "creado_en": "2026-12-07T10:00:00+00:00"},
               {"accion": "pagina", "detalle": {"pagina": "Reglas"}, "creado_en": "2026-12-07T15:00:00+00:00"}]
    assert panel_admin.tiempo_por_pagina(eventos)[0]["Minutos"] == 30


def test_ficha_completa_del_usuario():
    ficha = panel_admin.ficha_usuario(DATOS, "Keyla", AHORA)
    assert set(panel_admin.SECCIONES) <= set(ficha)
    assert ficha["perfil"]["Política de privacidad aceptada"] == "No registrada"
    assert ficha["sesiones"][0]["Estado"] == "Activa" and ficha["sesiones"][1]["Estado"] == "Cerrada por el usuario"
    assert ficha["sesiones"][1]["Duración"] == "45 min"
    assert ficha["cambios_ip"] == [{"Fecha": "2026-12-07 09:00:00", "IP anterior": "190.12.34.56",
                                    "IP nueva": "181.65.1.2", "Navegador": "Safari 17", "Sistema": "iOS 17"}]
    assert len(ficha["conexiones"]) == 2
    assert ficha["reglas"][0]["JSON Schema"] == {"type": "object"}
    assert ficha["reglas_eliminadas"][0]["Origen"] == "redis.sesiones"
    assert ficha["validaciones"][0]["Resultado"] == "❌ Rechazado"
    assert ficha["escaneos"][0]["Registros revisados"] == 120
    assert ficha["anomalias"][0]["Dato afectado"] == {"_id": "U003"}
    assert len(ficha["reportes"]) == 2 and len(ficha["cli"]) == 1
    assert len(ficha["errores"]) == 2 and "ConnectionError" in ficha["errores"][0]["Detalle"]
    assert len(ficha["intentos_fallidos"]) == 1  # el nombre se compara sin mayúsculas
    assert len(ficha["exploraciones"]) == 1
    # Línea de tiempo: eventos + sesiones + intentos fallidos, más recientes primero
    assert len(ficha["linea_tiempo"]) == len(DATOS["eventos"]) + 2 + 1
    fechas = [f["Fecha"] for f in ficha["linea_tiempo"]]
    assert fechas == sorted(fechas, reverse=True)
    assert not any(s in json.dumps(ficha, ensure_ascii=False, default=str) for s in SECRETOS)


def test_describir_evento_cubre_todas_las_acciones():
    for accion in ACCIONES:
        assert panel_admin.describir_evento({"accion": accion, "detalle": {}})
    assert panel_admin.describir_evento(DATOS["eventos"][10]).startswith("Ejecutó un escaneo (CLI): 3 anomalía(s)")


def test_intentos_fallidos_incluye_admin():
    filas = panel_admin.intentos_fallidos(DATOS)
    assert len(filas) == 2 and filas[0]["Cuenta"] == "Usuario" and filas[1]["Cuenta"] == "Administrador"


def test_fecha_local_en_hora_de_peru():
    assert panel_admin.fecha_local("2026-12-07T14:00:00+00:00") == "2026-12-07 09:00:00"
    assert panel_admin.fecha_local(None) == "—"
    assert panel_admin.minutos_a_texto(95) == "1 h 35 min"


def test_cargar_quita_password_hash_y_enmascara_conexiones(monkeypatch):
    from cryptography.fernet import Fernet
    clave = Fernet.generate_key().decode()
    monkeypatch.setenv("ENCRYPTION_KEY", clave)
    cifrado = Fernet(clave.encode()).encrypt(json.dumps(CONFIGS["mongodb"]).encode()).decode()
    tablas = {
        "usuarios_sistema": [{"usuario": "Keyla", "password_hash": "$2b$12$hash", "creado_en": "2026-11-01"}],
        "conexiones_motores": [{"usuario": "Keyla", "motor": "mongodb", "config": {"_cifrado": cifrado}}],
    }
    supabase = MagicMock()

    def tabla(nombre):
        consulta = MagicMock()
        for metodo in ("select", "gte", "order"):
            getattr(consulta, metodo).return_value = consulta
        consulta.range.return_value.execute.return_value.data = tablas.get(nombre, [])
        return consulta
    supabase.table.side_effect = tabla
    with patch.object(panel_admin, "SupabaseClient") as sc, \
            patch("modelo.gestor_conexiones.SupabaseClient") as sc2:
        sc.return_value.get_client.return_value = supabase
        sc2.return_value.get_client.return_value = supabase
        datos = panel_admin.PanelAdmin().cargar(30)
    assert "password_hash" not in datos["usuarios"][0]
    texto = json.dumps(datos, ensure_ascii=False, default=str)
    assert "Sup3rSecreta" not in texto and cifrado not in texto
    assert datos["conexiones"][0]["ficha"]["Host"] == "cluster0.ab•••.mongodb.net"


def test_cargar_sin_tabla_avisa_sin_romper():
    supabase = MagicMock()
    supabase.table.side_effect = RuntimeError("relation sesiones_usuario does not exist")
    with patch.object(panel_admin, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        datos = panel_admin.PanelAdmin().cargar(7)
    assert datos["sesiones"] == [] and datos["avisos"]


# --------------------------------------------------------------------------- exportación

def test_exportar_resumen_y_ficha_a_excel_y_pdf():
    from openpyxl import load_workbook
    resumen = panel_admin.resumen_usuarios(DATOS, AHORA)
    intentos = panel_admin.intentos_fallidos(DATOS)
    ficha = panel_admin.ficha_usuario(DATOS, "Keyla", AHORA)

    libro = load_workbook(io.BytesIO(exportar_admin.excel_resumen(DATOS, resumen, intentos)))
    assert libro.sheetnames == ["Usuarios", "Sesiones", "Intentos fallidos", "Actividad"]
    libro = load_workbook(io.BytesIO(exportar_admin.excel_ficha(ficha, 30)))
    assert libro.sheetnames[0] == "Perfil" and "Línea de tiempo" in libro.sheetnames
    contenido = " ".join(str(c.value) for hoja in libro for fila in hoja.iter_rows() for c in fila)
    assert not any(s in contenido for s in SECRETOS)

    for pdf in (exportar_admin.pdf_resumen(DATOS, resumen, intentos), exportar_admin.pdf_ficha(ficha, 30)):
        assert pdf.startswith(b"%PDF")


# --------------------------------------------------------------------------- acceso del administrador

def test_verificar_admin(monkeypatch):
    monkeypatch.setenv("ADMIN_USUARIO", "Admin")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", administrador.bcrypt.hashpw(b"ClaveSegura2026", administrador.bcrypt.gensalt(4)).decode())
    assert administrador.admin_configurado()
    assert administrador.verificar_admin("admin", "ClaveSegura2026")[0]
    assert not administrador.verificar_admin("admin", "otra")[0]
    assert not administrador.verificar_admin("otro", "ClaveSegura2026")[0]


def test_admin_sin_configurar(monkeypatch):
    monkeypatch.delenv("ADMIN_USUARIO", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD_HASH", raising=False)
    with patch.object(administrador, "obtener_config", return_value=""):
        assert not administrador.admin_configurado()
        assert administrador.verificar_admin("admin", "x") == (False, "El acceso de administrador no está configurado.")


def test_login_registra_intentos_y_no_cuenta_caidas_de_supabase():
    from controlador import controlador_auth as mod
    with patch.object(mod, "Autenticacion") as auth, patch.object(mod, "RegistroSesiones") as sesiones, \
            patch.object(mod, "MetricasUso"):
        ctrl = mod.ControladorAuth()
        auth.return_value.verificar_login.return_value = (False, "Usuario o contraseña incorrectos.", None)
        ctrl.login("keyla", "mala", {"ip": "1.2.3.4"})
        sesiones.return_value.registrar_intento.assert_called_with("keyla", False, {"ip": "1.2.3.4"}, origen="web")
        sesiones.return_value.registrar_intento.reset_mock()
        auth.return_value.verificar_login.return_value = (False, "No se pudo conectar con el servidor de autenticación.", None)
        ctrl.login("keyla", "x")
        sesiones.return_value.registrar_intento.assert_not_called()
        auth.return_value.verificar_login.return_value = (True, "Login exitoso.", "Keyla")
        ctrl.login("keyla", "buena", origen="cli")
        sesiones.return_value.registrar_intento.assert_called_with("Keyla", True, None, origen="cli")


def test_sesiones_se_abren_y_cierran():
    from modelo import sesiones as mod
    supabase = MagicMock()
    supabase.table.return_value.insert.return_value.execute.return_value.data = [{"id": "s1"}]
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        registro = mod.RegistroSesiones()
        assert registro.iniciar("Keyla", {"ip": "1.2.3.4", "navegador": "Chrome 131", "otro": "x"}) == "s1"
        fila = supabase.table.return_value.insert.call_args[0][0]
        assert fila["ip"] == "1.2.3.4" and "otro" not in fila
        registro.cerrar("s1", "logout")
        cambios = supabase.table.return_value.update.call_args[0][0]
        assert cambios["motivo_cierre"] == "logout" and cambios["fin"]


# --------------------------------------------------------------------------- dashboard global

def test_dashboard_global_indicadores_y_series():
    from modelo.dashboard_admin import dashboard_global
    tablero = dashboard_global(DATOS, AHORA)
    kpis = tablero["kpis"]
    assert kpis["Usuarios activos"] == 1 and kpis["Usuarios nuevos"] == 0  # cuentas creadas hace más de 30 días
    assert kpis["Escaneos"] == 1 and kpis["Anomalías detectadas"] == 3
    assert kpis["Accesos correctos"] == "50 %"  # 1 de 2 intentos de usuarios (el de admin no cuenta)
    assert kpis["Duración media de sesión"] == "52 min"
    assert len(tablero["activos_por_dia"]) == 30 and tablero["activos_por_dia"][-1] == {"Fecha": "2026-12-07", "Usuarios activos": 1}
    assert sum(f["Sesiones"] for f in tablero["sesiones_por_dia"]) == 2
    assert tablero["por_hora"][9]["Acciones"] == 11  # eventos de 14:xx UTC = 09:xx en Perú, sin visitas a páginas
    assert {"Navegador": "Chrome 131", "Sesiones": 1} in tablero["navegadores"]
    assert tablero["paginas"][0]["Visitas"] == 1 and tablero["motores"] == [{"Motor": "mongodb", "Usuarios": 1}]
    assert tablero["usuarios_mas_activos"] == [{"Usuario": "Keyla", "Acciones": 11}]


def test_dashboard_global_sin_datos():
    from modelo.dashboard_admin import dashboard_global
    tablero = dashboard_global({"dias": 7, "generado_en": AHORA.isoformat()}, AHORA)
    assert tablero["kpis"]["Accesos correctos"] == "—" and len(tablero["sesiones_por_dia"]) == 7


# --------------------------------------------------------------------------- bitácora del administrador

def test_bitacora_registra_y_describe():
    from modelo import bitacora_admin as mod
    supabase = MagicMock()
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        mod.BitacoraAdmin("admin").registrar("ver_ficha", {"usuario": "Keyla", "dias": 30}, ip="1.2.3.4")
    assert supabase.table.return_value.insert.call_args[0][0] == {
        "administrador": "admin", "accion": "ver_ficha", "detalle": {"usuario": "Keyla", "dias": 30}, "ip": "1.2.3.4"}
    assert mod.describir({"accion": "ver_ficha", "detalle": {"usuario": "Keyla", "dias": 30}}) == \
        "Consultó la ficha de «Keyla» (30 días)"
    assert mod.describir({"accion": "descargar", "detalle": {"dias": 7, "formato": "PDF"}}) == \
        "Descargó el resumen general en PDF (7 días)"
    assert mod.describir({"accion": "cierre_sesion", "detalle": {"duracion_min": 4.5}}) == "Cierre de sesión tras 4.5 min"


def test_bitacora_sin_tabla_no_interrumpe():
    from modelo import bitacora_admin as mod
    supabase = MagicMock()
    supabase.table.side_effect = RuntimeError("relation bitacora_admin does not exist")
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        bitacora = mod.BitacoraAdmin("admin")
        bitacora.registrar("inicio_sesion")
        assert bitacora.obtener() is None


def test_login_admin_correcto_queda_en_la_bitacora():
    from controlador import controlador_auth as mod
    with patch.object(mod, "Autenticacion"), patch.object(mod, "RegistroSesiones"), \
            patch.object(mod, "verificar_admin", return_value=(True, "ok")), patch.object(mod, "BitacoraAdmin") as bitacora:
        mod.ControladorAuth().login_admin("admin", "x", {"ip": "1.2.3.4", "navegador": "Chrome 131"})
    accion, detalle = bitacora.return_value.registrar.call_args[0]
    assert accion == "inicio_sesion" and detalle["navegador"] == "Chrome 131"
    assert bitacora.return_value.registrar.call_args[1] == {"ip": "1.2.3.4"}
