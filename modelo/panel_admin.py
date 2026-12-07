"""Datos del panel de administrador: actividad completa de cada usuario (lectura; los cambios están en ``gestion_usuarios``).

``PanelAdmin.cargar`` lee las tablas de Supabase una vez; el resto de funciones son puras (reciben
esos datos y devuelven filas listas para mostrar o exportar), lo que permite probarlas sin red.

Privacidad: las contraseñas de los usuarios (``password_hash``) nunca salen de este módulo y las
conexiones se entregan ya enmascaradas (ver ``modelo.enmascarar``).
"""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from .enmascarar import resumen_conexion
from .gestor_conexiones import INTEGRACIONES, GestorConexiones
from .metricas_uso import ACCIONES
from .registro_logs import obtener_logger
from .supabase_client import SupabaseClient

log = obtener_logger("panel_admin")

# Perú no usa horario de verano: UTC-5 todo el año
ZONA_LOCAL = timezone(timedelta(hours=-5), "PET")
_PAGINA = 1000           # filas por petición (límite de PostgREST en Supabase)
_MAX_FILAS = 50_000      # tope de seguridad por tabla
_MAX_MIN_PAGINA = 30     # una página abierta más tiempo se considera abandonada
EN_LINEA_MIN = 5         # RN13: "en línea" = actividad en los últimos 5 minutos


# --------------------------------------------------------------------------- fechas

def a_fecha(valor: Any) -> Optional[datetime]:
    """Convierte el texto ISO de Supabase en ``datetime`` con zona horaria (UTC si no trae)."""
    if not valor:
        return None
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)
    try:
        fecha = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return None
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)


def fecha_local(valor: Any, con_segundos: bool = True) -> str:
    """Fecha en hora de Perú (``2026-12-07 10:23:45``) o ``—``."""
    fecha = a_fecha(valor)
    if not fecha:
        return "—"
    return fecha.astimezone(ZONA_LOCAL).strftime("%Y-%m-%d %H:%M:%S" if con_segundos else "%Y-%m-%d %H:%M")


def minutos_a_texto(minutos: Optional[float]) -> str:
    """``95`` -> ``1 h 35 min``; ``0.4`` -> ``< 1 min``."""
    if minutos is None:
        return "—"
    if minutos < 1:
        return "< 1 min"
    horas, resto = divmod(int(round(minutos)), 60)
    return f"{horas} h {resto} min" if horas else f"{resto} min"


# --------------------------------------------------------------------------- carga

class PanelAdmin:
    """Lee de Supabase la información que necesita el panel de administrador."""

    def __init__(self):
        self.supabase = SupabaseClient().get_client()
        self.avisos: List[str] = []

    def _leer(self, tabla: str, columnas: str = "*", desde: Optional[str] = None,
              columna_fecha: str = "creado_en", orden: Optional[str] = None) -> List[Dict]:
        """Lee una tabla completa por páginas; si no existe, devuelve ``[]`` y anota un aviso."""
        if not self.supabase:
            return []
        filas: List[Dict] = []
        try:
            while len(filas) < _MAX_FILAS:
                consulta = self.supabase.table(tabla).select(columnas)
                if desde:
                    consulta = consulta.gte(columna_fecha, desde)
                if orden:
                    consulta = consulta.order(orden)
                lote = consulta.range(len(filas), len(filas) + _PAGINA - 1).execute().data or []
                filas.extend(lote)
                if len(lote) < _PAGINA:
                    break
        except Exception as e:
            self.avisos.append(f"No se pudo leer la tabla «{tabla}» ({type(e).__name__}). "
                               "¿Falta aplicar la migración de Liquibase?")
            log.warning("Panel admin: error al leer %s: %s", tabla, type(e).__name__)
        return filas

    def _conexiones(self) -> List[Dict]:
        """Conexiones guardadas de todos los usuarios, descifradas y enmascaradas al instante."""
        filas = self._leer("conexiones_motores", "usuario, motor, config, actualizado_en")
        resultado = []
        for fila in filas:
            try:
                # El secreto descifrado solo existe dentro de esta llamada: sale ya enmascarado
                ficha = resumen_conexion(fila["motor"], GestorConexiones(fila["usuario"])._descifrar(fila.get("config")))
            except Exception as e:  # clave distinta u otro problema: se informa sin datos
                ficha = resumen_conexion(fila["motor"], {})
                ficha["Proveedor"] = f"No se pudo descifrar ({type(e).__name__})"
            resultado.append({"usuario": fila["usuario"], "motor": fila["motor"],
                              "actualizado_en": fila.get("actualizado_en"), "ficha": ficha})
        return resultado

    def cargar(self, dias: int = 30) -> Dict[str, Any]:
        """Lee usuarios, sesiones, intentos, eventos, reglas, anomalías y conexiones.

        ``dias`` limita las tablas de actividad (sesiones, intentos y eventos); usuarios, reglas,
        anomalías y conexiones se leen completas porque describen el estado actual.
        """
        self.avisos = []
        desde = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
        usuarios = [{k: v for k, v in u.items() if k != "password_hash"}
                    for u in self._leer("usuarios_sistema", orden="creado_en")]
        return {
            "dias": dias,
            "generado_en": datetime.now(timezone.utc).isoformat(),
            "usuarios": usuarios,
            "sesiones": self._leer("sesiones_usuario", desde=desde, columna_fecha="inicio", orden="inicio"),
            "intentos": self._leer("intentos_login", desde=desde, orden="creado_en"),
            "eventos": self._leer("eventos_uso", "usuario, accion, detalle, creado_en", desde=desde, orden="creado_en"),
            "reglas": self._leer("reglas", orden="creado_en"),
            "violaciones": self._leer("auditoria_violaciones", orden="detectado_en"),
            "conexiones": self._conexiones(),
            "avisos": list(self.avisos),
        }


