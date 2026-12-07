"""Mantiene activos los servicios de capa gratuita que se suspenden por inactividad.

Lo ejecuta el flujo ``mantener-activo.yml`` cada pocas horas:

1. Supabase: consulta la tabla ``usuarios_sistema`` (los proyectos gratuitos se pausan tras ~7 días).
2. MongoDB Atlas, Upstash Redis y DataStax Astra: ``verificar_salud`` (ping) y además la lectura de un
   registro real, con las conexiones guardadas (cifradas) del usuario ``MOTOR_USUARIO``, o de todos los
   usuarios si no se indica. Astra (plan gratuito) hiberna la base tras 48 h de inactividad y consultar
   solo las tablas del sistema no parece contar como uso: por eso se lee una fila de una tabla real.
   Si Astra está hibernada, se pide su reanudación con la API de DataStax (token ``AstraCS:`` de la
   conexión guardada o ``ASTRA_TOKEN``).
3. Aplicación en Streamlit Community Cloud: la abre con un navegador sin interfaz (Playwright) y, si
   está dormida, pulsa el botón para despertarla.

Escribe ``build/mantener_activo/reporte.md``. Si algún servicio falla, en GitHub Actions abre (o actualiza)
**una sola Issue** con la etiqueta ``servicio-caido`` y la cierra cuando todo vuelve a responder: así llega
un aviso por incidente y no un correo de flujo fallido cada 4 horas. Fuera de Actions (sin
``GITHUB_TOKEN``) termina con código 1 si algún servicio falló.

Variables: SUPABASE_URL, SUPABASE_KEY, ENCRYPTION_KEY, MOTOR_USUARIO (opcional), APP_URL,
ASTRA_TOKEN (opcional), GITHUB_TOKEN y GITHUB_REPOSITORY (los pone Actions).
"""

import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Callable, List, Optional, Tuple

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
SALIDA = os.path.join(RAIZ, "build", "mantener_activo")
APP_URL = os.environ.get("APP_URL", "https://motor-integridad.streamlit.app")
BOTON_DESPERTAR = "get this app back up"
ETIQUETA_ISSUE = "servicio-caido"
TITULO_ISSUE = "⚠️ Servicio caído (Mantener activos los servicios)"
RECORDATORIO_HORAS = 24
_MARCA = "<!-- ultimo-aviso:"

Fila = Tuple[str, str, str, float]  # servicio, estado, detalle, milisegundos


def con_reintentos(funcion: Callable[[], str], intentos: int = 3, espera: float = 20) -> Tuple[bool, str, float]:
    """Ejecuta ``funcion`` hasta ``intentos`` veces; devuelve (correcto, detalle, milisegundos)."""
    ultimo = ""
    for intento in range(1, intentos + 1):
        inicio = time.perf_counter()
        try:
            detalle = funcion()
            return True, detalle, round((time.perf_counter() - inicio) * 1000, 1)
        except Exception as e:  # noqa: BLE001 - se informa cualquier fallo del proveedor
            ultimo = f"{type(e).__name__}: {e}"[:200]
            if intento < intentos:
                time.sleep(espera)
    return False, ultimo, 0.0


def revisar_bases(usuario_objetivo: str) -> List[Fila]:
    """Consulta Supabase y hace ping a cada motor NoSQL configurado."""
    from modelo.supabase_client import SupabaseClient
    from modelo.gestor_conexiones import MOTORES_NOSQL
    filas: List[Fila] = []
    cliente = SupabaseClient().get_client()
    if cliente is None:
        return [("Supabase", "❌ error", "No se pudo crear el cliente (revisa SUPABASE_URL y SUPABASE_KEY)", 0.0)]

    ok, detalle, ms = con_reintentos(
        lambda: f"{len(cliente.table('usuarios_sistema').select('id').limit(1).execute().data)} fila(s) leída(s)")
    filas.append(("Supabase", "✅ activo" if ok else "❌ error", detalle, ms))
    if not ok:
        return filas

    consulta = cliente.table("conexiones_motores").select("usuario, motor")
    if usuario_objetivo:
        consulta = consulta.eq("usuario", usuario_objetivo)
    conexiones = [c for c in consulta.execute().data or [] if c["motor"] in MOTORES_NOSQL]
    if not conexiones:
        filas.append(("Motores NoSQL", "⚠️ sin conexiones", f"No hay conexiones guardadas para {usuario_objetivo or 'ningún usuario'}", 0.0))

    from modelo.adaptadores import get_adapter

    def ping(motor: str, usuario: str) -> str:
        adaptador = get_adapter(motor, usuario)
        try:
            salud = adaptador.verificar_salud()
            return f"{salud.get('estado')} · {salud.get('detalle')} · {actividad_real(adaptador)}"
        finally:
            adaptador.cerrar()

    for c in conexiones:
        ok, detalle, ms = con_reintentos(lambda c=c: ping(c["motor"], c["usuario"]))
        if not ok and c["motor"] == "cassandra":
            detalle = f"{detalle} · {reanudar_astra(c['usuario'])}"
        filas.append((f"{c['motor'].capitalize()} ({c['usuario']})", "✅ activo" if ok else "❌ error", detalle, ms))
    return filas


