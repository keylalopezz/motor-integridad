import sys
import os
from unittest.mock import MagicMock, patch

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo import autenticacion as mod


def crear_auth(usuarios_existentes=()):
    supabase = MagicMock()
    tabla = supabase.table.return_value
    tabla.select.return_value.ilike.return_value.execute.return_value.data = [{"id": 1}] if usuarios_existentes else []
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        return mod.Autenticacion(), tabla


def test_rechaza_usuario_con_espacios_internos():
    auth, tabla = crear_auth()
    ok, msj = auth.registrar_usuario("ana maria", "secreto1", True)
    assert not ok and "sin espacios" in msj
    tabla.insert.assert_not_called()


def test_rechaza_usuario_corto_y_password_corta():
    auth, _ = crear_auth()
    assert not auth.registrar_usuario("ab", "secreto1", True)[0]
    assert not auth.registrar_usuario("ana", "123", True)[0]


def test_quita_espacios_al_registrar():
    auth, tabla = crear_auth()
    ok, _ = auth.registrar_usuario("  Gordo  ", "secreto1", True)
    assert ok
    assert tabla.insert.call_args[0][0]["usuario"] == "Gordo"


def test_duplicado_sin_distinguir_mayusculas():
    auth, tabla = crear_auth(usuarios_existentes=["gordo"])
    ok, msj = auth.registrar_usuario("GORDO", "secreto1", True)
    assert not ok and "ya existe" in msj
    tabla.select.return_value.ilike.assert_called_with("usuario", "GORDO")
    tabla.insert.assert_not_called()


def test_guion_bajo_se_escapa_en_la_busqueda():
    auth, tabla = crear_auth()
    auth.registrar_usuario("user_1", "secreto1", True)
    tabla.select.return_value.ilike.assert_called_with("usuario", r"user\_1")


def crear_auth_login(filas):
    supabase = MagicMock()
    tabla = supabase.table.return_value
    tabla.select.return_value.ilike.return_value.execute.return_value.data = filas
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        return mod.Autenticacion(), tabla


def _hash(password):
    return mod.bcrypt.hashpw(password.encode(), mod.bcrypt.gensalt(4)).decode()


def test_login_sin_distinguir_mayusculas_devuelve_nombre_registrado():
    auth, tabla = crear_auth_login([{"usuario": "Keyla", "password_hash": _hash("secreto1")}])
    assert auth.verificar_login("keyla", "secreto1") == (True, "Login exitoso.", "Keyla")
    tabla.select.return_value.ilike.assert_called_with("usuario", "keyla")


def test_login_rechaza_password_incorrecta():
    auth, _ = crear_auth_login([{"usuario": "Keyla", "password_hash": _hash("secreto1")}])
    ok, _, usuario = auth.verificar_login("Keyla", "otra")
    assert not ok and usuario is None


def test_login_no_acepta_comodines():
    auth, tabla = crear_auth_login([{"usuario": "Keyla", "password_hash": _hash("secreto1")}])
    assert not auth.verificar_login("%", "secreto1")[0]
    tabla.select.assert_not_called()


# --------------------------------------------------------------------------- política de privacidad (Ley 29733)

def test_registro_exige_aceptar_la_politica_de_privacidad():
    auth, tabla = crear_auth()
    ok, msj = auth.registrar_usuario("Gordo", "secreto1")
    assert not ok and "política de privacidad" in msj
    tabla.insert.assert_not_called()


def test_registro_guarda_fecha_y_version_de_la_aceptacion():
    from modelo.politica_privacidad import VERSION
    auth, tabla = crear_auth()
    assert auth.registrar_usuario("Gordo", "secreto1", True)[0]
    fila = tabla.insert.call_args[0][0]
    assert fila["privacidad_version"] == VERSION and fila["privacidad_aceptada_en"]


def test_registro_sin_migracion_de_privacidad_crea_la_cuenta_igual():
    auth, tabla = crear_auth()
    tabla.insert.return_value.execute.side_effect = [
        RuntimeError("Could not find the 'privacidad_aceptada_en' column of 'usuarios_sistema'"), MagicMock()]
    ok, _ = auth.registrar_usuario("Gordo", "secreto1", True)
    assert ok and "privacidad_version" not in tabla.insert.call_args[0][0]


def test_texto_de_la_politica():
    from modelo import politica_privacidad
    texto = politica_privacidad.texto()
    for fragmento in ("Ley N.° 29733", "ARCO", "administrador", "bcrypt", "flujo transfronterizo", politica_privacidad.VERSION):
        assert fragmento in texto


def test_no_se_puede_registrar_el_nombre_del_administrador():
    auth, tabla = crear_auth()
    for nombre in ("admin", "Administrador", "ROOT"):
        ok, msj = auth.registrar_usuario(nombre, "secreto1", True)
        assert not ok and "no está disponible" in msj
    tabla.insert.assert_not_called()


def test_actualizar_actividad_detecta_cuenta_eliminada():
    auth, tabla = crear_auth()
    tabla.update.return_value.eq.return_value.execute.return_value.data = []
    assert auth.actualizar_actividad("Gordo") is False
    tabla.update.return_value.eq.return_value.execute.return_value.data = [{"id": 1}]
    assert auth.actualizar_actividad("Keyla") is True
    tabla.update.return_value.eq.return_value.execute.side_effect = RuntimeError("caído")
    assert auth.actualizar_actividad("Keyla") is None