# --------------------------------------------------------------------------- cálculos

def _de(filas: Iterable[Dict], usuario: str) -> List[Dict]:
    return [f for f in filas if f.get("usuario") == usuario]


def duracion_sesion(sesion: Dict) -> Optional[float]:
    """Minutos entre el inicio y el cierre (o la última actividad si se cerró el navegador)."""
    inicio = a_fecha(sesion.get("inicio"))
    fin = a_fecha(sesion.get("fin")) or a_fecha(sesion.get("ultima_actividad"))
    if not inicio or not fin:
        return None
    return max((fin - inicio).total_seconds() / 60, 0.0)


def estado_sesion(sesion: Dict, ahora: Optional[datetime] = None) -> str:
    """``Cerrada por el usuario``, ``Expirada``, ``Activa`` o ``Abandonada`` (sin cierre)."""
    motivo = sesion.get("motivo_cierre")
    if motivo == "logout":
        return "Cerrada por el usuario"
    if motivo == "sesion_expirada":
        return "Expirada por inactividad"
    ahora = ahora or datetime.now(timezone.utc)
    ultima = a_fecha(sesion.get("ultima_actividad"))
    if ultima and ahora - ultima <= timedelta(minutes=EN_LINEA_MIN):
        return "Activa"
    return "Sin cierre (navegador cerrado)"


def tiempo_por_pagina(eventos: List[Dict]) -> List[Dict]:
    """Visitas y tiempo en cada página de un usuario.

    El tiempo de una visita va hasta el siguiente cambio de página o cierre de sesión, con un tope
    de ``_MAX_MIN_PAGINA`` minutos (una pestaña olvidada no debe contar horas).
    """
    marcas = sorted((e for e in eventos if e.get("accion") in ("pagina", "logout", "sesion_expirada", "login")),
                    key=lambda e: e.get("creado_en") or "")
    visitas: Dict[str, Dict[str, float]] = defaultdict(lambda: {"visitas": 0, "minutos": 0.0})
    for i, evento in enumerate(marcas):
        if evento.get("accion") != "pagina":
            continue
        pagina = (evento.get("detalle") or {}).get("pagina") or "—"
        visitas[pagina]["visitas"] += 1
        inicio = a_fecha(evento.get("creado_en"))
        siguiente = a_fecha(marcas[i + 1].get("creado_en")) if i + 1 < len(marcas) else None
        if inicio and siguiente:
            visitas[pagina]["minutos"] += min((siguiente - inicio).total_seconds() / 60, _MAX_MIN_PAGINA)
    return sorted(({"Página": p, "Visitas": int(v["visitas"]), "Tiempo total": minutos_a_texto(v["minutos"]),
                    "Minutos": round(v["minutos"], 1)} for p, v in visitas.items()),
                  key=lambda f: -f["Minutos"])