def actividad_real(adaptador) -> str:
    """Lee un registro de la primera colección o tabla: los proveedores lo cuentan como uso de la base."""
    try:
        recursos = adaptador.listar_recursos()
        if not recursos:
            return "sin colecciones que leer"
        nombre = recursos[0]["nombre"]
        adaptador.obtener_muestra(nombre, 1)
        return f"lectura en «{nombre}»"
    except Exception as e:  # noqa: BLE001 - la lectura es un extra; el ping ya confirmó la conexión
        return f"sin lectura ({type(e).__name__})"


def id_base_astra(bundle_b64: str) -> str:
    """Id de la base de Astra a partir del Secure Connect Bundle (``host`` de ``config.json``)."""
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(bundle_b64))) as bundle:
        host = json.loads(bundle.read("config.json"))["host"]
    return host[:36]  # <uuid>-<region>.db.astra.datastax.com


def reanudar_astra(usuario: str) -> str:
    """Pide a la API de DataStax que reanude la base hibernada del usuario; devuelve el resultado."""
    from modelo.gestor_conexiones import GestorConexiones
    try:
        config = GestorConexiones(usuario).obtener_conexion("cassandra") or {}
        if not config.get("CASSANDRA_BUNDLE_B64"):
            return "no es Astra: no se puede reanudar automáticamente"
        secreto = config.get("CASSANDRA_CLIENT_SECRET") or ""
        token = os.environ.get("ASTRA_TOKEN") or (secreto if secreto.startswith("AstraCS:") else "")
        if not token:
            return "reanudación no intentada: falta un token AstraCS (secreto ASTRA_TOKEN)"
        base = id_base_astra(config["CASSANDRA_BUNDLE_B64"])
        peticion = urllib.request.Request(f"https://api.astra.datastax.com/v2/databases/{base}/resume",
                                          method="POST", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            return f"reanudación solicitada a DataStax (HTTP {respuesta.status}); tarda unos minutos"
    except urllib.error.HTTPError as e:
        motivo = "el token no tiene permiso para reanudar" if e.code in (401, 403) else f"HTTP {e.code}"
        return f"no se pudo reanudar automáticamente ({motivo}): pulsa «Resume» en astra.datastax.com"
    except Exception as e:  # noqa: BLE001
        return f"no se pudo reanudar automáticamente ({type(e).__name__})"


def despertar_app(url: str) -> Fila:
    """Abre la app con Playwright y pulsa «Yes, get this app back up!» si Streamlit la durmió."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return ("Aplicación web", "⚠️ omitido", "Playwright no está instalado", 0.0)
    inicio = time.perf_counter()
    try:
        with sync_playwright() as p:
            navegador = p.chromium.launch()
            pagina = navegador.new_page()
            pagina.goto(url, wait_until="domcontentloaded", timeout=90_000)
            pagina.wait_for_timeout(8_000)
            boton = pagina.get_by_role("button", name=BOTON_DESPERTAR, exact=False)
            if boton.count():
                boton.first.click()
                pagina.wait_for_timeout(60_000)  # la app tarda alrededor de un minuto en arrancar
                estado = "✅ despertada"
                detalle = "Estaba dormida: se pulsó el botón de reactivación"
            else:
                estado, detalle = "✅ activa", "Respondió sin estar dormida"
            if pagina.get_by_role("button", name=BOTON_DESPERTAR, exact=False).count():
                estado, detalle = "❌ error", "Sigue dormida después de pulsar el botón"
            navegador.close()
        return ("Aplicación web", estado, detalle, round((time.perf_counter() - inicio) * 1000, 1))
    except Exception as e:  # noqa: BLE001
        return ("Aplicación web", "❌ error", f"{type(e).__name__}: {e}"[:200], 0.0)


def escribir_reporte(filas: List[Fila]) -> str:
    """Reporte Markdown con el estado de cada servicio."""
    lineas = ["# Mantener activos los servicios", "",
              f"- Fecha: {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC", f"- Aplicación: {APP_URL}", "",
              "| Servicio | Estado | Detalle | ms |", "|---|---|---|---:|"]
    lineas += [f"| {s} | {e} | {d.replace('|', '/')} | {ms} |" for s, e, d, ms in filas]
    return "\n".join(lineas) + "\n"


def _github(metodo: str, ruta: str, datos=None):
    """Llamada a la API de GitHub con el ``GITHUB_TOKEN`` del flujo."""
    peticion = urllib.request.Request(
        f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}{ruta}", method=metodo,
        data=json.dumps(datos).encode("utf-8") if datos is not None else None,
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        return json.loads(respuesta.read() or b"null")


def _ultimo_aviso(cuerpo: str) -> Optional[datetime]:
    """Fecha del último correo enviado, guardada como comentario oculto en el cuerpo de la Issue."""
    if _MARCA not in (cuerpo or ""):
        return None
    texto = cuerpo.split(_MARCA, 1)[1].split("-->", 1)[0].strip()
    try:
        return datetime.fromisoformat(texto)
    except ValueError:
        return None


def avisar_en_issue(fallos: List[str], reporte: str, ahora: Optional[datetime] = None) -> str:
    """Avisa por correo de los servicios caídos con una sola Issue que menciona al dueño del repositorio.

    - Al caer un servicio: se abre la Issue (correo por la mención).
    - Mientras siga caído: se actualiza el cuerpo en cada revisión (editar no envía correos) y, como
      mucho una vez cada ``RECORDATORIO_HORAS``, se comenta un recordatorio (un correo al día).
    - Al recuperarse: se comenta y se cierra (último correo).
    """
    ahora = ahora or datetime.now(timezone.utc)
    dueno = os.environ.get("GITHUB_REPOSITORY_OWNER") or os.environ["GITHUB_REPOSITORY"].split("/")[0]
    abiertas = _github("GET", f"/issues?state=open&labels={ETIQUETA_ISSUE}&per_page=10") or []
    abierta = abiertas[0] if abiertas else None
    ejecucion = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ['GITHUB_REPOSITORY']}"
                 f"/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}")
    caidos = ", ".join(fallos)

    def cuerpo(ultimo_aviso: datetime) -> str:
        return (f"@{dueno} servicios que no responden: **{caidos}**.\n\n"
                "Reactívalos desde el panel del proveedor (Astra DB: botón **Resume**). Esta Issue se actualiza "
                "en cada revisión (cada 4 horas), te recuerda por correo una vez al día mientras siga el problema "
                "y se cierra sola cuando todo vuelve a responder.\n\n"
                f"Última revisión: {ejecucion}\n\n{reporte}\n{_MARCA} {ultimo_aviso.isoformat()} -->")

    if fallos:
        if not abierta:
            nueva = _github("POST", "/issues", {"title": TITULO_ISSUE, "body": cuerpo(ahora), "labels": [ETIQUETA_ISSUE]})
            return f"Issue #{nueva['number']} abierta (aviso por correo a @{dueno})"
        ultimo = _ultimo_aviso(abierta.get("body", "")) or ahora
        if ahora - ultimo >= timedelta(hours=RECORDATORIO_HORAS):
            _github("POST", f"/issues/{abierta['number']}/comments",
                    {"body": f"@{dueno} recordatorio: siguen sin responder **{caidos}** ({ejecucion})."})
            ultimo = ahora
        _github("PATCH", f"/issues/{abierta['number']}", {"body": cuerpo(ultimo)})
        return f"Issue #{abierta['number']} actualizada"
    if abierta:
        _github("POST", f"/issues/{abierta['number']}/comments",
                {"body": f"@{dueno} ✅ todos los servicios vuelven a responder ({ejecucion}). Se cierra la Issue."})
        _github("PATCH", f"/issues/{abierta['number']}", {"state": "closed"})
        return f"Issue #{abierta['number']} cerrada: servicios recuperados"
    return "sin incidencias"


def main() -> int:
    filas: List[Fila] = []
    faltan = [v for v in ("SUPABASE_URL", "SUPABASE_KEY", "ENCRYPTION_KEY") if not os.environ.get(v)]
    if faltan:
        filas.append(("Bases de datos", "⚠️ omitido", f"Faltan los secretos {', '.join(faltan)}", 0.0))
    else:
        filas += revisar_bases(os.environ.get("MOTOR_USUARIO", "").strip())
    if "--sin-app" not in sys.argv:
        filas.append(despertar_app(APP_URL))

    reporte = escribir_reporte(filas)
    os.makedirs(SALIDA, exist_ok=True)
    with open(os.path.join(SALIDA, "reporte.md"), "w", encoding="utf-8") as f:
        f.write(reporte)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(reporte)
    print(reporte)
    fallos = [s for s, e, _, _ in filas if e.startswith("❌")]
    for servicio in fallos:
        print(f"::warning title=Servicio inactivo::{servicio} no respondió; reactívalo desde el panel del proveedor.")
    if os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY"):
        try:
            print(avisar_en_issue(fallos, reporte))
            return 0  # el aviso es la Issue: el flujo no falla (ni envía un correo) en cada revisión
        except Exception as e:  # noqa: BLE001 - si no se puede avisar por Issue, falla como antes
            print(f"::error title=Aviso::No se pudo gestionar la Issue de servicios caídos: {type(e).__name__}: {e}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
