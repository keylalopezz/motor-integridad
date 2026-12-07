"""Indicadores y series del dashboard global del administrador (toda la plataforma).

Funciones puras sobre los datos de ``PanelAdmin.cargar``: devuelven listas de filas que la vista
dibuja como gráficos y ofrece también como tabla.
"""

from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .gestor_conexiones import MOTORES_NOSQL
from .metricas_uso import ACCIONES
from .panel_admin import ZONA_LOCAL, a_fecha, duracion_sesion, minutos_a_texto

_DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def _dia(valor: Any) -> Optional[str]:
    fecha = a_fecha(valor)
    return fecha.astimezone(ZONA_LOCAL).strftime("%Y-%m-%d") if fecha else None


def _serie_diaria(fechas: List[str], dias: int, hasta: datetime, columna: str) -> List[Dict]:
    """Cuenta por día del periodo completo (los días sin actividad aparecen con 0)."""
    conteo = Counter(f for f in fechas if f)
    final = hasta.astimezone(ZONA_LOCAL).date()
    return [{"Fecha": (final - timedelta(days=n)).isoformat(),
             columna: conteo.get((final - timedelta(days=n)).isoformat(), 0)}
            for n in range(dias - 1, -1, -1)]


def _ranking(conteo: Counter, columna: str, etiqueta: str, limite: int = 10) -> List[Dict]:
    return [{etiqueta: k, columna: v} for k, v in conteo.most_common(limite) if k]


def dashboard_global(datos: Dict[str, Any], ahora: Optional[datetime] = None) -> Dict[str, Any]:
    """Indicadores clave y series para los gráficos del dashboard global."""
    ahora = ahora or a_fecha(datos.get("generado_en")) or datetime.now(ZONA_LOCAL)
    dias = int(datos.get("dias") or 30)
    desde = ahora - timedelta(days=dias)
    eventos = datos.get("eventos", [])
    sesiones = datos.get("sesiones", [])
    intentos = datos.get("intentos", [])
    acciones = [e for e in eventos if e.get("accion") != "pagina"]

    nuevos = [u for u in datos.get("usuarios", []) if (a_fecha(u.get("creado_en")) or desde) > desde]
    activos = {e.get("usuario") for e in eventos} | {s.get("usuario") for s in sesiones}
    activos.discard(None)
    duraciones = [d for d in (duracion_sesion(s) for s in sesiones) if d is not None]
    escaneos = [e for e in eventos if e.get("accion") == "escaneo"]
    intentos_usuario = [i for i in intentos if not i.get("es_admin")]
    exitosos = sum(1 for i in intentos_usuario if i.get("exito"))

    activos_por_dia: Dict[str, set] = {}
    for fila, fecha in [(e, e.get("creado_en")) for e in eventos] + [(s, s.get("inicio")) for s in sesiones]:
        dia = _dia(fecha)
        if dia and fila.get("usuario"):
            activos_por_dia.setdefault(dia, set()).add(fila["usuario"])
    serie_activos = _serie_diaria([], dias, ahora, "Usuarios activos")
    for fila in serie_activos:
        fila["Usuarios activos"] = len(activos_por_dia.get(fila["Fecha"], ()))

    horas = Counter()
    semana = Counter()
    for e in acciones:
        fecha = a_fecha(e.get("creado_en"))
        if fecha:
            local = fecha.astimezone(ZONA_LOCAL)
            horas[local.hour] += 1
            semana[local.weekday()] += 1

    def contar(campo: str) -> Counter:
        return Counter(s.get(campo) or "Desconocido" for s in sesiones)

    paginas = Counter((e.get("detalle") or {}).get("pagina") for e in eventos if e.get("accion") == "pagina")
    motores = Counter(c["motor"] for c in datos.get("conexiones", []) if c.get("motor") in MOTORES_NOSQL)
    por_usuario = Counter(e.get("usuario") for e in acciones)

    return {
        "kpis": {
            "Usuarios nuevos": len(nuevos),
            "Usuarios activos": len(activos),
            "Duración media de sesión": minutos_a_texto(sum(duraciones) / len(duraciones)) if duraciones else "—",
            "Escaneos": len(escaneos),
            "Anomalías detectadas": sum(int((e.get("detalle") or {}).get("anomalias") or 0) for e in escaneos),
            "Accesos correctos": f"{round(100 * exitosos / len(intentos_usuario))} %" if intentos_usuario else "—",
        },
        "activos_por_dia": serie_activos,
        "registros_por_dia": _serie_diaria([_dia(u.get("creado_en")) for u in nuevos], dias, ahora, "Cuentas nuevas"),
        "sesiones_por_dia": _serie_diaria([_dia(s.get("inicio")) for s in sesiones], dias, ahora, "Sesiones"),
        "acciones": _ranking(Counter(ACCIONES.get(e.get("accion"), e.get("accion")) for e in acciones),
                             "Veces", "Acción", 20),
        "por_hora": [{"Hora": f"{h:02d}:00", "Acciones": horas.get(h, 0)} for h in range(24)],
        "por_dia_semana": [{"Día": _DIAS_SEMANA[d], "Acciones": semana.get(d, 0)} for d in range(7)],
        "navegadores": _ranking(contar("navegador"), "Sesiones", "Navegador"),
        "sistemas": _ranking(contar("sistema"), "Sesiones", "Sistema"),
        "dispositivos": _ranking(contar("dispositivo"), "Sesiones", "Dispositivo"),
        "paginas": _ranking(paginas, "Visitas", "Página"),
        "motores": _ranking(motores, "Usuarios", "Motor"),
        "usuarios_mas_activos": _ranking(por_usuario, "Acciones", "Usuario"),
    }