def _detalle(evento: Dict) -> Dict:
    detalle = evento.get("detalle")
    return detalle if isinstance(detalle, dict) else {}


def describir_evento(evento: Dict) -> str:
    """Frase legible de un evento de uso para la línea de tiempo."""
    accion = evento.get("accion", "")
    d = _detalle(evento)
    origen = " (CLI)" if d.get("origen") == "cli" else ""
    motor = d.get("motor", "")
    if accion == "pagina":
        return f"Abrió la página «{d.get('pagina', '—')}»"
    if accion == "login":
        return f"Inició sesión{origen}"
    if accion in ("logout", "sesion_expirada"):
        texto = "Cerró sesión" if accion == "logout" else "Su sesión expiró por inactividad"
        return f"{texto} tras {minutos_a_texto(d.get('duracion_min'))}"
    if accion == "registro":
        return "Creó su cuenta"
    if accion in ("conexion", "integracion"):
        ficha = d.get("ficha") or {}
        cambio = {"nueva": "Registró", "actualizada": "Actualizó"}.get(d.get("cambio"), "Guardó")
        lugar = f" ({ficha.get('Proveedor')}, {ficha.get('Base de datos')})" if ficha else ""
        return f"{cambio} la conexión de {motor}{lugar}"
    if accion in ("conexion_eliminada", "integracion_eliminada"):
        return f"Eliminó la conexión de {motor}"
    if accion == "prueba_conexion":
        resultado = f"correcta ({d.get('latencia_ms')} ms)" if d.get("ok") else f"fallida ({d.get('error', 'error')})"
        return f"Probó la conexión de {motor}: {resultado}"
    if accion == "regla":
        config = d.get("configuracion") if isinstance(d.get("configuracion"), dict) else {}
        return f"Creó una regla de {d.get('tipo')} en {motor}.{config.get('coleccion_origen', '')}".rstrip(".")
    if accion == "regla_eliminada":
        config = d.get("configuracion") if isinstance(d.get("configuracion"), dict) else {}
        return f"Eliminó una regla de {d.get('tipo') or '—'} en {motor or '—'}.{config.get('coleccion_origen', '')}".rstrip(".")
    if accion == "validacion":
        resultado = "válido" if d.get("valido") else "rechazado"
        return f"Simuló una validación en {motor}.{d.get('coleccion', '')}: {resultado}{origen}"
    if accion == "escaneo":
        return (f"Ejecutó un escaneo{origen}: {d.get('anomalias', 0)} anomalía(s), {d.get('errores', 0)} error(es), "
                f"{d.get('registros', '—')} registros en {round((d.get('duracion_ms') or 0) / 1000, 1)} s")
    if accion == "diagnostico":
        return f"Diagnosticó {motor}: {'correcto' if d.get('ok') else 'error ' + str(d.get('error', ''))}"
    if accion == "exploracion":
        return f"Exploró {motor}.{d.get('coleccion', '')} ({d.get('registros', 0)} registros)"
    if accion in ("reporte_pdf", "reporte_excel"):
        return f"Exportó el reporte {'PDF' if accion == 'reporte_pdf' else 'Excel'} ({d.get('anomalias', 0)} anomalías){origen}"
    if accion == "issue_github":
        return f"Creó el Issue #{d.get('issue', '—')} en GitHub ({d.get('anomalias', 0)} anomalías){origen}"
    return ACCIONES.get(accion, accion) + origen


def es_error(evento: Dict) -> bool:
    """Eventos que reflejan un fallo: pruebas o diagnósticos fallidos y escaneos con errores."""
    d = _detalle(evento)
    if evento.get("accion") in ("prueba_conexion", "diagnostico"):
        return d.get("ok") is False
    if evento.get("accion") == "escaneo":
        return bool(d.get("errores"))
    return False


