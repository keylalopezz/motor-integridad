"""Bloqueo temporal por intentos fallidos y alertas de seguridad del administrador."""

import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo import alertas as mod_alertas
from modelo.bloqueo import bloqueado_hasta, mensaje_bloqueo, politica

AHORA = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)


def intento(minutos_atras, exito=False, **extra):
    return {"usuario": "keyla", "exito": exito, "creado_en": (AHORA - timedelta(minutes=minutos_atras)).isoformat(), **extra}


def test_politica_por_defecto(monkeypatch):
    for nombre in ("BLOQUEO_INTENTOS", "BLOQUEO_MINUTOS", "ADMIN_BLOQUEO_INTENTOS", "ADMIN_BLOQUEO_MINUTOS"):
        monkeypatch.delenv(nombre, raising=False)
    assert politica() == (5, 15) and politica(es_admin=True) == (3, 30)
    monkeypatch.setenv("BLOQUEO_INTENTOS", "4")
    assert politica()[0] == 4


def test_cinco_fallos_bloquean_quince_minutos():
    intentos = [intento(m) for m in (10, 8, 6, 4, 2)]
    assert bloqueado_hasta(intentos, 5, 15, AHORA) == AHORA + timedelta(minutes=13)
    assert bloqueado_hasta(intentos[:4], 5, 15, AHORA) is None


def test_fallos_antiguos_o_previos_a_un_acceso_no_cuentan():
    assert bloqueado_hasta([intento(m) for m in (40, 30, 20, 3, 2)], 5, 15, AHORA) is None
    con_acceso = [intento(m) for m in (12, 11, 10)] + [intento(9, exito=True)] + [intento(m) for m in (5, 4)]
    assert bloqueado_hasta(con_acceso, 5, 15, AHORA) is None


def test_intentos_durante_el_bloqueo_no_lo_alargan():
    intentos = [intento(m) for m in (14, 13, 12, 11, 10)] + [intento(m, bloqueado=True) for m in (5, 1)]
    assert bloqueado_hasta(intentos, 5, 15, AHORA) == AHORA + timedelta(minutes=5)


def test_mensaje_de_bloqueo():
    assert "en 5 minutos" in mensaje_bloqueo(AHORA + timedelta(minutes=4, seconds=30), AHORA)
    assert "en 1 minuto." in mensaje_bloqueo(AHORA + timedelta(seconds=20), AHORA)


def _controlador(intentos_previos, verificacion=(False, "Usuario o contraseña incorrectos.", None)):
    from controlador import controlador_auth as mod
    parches = [patch.object(mod, "Autenticacion"), patch.object(mod, "RegistroSesiones"),
               patch.object(mod, "MetricasUso"), patch.object(mod, "BitacoraAdmin")]
    auth, sesiones, _, _ = [p.start() for p in parches]
    auth.return_value.verificar_login.return_value = verificacion
    sesiones.return_value.intentos_recientes.return_value = intentos_previos
    return mod.ControladorAuth(), auth, sesiones, parches


def test_login_bloqueado_no_verifica_la_contrasena():
    ahora = datetime.now(timezone.utc)
    previos = [{"usuario": "keyla", "exito": False, "creado_en": (ahora - timedelta(minutes=m)).isoformat()} for m in range(5)]
    ctrl, auth, sesiones, parches = _controlador(previos)
    try:
        exito, mensaje, _ = ctrl.login("keyla", "cualquiera", {"ip": "1.1.1.1"}, origen="cli")
    finally:
        for p in parches:
            p.stop()
    assert not exito and "bloqueada temporalmente" in mensaje
    auth.return_value.verificar_login.assert_not_called()
    sesiones.return_value.registrar_intento.assert_called_once_with("keyla", False, {"ip": "1.1.1.1"},
                                                                   origen="cli", bloqueado=True)


