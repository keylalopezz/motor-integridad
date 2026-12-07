"""Exportación del panel de administrador a Excel (.xlsx) y PDF.

- Resumen general: indicadores por usuario, sesiones, intentos fallidos y eventos del periodo.
- Ficha de usuario: perfil y cada sección de su actividad.

Los datos llegan ya enmascarados desde ``modelo.panel_admin``: aquí solo se les da formato.
"""

import io
import json
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .panel_admin import SECCIONES, describir_evento, fecha_local

MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME_PDF = "application/pdf"

_COLOR = "4F46E5"
_TITULO = Font(bold=True, size=14, color=_COLOR)
_CABECERA = Font(bold=True, color="FFFFFF")
_RELLENO = PatternFill("solid", fgColor=_COLOR)
_AJUSTE = Alignment(wrap_text=True, vertical="top")
_ANCHO_MAX = 60


def _texto(valor: Any) -> str:
    """Valor de celda legible: los diccionarios y listas se muestran como JSON compacto."""
    if valor is None:
        return "—"
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False, default=str)
    return str(valor)


def _celda(valor: Any) -> Any:
    return valor if isinstance(valor, (int, float)) and not isinstance(valor, bool) else _texto(valor)


def _hoja(libro: Workbook, titulo: str, filas: List[Dict], encabezado: Optional[str] = None) -> None:
    """Añade una hoja con una tabla (o un aviso si está vacía)."""
    hoja = libro.create_sheet(titulo[:31])
    inicio = 1
    if encabezado:
        hoja.cell(row=1, column=1, value=encabezado).font = _TITULO
        inicio = 3
    if not filas:
        hoja.cell(row=inicio, column=1, value="Sin registros en el periodo.")
        return
    columnas = list(dict.fromkeys(k for f in filas for k in f))
    for c, nombre in enumerate(columnas, start=1):
        celda = hoja.cell(row=inicio, column=c, value=nombre)
        celda.font, celda.fill = _CABECERA, _RELLENO
    for r, fila in enumerate(filas, start=inicio + 1):
        for c, nombre in enumerate(columnas, start=1):
            hoja.cell(row=r, column=c, value=_celda(fila.get(nombre))).alignment = _AJUSTE
    for c, nombre in enumerate(columnas, start=1):
        largo = max([len(nombre)] + [len(_texto(f.get(nombre))) for f in filas[:200]])
        hoja.column_dimensions[get_column_letter(c)].width = min(max(largo + 2, 10), _ANCHO_MAX)
    hoja.freeze_panes = hoja.cell(row=inicio + 1, column=1)


def _a_bytes(libro: Workbook) -> bytes:
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def _filas_sesiones(datos: Dict[str, Any]) -> List[Dict]:
    from .panel_admin import duracion_sesion, estado_sesion, minutos_a_texto
    return [{"Usuario": s.get("usuario"), "Inicio": fecha_local(s.get("inicio")),
             "Fin": fecha_local(s.get("fin") or s.get("ultima_actividad")),
             "Duración": minutos_a_texto(duracion_sesion(s)), "Estado": estado_sesion(s),
             "IP": s.get("ip"), "Navegador": s.get("navegador"), "Sistema": s.get("sistema"),
             "Dispositivo": s.get("dispositivo"), "Idioma": s.get("idioma"), "Zona horaria": s.get("zona_horaria")}
            for s in sorted(datos.get("sesiones", []), key=lambda s: s.get("inicio") or "", reverse=True)]


def _filas_eventos(datos: Dict[str, Any]) -> List[Dict]:
    return [{"Fecha": fecha_local(e.get("creado_en")), "Usuario": e.get("usuario"), "Descripción": describir_evento(e)}
            for e in sorted(datos.get("eventos", []), key=lambda e: e.get("creado_en") or "", reverse=True)]


def excel_resumen(datos: Dict[str, Any], resumen: List[Dict], intentos: List[Dict]) -> bytes:
    """Libro con el resumen general de la plataforma."""
    libro = Workbook()
    libro.remove(libro.active)
    titulo = f"Resumen de usuarios · últimos {datos.get('dias')} días · generado {fecha_local(datos.get('generado_en'))}"
    _hoja(libro, "Usuarios", resumen, titulo)
    _hoja(libro, "Sesiones", _filas_sesiones(datos))
    _hoja(libro, "Intentos fallidos", intentos)
    _hoja(libro, "Actividad", _filas_eventos(datos))
    return _a_bytes(libro)


def excel_ficha(ficha: Dict[str, Any], dias: int) -> bytes:
    """Libro con la ficha completa de un usuario (una hoja por sección)."""
    libro = Workbook()
    libro.remove(libro.active)
    _hoja(libro, "Perfil", [{"Dato": k, "Valor": v} for k, v in ficha["perfil"].items()],
          f"Ficha de {ficha['usuario']} · últimos {dias} días")
    for clave, titulo in SECCIONES.items():
        _hoja(libro, titulo, ficha.get(clave) or [])
    return _a_bytes(libro)


# --------------------------------------------------------------------------- PDF