def resumen_usuarios(datos: Dict[str, Any], ahora: Optional[datetime] = None) -> List[Dict]:
    """Una fila por usuario con los indicadores principales (vista general del panel)."""
    ahora = ahora or datetime.now(timezone.utc)
    filas = []
    for u in datos.get("usuarios", []):
        nombre = u.get("usuario")
        sesiones = _de(datos.get("sesiones", []), nombre)
        eventos = _de(datos.get("eventos", []), nombre)
        # Los intentos guardan el nombre tal como se escribió: se compara sin mayúsculas
        intentos = [i for i in datos.get("intentos", []) if (i.get("usuario") or "").lower() == nombre.lower()
                    and not i.get("es_admin")]
        ultima = sesiones[-1] if sesiones else {}
        duraciones = [d for d in (duracion_sesion(s) for s in sesiones) if d is not None]
        dias_activos = {fecha_local(e.get("creado_en"))[:10] for e in eventos} | \
                       {fecha_local(s.get("inicio"))[:10] for s in sesiones}
        dias_activos.discard("—")
        ultimo_acceso = a_fecha(u.get("ultimo_acceso"))
        motores = sorted(c["motor"] for c in datos.get("conexiones", []) if c["usuario"] == nombre
                         and c["motor"] not in INTEGRACIONES)
        acciones = Counter(e.get("accion") for e in eventos)
        filas.append({
            "Usuario": nombre,
            "Estado": "🟢 En línea" if ultimo_acceso and ahora - ultimo_acceso <= timedelta(minutes=EN_LINEA_MIN) else "⚪ Desconectado",
            "Registrado": fecha_local(u.get("creado_en"), False),
            "Último acceso": fecha_local(u.get("ultimo_acceso"), False),
            "Sesiones": len(sesiones),
            "Tiempo de uso": minutos_a_texto(sum(duraciones)) if duraciones else "—",
            "Días activos": len(dias_activos),
            "Última IP": ultima.get("ip") or "—",
            "Navegador": ultima.get("navegador") or "—",
            "Sistema": ultima.get("sistema") or "—",
            "Motores conectados": ", ".join(motores) or "—",
            "Reglas": sum(1 for r in datos.get("reglas", []) if r.get("usuario") == nombre),
            "Escaneos": acciones.get("escaneo", 0),
            "Anomalías actuales": sum(1 for v in datos.get("violaciones", []) if v.get("usuario") == nombre),
            "Intentos fallidos": sum(1 for i in intentos if not i.get("exito")),
            "Errores": sum(1 for e in eventos if es_error(e)),
        })
    return filas


def intentos_fallidos(datos: Dict[str, Any], usuario: Optional[str] = None) -> List[Dict]:
    """Intentos de acceso fallidos (de todos o de ``usuario``), más recientes primero."""
    filas = [i for i in datos.get("intentos", []) if not i.get("exito")
             and (usuario is None or (i.get("usuario") or "").lower() == usuario.lower())]
    return [{"Fecha": fecha_local(i.get("creado_en")), "Usuario escrito": i.get("usuario"),
             "Cuenta": "Administrador" if i.get("es_admin") else "Usuario", "Origen": (i.get("origen") or "web").upper(),
             "IP": i.get("ip") or "—", "Navegador": i.get("navegador") or "—", "Sistema": i.get("sistema") or "—",
             "Rechazado por bloqueo": "Sí" if i.get("bloqueado") else "No"}
            for i in sorted(filas, key=lambda i: i.get("creado_en") or "", reverse=True)]


def cambios_de_ip(sesiones: List[Dict]) -> List[Dict]:
    """Sesiones iniciadas desde una IP distinta a la de la sesión anterior."""
    cambios, anterior = [], None
    for s in sorted(sesiones, key=lambda s: s.get("inicio") or ""):
        ip = s.get("ip")
        if ip and anterior and ip != anterior:
            cambios.append({"Fecha": fecha_local(s.get("inicio")), "IP anterior": anterior, "IP nueva": ip,
                            "Navegador": s.get("navegador") or "—", "Sistema": s.get("sistema") or "—"})
        anterior = ip or anterior
    return cambios


def _fila_regla(regla: Dict) -> Dict:
    return {
        "Creada": fecha_local(regla.get("creado_en")), "Tipo": regla.get("tipo"),
        "Origen": f"{regla.get('motor_origen')}.{regla.get('coleccion_origen')}", "Campo": regla.get("campo"),
        "Destino": (f"{regla.get('motor_destino')}.{regla.get('coleccion_destino')} ({regla.get('campo_destino')})"
                    if regla.get("motor_destino") else "—"),
        "JSON Schema": regla.get("schema") or None,
    }