def test_quinto_fallo_avisa_del_bloqueo():
    ahora = datetime.now(timezone.utc)
    previos = [{"usuario": "keyla", "exito": False, "creado_en": (ahora - timedelta(minutes=m)).isoformat()} for m in range(4)]
    ctrl, _, sesiones, parches = _controlador(previos)
    llamadas = iter([previos, previos + [{"usuario": "keyla", "exito": False, "creado_en": ahora.isoformat()}]])
    sesiones.return_value.intentos_recientes.side_effect = lambda *a, **k: next(llamadas)
    try:
        exito, mensaje, _ = ctrl.login("keyla", "mala")
    finally:
        for p in parches:
            p.stop()
    assert not exito and mensaje.startswith("Usuario o contraseña incorrectos.") and "bloqueada" in mensaje


def test_admin_se_bloquea_con_tres_fallos():
    from controlador import controlador_auth as mod
    ahora = datetime.now(timezone.utc)
    previos = [{"usuario": "admin", "exito": False, "es_admin": True,
                "creado_en": (ahora - timedelta(minutes=m)).isoformat()} for m in range(3)]
    ctrl, _, sesiones, parches = _controlador(previos)
    try:
        with patch.object(mod, "verificar_admin") as verificar:
            exito, mensaje = ctrl.login_admin("admin", "x")
    finally:
        for p in parches:
            p.stop()
    assert not exito and mensaje.startswith("Acceso de administrador bloqueado")
    verificar.assert_not_called()
    sesiones.return_value.intentos_recientes.assert_called_with("admin", 30, True)


def test_nombres_con_comodines_no_consultan_otras_cuentas():
    from modelo import sesiones as mod
    supabase = MagicMock()
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        registro = mod.RegistroSesiones()
        assert registro.intentos_recientes("*", 15) == [] and registro.intentos_recientes("a%", 15) == []
        supabase.table.assert_not_called()
        registro.intentos_recientes("user_1", 15)
        supabase.table.return_value.select.return_value.ilike.assert_called_with("usuario", r"user\_1")


# --------------------------------------------------------------------------- alertas

def _intentos_ataque():
    base = AHORA - timedelta(hours=2)
    filas = [{"usuario": "keyla", "exito": False, "ip": "45.1.1.1", "creado_en": (base + timedelta(minutes=m)).isoformat()}
             for m in range(5)]                                                     # bloqueo de keyla
    filas += [{"usuario": "keyla", "exito": True, "ip": "45.1.1.1", "creado_en": (base + timedelta(minutes=20)).isoformat()}]
    filas += [{"usuario": n, "exito": False, "ip": "45.1.1.1", "creado_en": (base + timedelta(minutes=30 + i)).isoformat()}
              for i, n in enumerate(["root", "test", "admin1"])]                     # usuarios inexistentes
    filas += [{"usuario": "jefe", "exito": False, "es_admin": True, "ip": "8.8.8.8", "creado_en": AHORA.isoformat()}]
    filas += [{"usuario": "keyla", "exito": False, "bloqueado": True, "ip": "45.1.1.1",
               "creado_en": (base + timedelta(minutes=6)).isoformat()}]
    return filas


def test_alertas_de_seguridad():
    datos = {"usuarios": [{"usuario": "Keyla"}], "intentos": _intentos_ataque(),
             "sesiones": [{"usuario": "Keyla", "ip": "1.1.1.1", "inicio": "2026-12-07T10:00:00+00:00"},
                          {"usuario": "Keyla", "ip": "2.2.2.2", "inicio": "2026-12-07T10:30:00+00:00"},
                          {"usuario": "Keyla", "ip": "3.3.3.3", "inicio": "2026-12-07T14:30:00+00:00"}]}
    alertas = mod_alertas.generar_alertas(datos)
    titulos = [a["Alerta"] for a in alertas]
    assert "Cuenta «keyla» bloqueada" in titulos
    assert "Intentos fallidos en el acceso de administrador" in titulos
    assert "Posible fuerza bruta desde 45.1.1.1" in titulos
    assert "Intentos durante un bloqueo" in titulos
    assert "Intentos con usuarios que no existen" in titulos
    assert "Acceso de «keyla» tras 5 fallos" in titulos
    assert titulos.count("«Keyla» desde dos IP en menos de 1 hora") == 1   # 10:30 sí, 14:30 no
    niveles = [a["_nivel"] for a in alertas]
    assert niveles == sorted(niveles, key=lambda n: {"critica": 0, "alta": 1, "media": 2}[n])
    assert all("_nivel" not in fila for fila in mod_alertas.para_mostrar(alertas))
    assert len(mod_alertas.para_mostrar(alertas, "media")) == 2