def _latin(texto: Any) -> str:
    """Las fuentes estándar de PDF solo admiten latin-1: se sustituyen los símbolos del panel."""
    texto = _texto(texto).replace("•", "*").replace("—", "-").replace("…", "...").replace("«", '"').replace("»", '"')
    for simbolo in ("🟢 ", "⚪ ", "✅ ", "❌ "):
        texto = texto.replace(simbolo, "")
    return texto.encode("latin-1", "replace").decode("latin-1")


class _PDF:
    """Documento apaisado con título, subtítulos y tablas que se ajustan al ancho."""

    def __init__(self, titulo: str, subtitulo: str):
        from fpdf import FPDF
        self.pdf = FPDF(orientation="L", format="A4")
        self.pdf.set_auto_page_break(True, margin=12)
        self.pdf.add_page()
        self.pdf.set_font("helvetica", "B", 16)
        self.pdf.set_text_color(79, 70, 229)
        self.pdf.cell(0, 10, _latin(titulo), new_x="LMARGIN", new_y="NEXT")
        self.pdf.set_font("helvetica", size=9)
        self.pdf.set_text_color(100, 116, 139)
        self.pdf.cell(0, 6, _latin(subtitulo), new_x="LMARGIN", new_y="NEXT")
        self.pdf.set_text_color(0, 0, 0)
        self.pdf.ln(3)

    def seccion(self, titulo: str) -> None:
        self.pdf.ln(2)
        self.pdf.set_font("helvetica", "B", 12)
        self.pdf.set_text_color(79, 70, 229)
        self.pdf.cell(0, 8, _latin(titulo), new_x="LMARGIN", new_y="NEXT")
        self.pdf.set_text_color(0, 0, 0)

    def tabla(self, filas: List[Dict], columnas: Optional[List[str]] = None, limite: int = 200) -> None:
        if not filas:
            self.pdf.set_font("helvetica", "I", 9)
            self.pdf.cell(0, 6, "Sin registros en el periodo.", new_x="LMARGIN", new_y="NEXT")
            return
        columnas = columnas or list(dict.fromkeys(k for f in filas for k in f))
        self.pdf.set_font("helvetica", size=7)
        from fpdf.fonts import FontFace
        cabecera_estilo = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=(79, 70, 229))
        with self.pdf.table(text_align="LEFT", line_height=4, first_row_as_headings=True,
                            headings_style=cabecera_estilo) as tabla:
            cabecera = tabla.row()
            for c in columnas:
                cabecera.cell(_latin(c))
            for fila in filas[:limite]:
                r = tabla.row()
                for c in columnas:
                    valor = _latin(fila.get(c))
                    r.cell(valor if len(valor) <= 300 else valor[:300] + "...")
        if len(filas) > limite:
            self.pdf.set_font("helvetica", "I", 8)
            self.pdf.cell(0, 6, f"... y {len(filas) - limite} filas más (ver la exportación a Excel).",
                          new_x="LMARGIN", new_y="NEXT")

    def pares(self, datos: Dict[str, Any]) -> None:
        self.tabla([{"Dato": k, "Valor": v} for k, v in datos.items()])

    def bytes(self) -> bytes:
        return bytes(self.pdf.output())


_COLUMNAS_RESUMEN_PDF = ["Usuario", "Estado", "Registrado", "Último acceso", "Sesiones", "Tiempo de uso",
                         "Días activos", "Última IP", "Navegador", "Sistema", "Motores conectados", "Reglas",
                         "Escaneos", "Anomalías actuales", "Intentos fallidos"]


def pdf_resumen(datos: Dict[str, Any], resumen: List[Dict], intentos: List[Dict]) -> bytes:
    """PDF con el resumen general: usuarios e intentos fallidos."""
    doc = _PDF("Motor de Integridad - Resumen de usuarios",
               f"Últimos {datos.get('dias')} días · generado {fecha_local(datos.get('generado_en'))} (hora de Perú) · "
               f"{len(resumen)} usuarios · documento confidencial")
    doc.seccion("Usuarios")
    doc.tabla(resumen, _COLUMNAS_RESUMEN_PDF)
    doc.seccion("Intentos de acceso fallidos")
    doc.tabla(intentos, limite=100)
    return doc.bytes()


# Columnas más útiles por sección para que la tabla quepa en la página
_COLUMNAS_FICHA_PDF = {
    "sesiones": ["Inicio", "Fin", "Duración", "Estado", "IP", "Navegador", "Sistema", "Dispositivo", "Idioma"],
    "validaciones": ["Fecha", "Motor", "Colección", "Resultado", "Mensaje", "Origen"],
    "anomalias": ["Detectada", "Tipo", "Motores", "Dato afectado"],
    "reglas": ["Creada", "Tipo", "Origen", "Campo", "Destino", "JSON Schema"],
}


def pdf_ficha(ficha: Dict[str, Any], dias: int) -> bytes:
    """PDF con la ficha completa de un usuario."""
    doc = _PDF(f"Ficha de usuario: {ficha['usuario']}",
               f"Actividad de los últimos {dias} días · hora de Perú · documento confidencial "
               "(contraseñas y tokens nunca se muestran)")
    doc.seccion("Perfil")
    doc.pares(ficha["perfil"])
    for clave, titulo in SECCIONES.items():
        doc.seccion(titulo)
        doc.tabla(ficha.get(clave) or [], _COLUMNAS_FICHA_PDF.get(clave), limite=150)
    return doc.bytes()
