"""Controlador de autenticación."""

from typing import Dict, Optional, Tuple
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo.autenticacion import Autenticacion
from modelo.administrador import es_cuenta_admin, verificar_admin
from modelo.bitacora_admin import BitacoraAdmin
from modelo.bloqueo import bloqueado_hasta, mensaje_bloqueo, politica
from modelo.politica_privacidad import VERSION as VERSION_PRIVACIDAD
from modelo.metricas_uso import MetricasUso
from modelo.sesiones import RegistroSesiones
from modelo.registro_logs import obtener_logger

log = obtener_logger("sesiones")

class ControladorAuth:
    """Registro, inicio de sesión y actividad de usuarios para la vista."""
    def __init__(self):
        self.auth = Autenticacion()
        self.sesiones = RegistroSesiones()

    def registrar(self, usuario: str, password: str, acepta_privacidad: bool = False) -> Tuple[bool, str]:
        """Crea una cuenta si se aceptó la política de privacidad; devuelve ``(exito, mensaje)``."""
        exito, mensaje = self.auth.registrar_usuario(usuario, password, acepta_privacidad)
        if exito:
            MetricasUso((usuario or "").strip()).registrar("registro", {"privacidad": VERSION_PRIVACIDAD})
        return exito, mensaje

    def _bloqueo(self, usuario: str, es_admin: bool):
        """Fin del bloqueo temporal vigente de la cuenta, o ``None``."""
        maximo, minutos = politica(es_admin)
        return bloqueado_hasta(self.sesiones.intentos_recientes(usuario, minutos, es_admin), maximo, minutos)

    def login(self, usuario: str, password: str, cliente: Optional[Dict] = None,
              origen: str = "web") -> Tuple[bool, str, Optional[str]]:
        """Verifica credenciales y guarda el intento; devuelve ``(exito, mensaje, usuario_registrado)``.

        Tras demasiados fallos la cuenta queda bloqueada un tiempo (``modelo.bloqueo``), también en la CLI.
        """
        hasta = self._bloqueo(usuario, es_admin=False)
        if hasta:
            self.sesiones.registrar_intento(usuario, False, cliente, origen=origen, bloqueado=True)
            log.warning("Intento rechazado: cuenta bloqueada temporalmente", extra={"usuario": usuario})
            return False, mensaje_bloqueo(hasta), None
        exito, mensaje, registrado = self.auth.verificar_login(usuario, password)
        # Un fallo de conexión con Supabase no es un intento fallido de la persona
        if exito or "incorrectos" in mensaje:
            self.sesiones.registrar_intento(registrado or usuario, exito, cliente, origen=origen)
        if exito:
            MetricasUso(registrado).registrar("login", {"origen": origen})
        elif "incorrectos" in mensaje:
            hasta = self._bloqueo(usuario, es_admin=False)
            if hasta:
                log.warning("Cuenta bloqueada temporalmente por intentos fallidos", extra={"usuario": usuario})
                mensaje = f"{mensaje} {mensaje_bloqueo(hasta)}"
        return exito, mensaje, registrado

    def login_admin(self, usuario: str, password: str, cliente: Optional[Dict] = None) -> Tuple[bool, str]:
        """Verifica las credenciales del administrador y guarda el intento (bloqueo más estricto)."""
        hasta = self._bloqueo(usuario, es_admin=True)
        if hasta:
            self.sesiones.registrar_intento(usuario, False, cliente, es_admin=True, bloqueado=True)
            return False, mensaje_bloqueo(hasta, es_admin=True)
        exito, mensaje = verificar_admin(usuario, password)
        if exito or "incorrectas" in mensaje:
            self.sesiones.registrar_intento(usuario, exito, cliente, es_admin=True)
        if not exito and "incorrectas" in mensaje:
            hasta = self._bloqueo(usuario, es_admin=True)
            if hasta:
                mensaje = f"{mensaje} {mensaje_bloqueo(hasta, es_admin=True)}"
        if exito:
            cliente = cliente or {}
            BitacoraAdmin().registrar("inicio_sesion", {k: cliente.get(k) for k in ("navegador", "sistema", "dispositivo")},
                                      ip=cliente.get("ip"))
        return exito, mensaje

    def ingresar(self, usuario: str, password: str,
                 cliente: Optional[Dict] = None) -> Tuple[bool, str, Optional[str], bool]:
        """Login único de la web: decide por el nombre si es el administrador o un usuario.

        Devuelve ``(exito, mensaje, usuario_registrado, es_admin)``. Los mensajes de error son los
        mismos para las dos cuentas, así nadie deduce cuál es la del administrador probando nombres.
        """
        if not es_cuenta_admin(usuario):
            exito, mensaje, registrado = self.login(usuario, password, cliente)
            return exito, mensaje, registrado, False
        exito, mensaje = self.login_admin(usuario, password, cliente)
        if not exito:
            mensaje = (mensaje.replace("Credenciales de administrador incorrectas.", "Usuario o contraseña incorrectos.")
                       .replace("Acceso de administrador bloqueado", "Cuenta bloqueada"))
        return exito, mensaje, None, exito

    def iniciar_sesion(self, usuario: str, cliente: Optional[Dict] = None) -> Optional[str]:
        """Abre la sesión web con los datos del cliente; devuelve su id."""
        return self.sesiones.iniciar(usuario, cliente)

    def cerrar_sesion(self, usuario: str, motivo: str = "logout", duracion_min: float = 0,
                      sesion_id: Optional[str] = None) -> None:
        """Registra el cierre (``logout``) o la expiración (``sesion_expirada``) de la sesión."""
        MetricasUso(usuario).registrar(motivo, {"duracion_min": duracion_min})
        self.sesiones.cerrar(sesion_id, motivo)
        log.info("Sesión finalizada (%s) tras %.1f min", motivo, duracion_min, extra={"usuario": usuario})

    def actualizar_actividad(self, usuario: str, sesion_id: Optional[str] = None) -> Optional[bool]:
        """Marca la actividad reciente del usuario y de su sesión; ``False`` si la cuenta ya no existe."""
        existe = self.auth.actualizar_actividad(usuario)
        if existe is not False:
            self.sesiones.marcar_actividad(sesion_id)
        return existe

    def obtener_usuarios_activos(self, minutos: int = 5) -> list:
        """Lista los usuarios activos en los últimos ``minutos``."""
        return self.auth.obtener_usuarios_activos(minutos=minutos)