def test_sin_incidentes_no_hay_alertas():
    datos = {"usuarios": [{"usuario": "Keyla"}],
             "intentos": [{"usuario": "Keyla", "exito": True, "ip": "1.1.1.1", "creado_en": AHORA.isoformat()}]}
    assert mod_alertas.generar_alertas(datos) == []


# --------------------------------------------------------------------------- login único y nombres reservados

def test_ingresar_enruta_al_administrador_y_oculta_su_mensaje(monkeypatch):
    from controlador.controlador_auth import ControladorAuth
    from modelo import administrador
    monkeypatch.setattr(administrador, "obtener_config",
                        lambda c: {"ADMIN_USUARIO": "admin", "ADMIN_PASSWORD_HASH": "x"}.get(c))
    import controlador.controlador_auth as ctrl_mod
    with patch.object(ControladorAuth, "__init__", lambda self: None), \
            patch.object(ControladorAuth, "login_admin", return_value=(False, "Credenciales de administrador incorrectas.")) as admin, \
            patch.object(ControladorAuth, "login") as login:
        ctrl = ControladorAuth()
        assert ctrl.ingresar(" ADMIN ", "x") == (False, "Usuario o contraseña incorrectos.", None, False)
        admin.assert_called_once()
        login.assert_not_called()
    with patch.object(ControladorAuth, "__init__", lambda self: None), \
            patch.object(ControladorAuth, "login_admin", return_value=(True, "ok")):
        assert ControladorAuth().ingresar("admin", "x") == (True, "ok", None, True)
    with patch.object(ControladorAuth, "__init__", lambda self: None), \
            patch.object(ControladorAuth, "login_admin") as admin, \
            patch.object(ControladorAuth, "login", return_value=(True, "ok", "Keyla")):
        assert ControladorAuth().ingresar("keyla", "x") == (True, "ok", "Keyla", False)
        admin.assert_not_called()


def test_ingresar_bloqueo_del_admin_usa_el_mensaje_general(monkeypatch):
    from controlador.controlador_auth import ControladorAuth
    from modelo import administrador
    monkeypatch.setattr(administrador, "obtener_config",
                        lambda c: {"ADMIN_USUARIO": "admin", "ADMIN_PASSWORD_HASH": "x"}.get(c))
    aviso = "Acceso de administrador bloqueado temporalmente por demasiados intentos fallidos. Intenta de nuevo en 30 minutos."
    with patch.object(ControladorAuth, "__init__", lambda self: None), \
            patch.object(ControladorAuth, "login_admin", return_value=(False, aviso)):
        mensaje = ControladorAuth().ingresar("admin", "x")[1]
    assert mensaje.startswith("Cuenta bloqueada temporalmente") and "administrador" not in mensaje


def test_sin_admin_configurado_todo_va_al_login_normal(monkeypatch):
    from controlador.controlador_auth import ControladorAuth
    from modelo import administrador
    monkeypatch.setattr(administrador, "obtener_config", lambda c: None)
    with patch.object(ControladorAuth, "__init__", lambda self: None), \
            patch.object(ControladorAuth, "login", return_value=(False, "Usuario o contraseña incorrectos.", None)) as login:
        assert ControladorAuth().ingresar("admin", "x")[3] is False
        login.assert_called_once()


def test_nombres_reservados(monkeypatch):
    from modelo import administrador
    monkeypatch.setattr(administrador, "obtener_config",
                        lambda c: {"ADMIN_USUARIO": "jefe", "ADMIN_PASSWORD_HASH": "x"}.get(c))
    assert administrador.nombre_reservado("Admin") and administrador.nombre_reservado("JEFE")
    assert administrador.nombre_reservado("administrador") and not administrador.nombre_reservado("Keyla")