def ficha_usuario(datos: Dict[str, Any], usuario: str, ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """Toda la actividad de ``usuario``, organizada por secciones (vista y exportación)."""
    ahora = ahora or datetime.now(timezone.utc)
    perfil_db = next((u for u in datos.get("usuarios", []) if u.get("usuario") == usuario), {})
    sesiones = sorted(_de(datos.get("sesiones", []), usuario), key=lambda s: s.get("inicio") or "", reverse=True)
    eventos = sorted(_de(datos.get("eventos", []), usuario), key=lambda e: e.get("creado_en") or "")
    resumen = next((f for f in resumen_usuarios(datos, ahora) if f["Usuario"] == usuario), {})

    def eventos_de(*acciones: str) -> List[Dict]:
        return [e for e in reversed(eventos) if e.get("accion") in acciones]

    perfil = {
        "Usuario": usuario,
        "Estado": resumen.get("Estado", "—"),
        "Cuenta creada": fecha_local(perfil_db.get("creado_en")),
        "Política de privacidad aceptada": (f"{fecha_local(perfil_db.get('privacidad_aceptada_en'))} · versión "
                                            f"{perfil_db.get('privacidad_version') or '—'}")
        if perfil_db.get("privacidad_aceptada_en") else "No registrada",
        "Último acceso": fecha_local(perfil_db.get("ultimo_acceso")),
        "Sesiones en el periodo": resumen.get("Sesiones", 0),
        "Tiempo total de uso": resumen.get("Tiempo de uso", "—"),
        "Días activos": resumen.get("Días activos", 0),
        "Primera actividad en el periodo": fecha_local(eventos[0].get("creado_en")) if eventos else "—",
    }

    filas_sesiones = [{
        "Inicio": fecha_local(s.get("inicio")), "Fin": fecha_local(s.get("fin") or s.get("ultima_actividad")),
        "Duración": minutos_a_texto(duracion_sesion(s)), "Estado": estado_sesion(s, ahora),
        "IP": s.get("ip") or "—", "Navegador": s.get("navegador") or "—", "Sistema": s.get("sistema") or "—",
        "Dispositivo": s.get("dispositivo") or "—", "Idioma": s.get("idioma") or "—",
        "Zona horaria": s.get("zona_horaria") or "—",
    } for s in sesiones]

    conexiones = [{**c["ficha"], "Actualizada": fecha_local(c.get("actualizado_en"))}
                  for c in datos.get("conexiones", []) if c["usuario"] == usuario]
    historial_conexiones = [{
        "Fecha": fecha_local(e.get("creado_en")), "Acción": describir_evento(e),
        **{k: v for k, v in (_detalle(e).get("ficha") or {}).items() if k != "Motor"},
    } for e in eventos_de("conexion", "integracion", "conexion_eliminada", "integracion_eliminada", "prueba_conexion")]

    reglas = [_fila_regla(r) for r in datos.get("reglas", []) if r.get("usuario") == usuario]
    reglas_eliminadas = [{"Eliminada": fecha_local(e.get("creado_en")), **_fila_regla(_detalle(e).get("configuracion")
                          if isinstance(_detalle(e).get("configuracion"), dict) else {})}
                         for e in eventos_de("regla_eliminada")]
    for fila in reglas_eliminadas:
        fila.pop("Creada", None)

    validaciones = [{
        "Fecha": fecha_local(e.get("creado_en")), "Motor": _detalle(e).get("motor"),
        "Colección": _detalle(e).get("coleccion"), "Resultado": "✅ Válido" if _detalle(e).get("valido") else "❌ Rechazado",
        "Mensaje": _detalle(e).get("mensaje") or "—", "Duración (ms)": _detalle(e).get("duracion_ms"),
        "Origen": (_detalle(e).get("origen") or "web").upper(), "Registro probado": _detalle(e).get("registro"),
    } for e in eventos_de("validacion")]

    escaneos = [{
        "Fecha": fecha_local(e.get("creado_en")), "Origen": (_detalle(e).get("origen") or "web").upper(),
        "Duración (s)": round((_detalle(e).get("duracion_ms") or 0) / 1000, 2),
        "Registros revisados": _detalle(e).get("registros", "—"), "Anomalías": _detalle(e).get("anomalias", 0),
        "Reglas con error": _detalle(e).get("errores", 0),
        "Por tipo": ", ".join(f"{k}: {v}" for k, v in (_detalle(e).get("por_tipo") or {}).items()) or "—",
    } for e in eventos_de("escaneo")]

    anomalias = [{
        "Detectada": fecha_local(v.get("detectado_en")), "Tipo": v.get("tipo"),
        "Motores": v.get("motores_involucrados"), "Dato afectado": v.get("dato_afectado"),
    } for v in sorted((v for v in datos.get("violaciones", []) if v.get("usuario") == usuario),
                      key=lambda v: v.get("detectado_en") or "", reverse=True)]

    exploraciones = [{"Fecha": fecha_local(e.get("creado_en")), "Acción": describir_evento(e)}
                     for e in eventos_de("diagnostico", "exploracion")]
    reportes = [{"Fecha": fecha_local(e.get("creado_en")), "Acción": describir_evento(e),
                 "Origen": (_detalle(e).get("origen") or "web").upper()}
                for e in eventos_de("reporte_pdf", "reporte_excel", "issue_github")]
    cli = [{"Fecha": fecha_local(e.get("creado_en")), "Acción": describir_evento(e)}
           for e in reversed(eventos) if _detalle(e).get("origen") == "cli"]
    errores = [{"Fecha": fecha_local(e.get("creado_en")), "Acción": describir_evento(e),
                "Detalle": "; ".join(_detalle(e).get("detalle_errores") or []) or _detalle(e).get("error") or "—"}
               for e in reversed(eventos) if es_error(e)]

    linea = [{"Fecha": fecha_local(e.get("creado_en")), "_orden": e.get("creado_en") or "",
              "Tipo": ACCIONES.get(e.get("accion"), e.get("accion")), "Descripción": describir_evento(e)}
             for e in eventos]
    linea += [{"Fecha": fecha_local(s.get("inicio")), "_orden": s.get("inicio") or "", "Tipo": "Sesión",
               "Descripción": f"Sesión desde {s.get('ip') or 'IP desconocida'} · {s.get('navegador') or '—'} · "
                              f"{s.get('sistema') or '—'} · {s.get('dispositivo') or '—'}"} for s in sesiones]
    linea += [{"Fecha": fecha_local(i.get("creado_en")), "_orden": i.get("creado_en") or "", "Tipo": "Seguridad",
               "Descripción": f"Intento de acceso fallido desde {i.get('ip') or 'IP desconocida'}"}
              for i in datos.get("intentos", []) if not i.get("exito")
              and (i.get("usuario") or "").lower() == usuario.lower()]
    linea.sort(key=lambda f: f.pop("_orden"), reverse=True)

    return {
        "usuario": usuario,
        "perfil": perfil,
        "sesiones": filas_sesiones,
        "paginas": tiempo_por_pagina(eventos),
        "conexiones": conexiones,
        "historial_conexiones": historial_conexiones,
        "exploraciones": exploraciones,
        "reglas": reglas,
        "reglas_eliminadas": reglas_eliminadas,
        "validaciones": validaciones,
        "escaneos": escaneos,
        "anomalias": anomalias,
        "reportes": reportes,
        "cli": cli,
        "errores": errores,
        "intentos_fallidos": intentos_fallidos(datos, usuario),
        "cambios_ip": cambios_de_ip(_de(datos.get("sesiones", []), usuario)),
        "linea_tiempo": linea,
    }


# Títulos de las secciones de la ficha (vista y exportación), en orden
SECCIONES = {
    "sesiones": "Sesiones",
    "paginas": "Páginas visitadas",
    "conexiones": "Conexiones actuales",
    "historial_conexiones": "Historial de conexiones",
    "exploraciones": "Diagnósticos y colecciones exploradas",
    "reglas": "Reglas activas",
    "reglas_eliminadas": "Reglas eliminadas",
    "validaciones": "Validaciones simuladas",
    "escaneos": "Escaneos",
    "anomalias": "Anomalías actuales",
    "reportes": "Reportes e Issues",
    "cli": "Uso del CLI",
    "errores": "Errores",
    "intentos_fallidos": "Intentos de acceso fallidos",
    "cambios_ip": "Cambios de IP",
    "linea_tiempo": "Línea de tiempo",
}
