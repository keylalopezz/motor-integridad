import os
import sys
from unittest.mock import MagicMock, patch

import bcrypt

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo import gestion_usuarios as mod
from modelo.bitacora_admin import describir


def gestor(cuentas):
    supabase = MagicMock()
    tabla = supabase.table.return_value
    tabla.select.return_value.eq.return_value.execute.return_value.data = cuentas
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = supabase
        return mod.GestionUsuarios(), tabla


def test_nombre_visible_muestra_espacios_e_invisibles():
    assert mod.nombre_visible("Gordo") == "«Gordo»"
    assert mod.nombre_visible("Gordo ") == "«Gordo␣»"
    assert mod.nombre_visible("Gordо") == "«Gord<U+043E>»"  # «о» cirílica
    assert mod.nombre_visible("Go​rdo") == "«Go<U+200B>rdo»"


def test_password_temporal_aleatoria_y_sin_caracteres_confusos():
    claves = {mod.password_temporal() for _ in range(50)}
    assert len(claves) == 50
    assert all(len(c) == mod.LARGO_TEMPORAL and not set(c) & set("0O1lI") for c in claves)


def test_eliminar_borra_por_id():
    g, tabla = gestor([{"id": 7, "usuario": "Gordo "}])
    ok, msj, nombre = g.eliminar(7)
    assert ok and nombre == "Gordo " and "«Gordo␣»" in msj
    tabla.delete.return_value.eq.assert_called_once_with("id", 7)


def test_eliminar_cuenta_inexistente():
    g, tabla = gestor([])
    assert g.eliminar(7) == (False, "La cuenta ya no existe.", None)
    tabla.delete.assert_not_called()


def test_eliminar_con_error_no_revela_detalles():
    g, tabla = gestor([{"id": 7, "usuario": "Gordo"}])
    tabla.delete.return_value.eq.return_value.execute.side_effect = RuntimeError("password=secreta")
    ok, msj, _ = g.eliminar(7)
    assert not ok and "secreta" not in msj


def test_restablecer_guarda_solo_el_hash():
    g, tabla = gestor([{"id": 3, "usuario": "Keyla"}])
    ok, _, nombre, temporal = g.restablecer_password(3)
    assert ok and nombre == "Keyla"
    cambios = tabla.update.call_args.args[0]
    assert set(cambios) == {"password_hash"} and temporal not in cambios["password_hash"]
    assert bcrypt.checkpw(temporal.encode(), cambios["password_hash"].encode())
    tabla.update.return_value.eq.assert_called_once_with("id", 3)


def test_sin_supabase():
    with patch.object(mod, "SupabaseClient") as sc:
        sc.return_value.get_client.return_value = None
        g = mod.GestionUsuarios()
    assert not g.eliminar(1)[0] and not g.restablecer_password(1)[0]


def test_bitacora_describe_las_acciones_de_gestion():
    assert describir({"accion": "eliminar_usuario", "detalle": {"usuario": "Gordo", "datos": {"reglas": 2, "anomalías": 0}}}) \
        == "Eliminó la cuenta «Gordo» (2 reglas)"
    assert describir({"accion": "restablecer_password", "detalle": {"usuario": "Keyla"}}) \
        == "Restableció la contraseña de «Keyla»"
