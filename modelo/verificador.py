"""Escaneo por lotes (Scan Batch) de los datos existentes en los motores."""

import json
import time
from typing import Any, Callable, Dict, List, Optional
import jsonschema
from .motor_reglas import MotorReglas
from .adaptadores import get_adapter
from .log_auditoria import LogAuditoria
from .registro_logs import obtener_logger

log = obtener_logger("verificador")


def _clave(valor: Any) -> str:
    """Representacion estable de un valor para indexarlo (sirve para listas/dicts y tipos no hashables)."""
    return json.dumps(valor, sort_keys=True, default=str)


def _tiene_valor(registro: Dict, campo: str) -> bool:
    """Cassandra devuelve todas las columnas aunque esten vacias (None): un campo nulo no cuenta como valor."""
    return registro.get(campo) is not None


class VerificadorBatch:
    """Evalúa todas las reglas del usuario y registra las anomalías encontradas."""
    def __init__(self, usuario: str, motor_reglas: Any = None, auditoria: Any = None,
                 fabrica_adaptadores: Optional[Callable[[str, str], Any]] = None):
        """Crea el verificador para ``usuario``; ``errores`` acumula los fallos de conexión.

        ``motor_reglas``, ``auditoria`` y ``fabrica_adaptadores`` permiten ejecutar el escaneo sobre
        otras fuentes (por ejemplo, el conjunto de prueba en memoria de ``motor demo``).
        """
        self.usuario = usuario
        self.motor_reglas = motor_reglas or MotorReglas(usuario)
        self.auditoria = auditoria or LogAuditoria(usuario)
        self._fabrica = fabrica_adaptadores
        self.errores: List[str] = []
        self.duracion_ms: float = 0.0
        # Registros leídos y estadísticas por motor del último escaneo (telemetría y salud de la plataforma)
        self.registros_revisados: int = 0
        self.por_motor: Dict[str, Dict[str, float]] = {}
        self._adaptadores: Dict[str, Any] = {}

    def _estadistica(self, motor: str) -> Dict[str, float]:
        return self.por_motor.setdefault(motor, {"lecturas": 0, "registros": 0, "ms": 0.0, "errores": 0})

    def _leer(self, motor: str, coleccion: str) -> List[Dict]:
        """Lee todos los registros de ``coleccion`` midiendo el tiempo y el volumen por motor."""
        inicio = time.perf_counter()
        registros = self._adaptador(motor).obtener_todos(coleccion)
        estadistica = self._estadistica(motor)
        estadistica["lecturas"] += 1
        estadistica["registros"] += len(registros)
        estadistica["ms"] = round(estadistica["ms"] + (time.perf_counter() - inicio) * 1000, 1)
        self.registros_revisados += len(registros)
        return registros

    def _adaptador(self, motor: str):
        # Reutiliza una conexion por motor durante todo el escaneo
        """Devuelve (y reutiliza) el adaptador de ``motor``."""
        if motor not in self._adaptadores:
            self._adaptadores[motor] = (self._fabrica or get_adapter)(motor, self.usuario)
        return self._adaptadores[motor]

    def _cerrar_adaptadores(self) -> None:
        """Cierra las conexiones abiertas durante el escaneo."""
        for adp in self._adaptadores.values():
            try:
                adp.cerrar()
            except Exception:
                pass
        self._adaptadores = {}

    def ejecutar_verificacion(self) -> List[Dict]:
        """Ejecuta las cuatro clases de reglas, reemplaza las violaciones previas y las devuelve."""
        inicio = time.perf_counter()
        reglas = self.motor_reglas.obtener_reglas()
        violaciones_detectadas = []
        self.errores = []
        self.registros_revisados = 0
        self.por_motor = {}
        log.info("Escaneo iniciado con %d regla(s)", len(reglas), extra={"usuario": self.usuario})
        verificadores = {
            'referencial': self._verificar_referencial,
            'consistencia': self._verificar_consistencia,
            'esquema': self._verificar_esquema,
            'unicidad': self._verificar_unicidad,
        }

        try:
            for regla in reglas:
                verificar = verificadores.get(regla['tipo'])
                if not verificar:
                    continue
                descripcion = f"{regla['tipo']} en {regla.get('motor_origen')}.{regla.get('coleccion_origen')}"
                try:
                    violaciones = verificar(regla)
                except Exception as e:
                    # Si la regla no se pudo evaluar se conservan sus violaciones anteriores
                    self.errores.append(f"Regla {descripcion}: {type(e).__name__}: {e}")
                    self._estadistica(regla.get('motor_origen') or 'desconocido')["errores"] += 1
                    log.error("No se pudo evaluar la regla %s: %s", descripcion, e, extra={"usuario": self.usuario})
                    continue
                self.auditoria.limpiar_regla(regla['id'])
                self.auditoria.registrar_violaciones(violaciones)
                violaciones_detectadas.extend(violaciones)
        finally:
            self._cerrar_adaptadores()
            self.duracion_ms = round((time.perf_counter() - inicio) * 1000, 1)

        log.info("Escaneo terminado: %d anomalía(s), %d error(es), %.0f ms", len(violaciones_detectadas),
                 len(self.errores), self.duracion_ms, extra={"usuario": self.usuario})
        return violaciones_detectadas

    def _violacion(self, regla: Dict, motores: str, dato: Dict) -> Dict:
        """Construye el registro de una violación."""
        return {
            "regla_id": regla['id'],
            "tipo": regla['tipo'],
            "motores_involucrados": motores,
            "dato_afectado": dato
        }

    def _verificar_referencial(self, regla: Dict) -> List[Dict]:
        """Detecta registros cuyo campo de cruce no existe en la colección destino."""
        motor_origen = regla['motor_origen']
        motor_destino = regla['motor_destino']
        campo_origen = regla['campo']
        campo_destino = regla['campo_destino']
        if not (motor_destino and regla.get('coleccion_destino') and campo_destino):
            raise ValueError("La regla referencial necesita motor, coleccion y campo de destino.")

        registros_origen = self._leer(motor_origen, regla['coleccion_origen'])
        registros_destino = self._leer(motor_destino, regla['coleccion_destino'])
        existentes = {_clave(r[campo_destino]) for r in registros_destino if _tiene_valor(r, campo_destino)}

        motores = f"{motor_origen},{motor_destino}"
        return [
            self._violacion(regla, motores, registro)
            for registro in registros_origen
            if _tiene_valor(registro, campo_origen) and _clave(registro[campo_origen]) not in existentes
        ]

    def _verificar_consistencia(self, regla: Dict) -> List[Dict]:
        """Los registros replicados en dos motores (enlazados por campo -> campo_destino) deben coincidir
        en todos los atributos que comparten. Detecta registros ausentes y valores divergentes."""
        motor_origen = regla['motor_origen']
        motor_destino = regla['motor_destino']
        campo_origen = regla['campo']
        campo_destino = regla['campo_destino']
        if not (motor_destino and regla.get('coleccion_destino') and campo_destino):
            raise ValueError("La regla de consistencia necesita motor, coleccion y campo de destino.")

        registros_origen = self._leer(motor_origen, regla['coleccion_origen'])
        registros_destino = self._leer(motor_destino, regla['coleccion_destino'])
        indice_destino = {_clave(r[campo_destino]): r for r in registros_destino if _tiene_valor(r, campo_destino)}

        motores = f"{motor_origen},{motor_destino}"
        ignorar = {'_id', campo_origen, campo_destino}
        violaciones = []
        for registro in registros_origen:
            if not _tiene_valor(registro, campo_origen):
                continue
            valor = registro[campo_origen]
            replica = indice_destino.get(_clave(valor))
            if replica is None:
                violaciones.append(self._violacion(regla, motores, {
                    "_id": registro.get('_id', valor),
                    "motivo": f"Registro ausente en {motor_destino}.{regla['coleccion_destino']}",
                    "origen": registro
                }))
                continue

            diferencias = {
                k: {"origen": registro[k], "destino": replica[k]}
                for k in registro.keys() & replica.keys()
                if k not in ignorar and _clave(registro[k]) != _clave(replica[k])
            }
            if diferencias:
                violaciones.append(self._violacion(regla, motores, {
                    "_id": registro.get('_id', valor),
                    "motivo": "Valores divergentes entre motores",
                    "diferencias": diferencias,
                    "origen": registro,
                    "destino": replica
                }))
        return violaciones

    def _verificar_esquema(self, regla: Dict) -> List[Dict]:
        """Detecta registros que no cumplen el JSON Schema de la regla."""
        motor_origen = regla.get('motor_origen')
        coleccion_origen = regla.get('coleccion_origen')
        schema = regla.get('schema') or {}
        if not motor_origen or not coleccion_origen or not schema:
            return []

        validador = jsonschema.validators.validator_for(schema)(schema)
        violaciones = []
        for registro in self._leer(motor_origen, coleccion_origen):
            errores = [e.message for e in validador.iter_errors(registro)]
            if errores:
                violaciones.append(self._violacion(regla, motor_origen, {**registro, "_errores_esquema": errores}))
        return violaciones

    def _verificar_unicidad(self, regla: Dict) -> List[Dict]:
        """Detecta valores repetidos en el campo de la regla."""
        motor_origen = regla.get('motor_origen')
        coleccion_origen = regla.get('coleccion_origen')
        campo = regla.get('campo')
        if not motor_origen or not coleccion_origen or not campo:
            return []

        valores_vistos: Dict[str, List[Dict]] = {}
        for registro in self._leer(motor_origen, coleccion_origen):
            if _tiene_valor(registro, campo):
                valores_vistos.setdefault(_clave(registro[campo]), []).append(registro)

        return [
            self._violacion(regla, motor_origen, registro)
            for registros in valores_vistos.values() if len(registros) > 1
            for registro in registros[1:]
        ]
