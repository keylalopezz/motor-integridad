"""Credenciales de los motores NoSQL por usuario, cifradas con Fernet (tabla ``conexiones_motores``)."""

import json
from typing import Dict, Optional
from .supabase_client import SupabaseClient, obtener_config
from .registro_logs import obtener_logger

log = obtener_logger("conexiones")

# Motores NoSQL que se validan; las integraciones (GitHub) se guardan en la misma tabla, cifradas.
MOTORES_NOSQL = ("mongodb", "redis", "cassandra")
INTEGRACIONES = ("github",)

# Las credenciales de los motores se guardan cifradas con Fernet si existe
# ENCRYPTION_KEY. Las configuraciones antiguas (en texto plano) se siguen leyendo.
_CAMPO_CIFRADO = "_cifrado"


def _fernet():
    """Devuelve el cifrador Fernet de ``ENCRYPTION_KEY`` o ``None`` si no está configurada."""
    clave = obtener_config("ENCRYPTION_KEY")
    if not clave:
        return None
    from cryptography.fernet import Fernet
    return Fernet(clave.encode("utf-8"))


class GestorConexiones:
    """Guarda, lee y elimina las conexiones de MongoDB, Redis y Cassandra de un usuario."""
    def __init__(self, usuario: str):
        """Crea el gestor para ``usuario``."""
        self.usuario = usuario
        self.supabase = SupabaseClient().get_client()

    def _cifrar(self, config: Dict) -> Dict:
        """Cifra la configuración completa como un token Fernet."""
        f = _fernet()
        if not f:
            return config
        token = f.encrypt(json.dumps(config).encode("utf-8")).decode("utf-8")
        return {_CAMPO_CIFRADO: token}

    def _descifrar(self, config: Optional[Dict]) -> Optional[Dict]:
        """Descifra una configuración guardada (las antiguas en texto plano se devuelven igual)."""
        if not config or _CAMPO_CIFRADO not in config:
            return config
        f = _fernet()
        if not f:
            raise RuntimeError("La conexion esta cifrada pero falta ENCRYPTION_KEY en la configuracion.")
        return json.loads(f.decrypt(config[_CAMPO_CIFRADO].encode("utf-8")))

    def guardar_conexion(self, motor: str, config: Dict) -> Dict:
        """Guarda (upsert) la configuración cifrada de ``motor`` y registra el evento de uso."""
        if not self.supabase:
            return {}
        try:
            existia = bool(self.supabase.table('conexiones_motores').select('motor')
                           .eq('usuario', self.usuario).eq('motor', motor).execute().data)
        except Exception:
            existia = None
        data = {
            "usuario": self.usuario,
            "motor": motor,
            "config": self._cifrar(config)
        }
        # Supabase upsert requires specifying the conflicting columns for composite keys
        response = self.supabase.table('conexiones_motores').upsert(data, on_conflict='usuario,motor').execute()
        from .metricas_uso import MetricasUso
        from .enmascarar import resumen_conexion
        accion = "integracion" if motor in INTEGRACIONES else "conexion"
        # Solo la ficha enmascarada: el historial nunca guarda contraseñas ni tokens
        MetricasUso(self.usuario).registrar(accion, {
            "motor": motor, "cambio": "actualizada" if existia else "nueva" if existia is False else "guardada",
            "ficha": resumen_conexion(motor, config)})
        log.info("Conexión de %s guardada (cifrada)", motor, extra={"usuario": self.usuario})
        return response.data[0] if response.data else {}

    def obtener_conexion(self, motor: str) -> Optional[Dict]:
        """Devuelve la configuración descifrada de ``motor`` o ``None``."""
        if not self.supabase:
            return None
        response = self.supabase.table('conexiones_motores').select('*').eq('usuario', self.usuario).eq('motor', motor).execute()
        if response.data:
            return self._descifrar(response.data[0].get('config'))
        return None

    def motores_configurados(self) -> list:
        """Lista los motores NoSQL con conexión guardada (sin las integraciones como GitHub)."""
        if not self.supabase:
            return []
        response = self.supabase.table('conexiones_motores').select('motor').eq('usuario', self.usuario).execute()
        return [r['motor'] for r in response.data if r['motor'] in MOTORES_NOSQL]

    def eliminar_conexion(self, motor: str) -> None:
        """Elimina la conexión guardada de ``motor``."""
        if self.supabase:
            self.supabase.table('conexiones_motores').delete().eq('usuario', self.usuario).eq('motor', motor).execute()
            from .metricas_uso import MetricasUso
            accion = "integracion_eliminada" if motor in INTEGRACIONES else "conexion_eliminada"
            MetricasUso(self.usuario).registrar(accion, {"motor": motor})
            log.info("Conexión de %s eliminada", motor, extra={"usuario": self.usuario})
