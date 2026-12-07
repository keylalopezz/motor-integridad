"""Panel de administrador: actividad de cada usuario, exportación a Excel y PDF y gestión de cuentas."""

import json
import os
import sys

import pandas as pd
import streamlit as st

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from modelo import exportar_admin
from modelo.bitacora_admin import BitacoraAdmin, describir as describir_bitacora
from modelo.alertas import generar_alertas, para_mostrar
from modelo.dashboard_admin import dashboard_global
from modelo.gestion_usuarios import DATOS_EN_CASCADA, GestionUsuarios, nombre_visible
from modelo.registro_logs import registros_recientes
from modelo.salud import resumen_salud
from modelo.panel_admin import SECCIONES, ficha_usuario, fecha_local, intentos_fallidos, resumen_usuarios
from modelo.cliente_web import CABECERAS_IP, candidatas_ip, ip_desde_cabeceras
from vista import cache

if not st.session_state.get("es_admin"):
    st.error("🔒 Esta página es solo para el administrador.")
    st.stop()

# Sección elegida en el menú lateral (la fija vista/app.py según el enlace pulsado)
TITULOS = {"dashboard": "📊 Dashboard global", "usuarios": "👥 Usuarios", "ficha": "🔎 Ficha de usuario",
           "alertas": "🚨 Alertas de seguridad", "intentos": "🔐 Intentos fallidos",
           "salud": "🩺 Salud de la plataforma", "gestion": "⚙️ Gestionar usuarios",
           "bitacora": "📜 Bitácora del administrador"}
seccion = st.session_state.get("admin_seccion", "dashboard")
if seccion not in TITULOS:
    seccion = "dashboard"

st.title("🛡️ Panel de administración")
st.caption("Actividad de los usuarios y gestión de cuentas. Las contraseñas y tokens nunca se muestran; "
           "hosts y usuarios de base de datos aparecen parcialmente. Horas en hora de Perú (UTC-5).")

PERIODOS = {"Últimos 7 días": 7, "Últimos 30 días": 30, "Últimos 90 días": 90, "Último año": 365}
c1, c2 = st.columns([3, 1])
# El periodo se recuerda al cambiar de sección en el menú
guardado = st.session_state.get("admin_periodo", "Últimos 30 días")
periodo = c1.selectbox("Periodo de actividad", list(PERIODOS), index=list(PERIODOS).index(guardado))
st.session_state["admin_periodo"] = periodo
dias = PERIODOS[periodo]
c2.write("")
if c2.button("🔄 Actualizar datos", width="stretch"):
    cache.datos_admin.clear()
    st.session_state.pop("admin_exportes", None)

datos = cache.datos_admin(dias)
for aviso in datos.get("avisos", []):
    st.warning(f"⚠️ {aviso}")
st.caption(f"Datos leídos el {fecha_local(datos.get('generado_en'))}. Se actualizan solos cada minuto.")

resumen = resumen_usuarios(datos)
intentos = intentos_fallidos(datos)
alertas = generar_alertas(datos)
criticas = sum(1 for a in alertas if a["_nivel"] == "critica")
if criticas:
    st.error(f"🚨 Hay {criticas} alerta(s) de seguridad crítica(s) en el periodo. Revísalas en «Alertas de seguridad» del menú lateral.")

m1, m2, m3, m4, m5, m6 = st.columns(6)
m1.metric("Usuarios registrados", len(resumen))
m2.metric("En línea ahora", sum(1 for f in resumen if f["Estado"].startswith("🟢")))
m3.metric("Sesiones en el periodo", len(datos.get("sesiones", [])))
m4.metric("Escaneos en el periodo", sum(f["Escaneos"] for f in resumen))
m5.metric("Intentos fallidos", len(intentos))
m6.metric("Alertas de seguridad", len(alertas))


def tabla(filas, alto="auto"):
    """Muestra filas como tabla; los diccionarios (JSON Schema, dato afectado...) se ven como JSON."""
    if not filas:
        st.caption("Sin registros en el periodo.")
        return
    df = pd.DataFrame(filas).map(lambda v: json.dumps(v, ensure_ascii=False, default=str)
                                 if isinstance(v, (dict, list)) else v)
    st.dataframe(df, width="stretch", hide_index=True, height=alto)


bitacora = BitacoraAdmin()
IP_ADMIN = st.session_state.get("admin_ip")


def exportaciones(clave: str, nombre: str, generar_excel, generar_pdf, detalle: dict) -> None:
    """Genera los archivos solo cuando se piden (el PDF puede tardar) y ofrece su descarga.

    Generar y descargar quedan en la bitácora del administrador con ``detalle`` (qué y de quién).
    """
    preparados = st.session_state.setdefault("admin_exportes", {})
    if clave not in preparados:
        if st.button("📦 Preparar Excel y PDF", key=f"preparar_{clave}"):
            with st.spinner("Generando los archivos..."):
                preparados[clave] = (generar_excel(), generar_pdf())
            bitacora.registrar("preparar_exportacion", detalle, IP_ADMIN)
            st.rerun()
        return
    excel, pdf = preparados[clave]
    b1, b2 = st.columns(2)
    if b1.download_button("📊 Descargar Excel", data=excel, file_name=f"{nombre}.xlsx", mime=exportar_admin.MIME_XLSX,
                          width="stretch", key=f"xlsx_{clave}"):
        bitacora.registrar("descargar", {**detalle, "formato": "Excel"}, IP_ADMIN)
    if b2.download_button("📄 Descargar PDF", data=pdf, file_name=f"{nombre}.pdf", mime=exportar_admin.MIME_PDF,
                          width="stretch", key=f"pdf_{clave}"):
        bitacora.registrar("descargar", {**detalle, "formato": "PDF"}, IP_ADMIN)


ACENTO = "#6366f1"  # color de acento de la aplicación: cada gráfico tiene una sola serie


def grafico(titulo: str, filas, x: str, y: str, tipo: str = "barras", horizontal: bool = False,
            ordenar: bool = True) -> None:
    """Gráfico de una serie con su título; vacío muestra un aviso en lugar de ejes sin datos."""
    st.markdown(f"**{titulo}**")
    if not filas or not any(f[y] for f in filas):
        st.caption("Sin datos en el periodo.")
        return
    df = pd.DataFrame(filas)
    if tipo == "linea":
        st.line_chart(df, x=x, y=y, color=ACENTO, height=260)
    else:
        st.bar_chart(df, x=x, y=y, color=ACENTO, horizontal=horizontal, height=260,
                     sort=f"-{y}" if ordenar else False)


if seccion != "gestion":  # la contraseña temporal no se queda guardada al salir de la sección
    st.session_state.pop("admin_temporal", None)

st.divider()
st.header(TITULOS[seccion])

if seccion == "dashboard":
    tablero = dashboard_global(datos)
    columnas = st.columns(len(tablero["kpis"]))
    for columna, (etiqueta, valor) in zip(columnas, tablero["kpis"].items()):
        columna.metric(etiqueta, valor)

    g1, g2 = st.columns(2)
    with g1:
        grafico("Usuarios activos por día", tablero["activos_por_dia"], "Fecha", "Usuarios activos", "linea")
    with g2:
        grafico("Sesiones por día", tablero["sesiones_por_dia"], "Fecha", "Sesiones", ordenar=False)
    g1, g2 = st.columns(2)
    with g1:
        grafico("Cuentas nuevas por día", tablero["registros_por_dia"], "Fecha", "Cuentas nuevas", ordenar=False)
    with g2:
        grafico("Acciones más usadas", tablero["acciones"], "Acción", "Veces", horizontal=True)
    g1, g2 = st.columns(2)
    with g1:
        grafico("Actividad por hora del día (hora de Perú)", tablero["por_hora"], "Hora", "Acciones", ordenar=False)
    with g2:
        grafico("Actividad por día de la semana", tablero["por_dia_semana"], "Día", "Acciones", ordenar=False)
    g1, g2, g3 = st.columns(3)
    with g1:
        grafico("Navegadores", tablero["navegadores"], "Navegador", "Sesiones", horizontal=True)
    with g2:
        grafico("Sistemas operativos", tablero["sistemas"], "Sistema", "Sesiones", horizontal=True)
    with g3:
        grafico("Dispositivos", tablero["dispositivos"], "Dispositivo", "Sesiones", horizontal=True)
    g1, g2, g3 = st.columns(3)
    with g1:
        grafico("Páginas más visitadas", tablero["paginas"], "Página", "Visitas", horizontal=True)
    with g2:
        grafico("Motores conectados", tablero["motores"], "Motor", "Usuarios", horizontal=True)
    with g3:
        grafico("Usuarios más activos", tablero["usuarios_mas_activos"], "Usuario", "Acciones", horizontal=True)

    with st.expander("📋 Ver los datos de los gráficos en tablas"):
        for clave, filas in tablero.items():
            if clave != "kpis" and filas:
                st.markdown(f"**{clave.replace('_', ' ').capitalize()}**")
                tabla(filas)

elif seccion == "usuarios":
    f1, f2, f3 = st.columns([2, 1, 1])
    buscar = f1.text_input("Buscar usuario, IP, navegador o motor", key="admin_buscar")
    estado = f2.selectbox("Estado", ["Todos", "En línea", "Desconectados"], key="admin_estado")
    solo_alertas = f3.checkbox("Solo con fallos o errores", key="admin_alertas")
    filas = resumen
    if buscar:
        texto = buscar.lower()
        filas = [f for f in filas if any(texto in str(v).lower() for v in f.values())]
    if estado != "Todos":
        filas = [f for f in filas if f["Estado"].startswith("🟢") == (estado == "En línea")]
    if solo_alertas:
        filas = [f for f in filas if f["Intentos fallidos"] or f["Errores"]]
    st.caption(f"{len(filas)} de {len(resumen)} usuarios")
    tabla(filas)

    st.markdown("#### Exportar resumen general")
    exportaciones(f"resumen_{dias}_{datos.get('generado_en')}", f"resumen_usuarios_{dias}d",
                  lambda: exportar_admin.excel_resumen(datos, resumen, intentos),
                  lambda: exportar_admin.pdf_resumen(datos, resumen, intentos), {"dias": dias})

elif seccion == "ficha":
    nombres = [f["Usuario"] for f in resumen]
    if not nombres:
        st.info("Todavía no hay usuarios registrados.")
    else:
        usuario = st.selectbox("Usuario", nombres, key="admin_usuario_ficha")
        ficha = ficha_usuario(datos, usuario)
        # Cada ficha consultada queda en la bitácora (una vez por usuario y periodo seleccionados)
        if st.session_state.get("admin_ficha_registrada") != (usuario, dias):
            st.session_state["admin_ficha_registrada"] = (usuario, dias)
            bitacora.registrar("ver_ficha", {"usuario": usuario, "dias": dias}, IP_ADMIN)
        perfil = ficha["perfil"]

        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Estado", perfil["Estado"])
        p2.metric("Tiempo total de uso", perfil["Tiempo total de uso"])
        p3.metric("Días activos", perfil["Días activos"])
        p4.metric("Sesiones", perfil["Sesiones en el periodo"])
        with st.expander("👤 Perfil completo", expanded=True):
            tabla([{"Dato": k, "Valor": str(v)} for k, v in perfil.items()])

        grupos = {
            "🕑 Sesiones y navegación": ["sesiones", "paginas"],
            "☁️ Conexiones": ["conexiones", "historial_conexiones", "exploraciones"],
            "⚡ Reglas": ["reglas", "reglas_eliminadas"],
            "🚀 Validaciones y escaneos": ["validaciones", "escaneos", "anomalias"],
            "📄 Reportes y CLI": ["reportes", "cli"],
            "🚨 Errores y seguridad": ["errores", "intentos_fallidos", "cambios_ip"],
            "🧭 Línea de tiempo": ["linea_tiempo"],
        }
        for pestaña, claves in zip(st.tabs(list(grupos)), grupos.values()):
            with pestaña:
                for clave in claves:
                    filas = ficha[clave]
                    st.markdown(f"##### {SECCIONES[clave]} ({len(filas)})")
                    if clave == "linea_tiempo" and filas:
                        tipos = sorted({f["Tipo"] for f in filas})
                        elegidos = st.multiselect("Filtrar por tipo", tipos, key="admin_tipos_linea")
                        filtro = st.text_input("Buscar en la descripción", key="admin_buscar_linea")
                        filas = [f for f in filas if (not elegidos or f["Tipo"] in elegidos)
                                 and (not filtro or filtro.lower() in f["Descripción"].lower())]
                    tabla(filas, alto=400 if len(filas) > 12 else "auto")

        st.markdown(f"#### Exportar la ficha de {usuario}")
        exportaciones(f"ficha_{usuario}_{dias}_{datos.get('generado_en')}", f"ficha_{usuario}_{dias}d",
                      lambda: exportar_admin.excel_ficha(ficha, dias),
                      lambda: exportar_admin.pdf_ficha(ficha, dias), {"usuario": usuario, "dias": dias})

elif seccion == "intentos":
    st.caption("Intentos de acceso fallidos de usuarios y del administrador en el periodo (más recientes primero).")
    tabla(intentos, alto=400 if len(intentos) > 12 else "auto")

elif seccion == "bitacora":
    st.caption("Registro de lo que el administrador consultó, exportó y cambió (Ley 29733). Solo lectura: "
               "la aplicación no permite modificarlo ni borrarlo.")
    registros = bitacora.obtener(dias)
    if registros is None:
        st.info("La bitácora se activa al aplicar la migración 005 de Liquibase.")
    else:
        tabla([{"Fecha": fecha_local(r.get("creado_en")), "Administrador": r.get("administrador"),
                "Acción": describir_bitacora(r), "IP": r.get("ip") or "—"} for r in registros],
              alto=400 if len(registros) > 12 else "auto")

elif seccion == "gestion":
    st.caption("Restablece contraseñas olvidadas o elimina cuentas (por ejemplo, duplicadas o a pedido de la persona). "
               "Cada acción queda en la bitácora.")
    if "admin_aviso_gestion" in st.session_state:
        st.success(st.session_state.pop("admin_aviso_gestion"))

    usuarios = datos.get("usuarios", [])
    # Nombres que solo se diferencian en mayúsculas o espacios (cuentas creadas antes de que se impidiera)
    grupos = {}
    for u in usuarios:
        grupos.setdefault((u.get("usuario") or "").strip().lower(), []).append(u)
    parecidos = [g for g in grupos.values() if len(g) > 1]
    if parecidos:
        st.warning("⚠️ Cuentas con nombres casi iguales: " + " · ".join(
            " y ".join(nombre_visible(u.get("usuario")) for u in g) for g in parecidos)
            + ". El símbolo ␣ marca un espacio.")

    if not usuarios:
        st.info("Todavía no hay usuarios registrados.")
    else:
        por_id = {u["id"]: u for u in usuarios if u.get("id") is not None}
        elegido = st.selectbox("Cuenta", list(por_id), key="admin_gestion_usuario",
                               format_func=lambda i: f"{nombre_visible(por_id[i].get('usuario'))} · registrada el "
                                                     f"{fecha_local(por_id[i].get('creado_en'), False)}")
        cuenta = por_id[elegido]
        nombre = cuenta.get("usuario")
        fila = next((f for f in resumen if f["Usuario"] == nombre), {})
        d1, d2, d3, d4 = st.columns(4)
        d1.metric("Último acceso", fila.get("Último acceso", "—"))
        d2.metric("Reglas", fila.get("Reglas", 0))
        d3.metric("Escaneos en el periodo", fila.get("Escaneos", 0))
        d4.metric("Motores conectados", fila.get("Motores conectados", "—") or "—")

        temporal = st.session_state.get("admin_temporal")
        if temporal and temporal[0] != elegido:  # se muestra solo junto a su cuenta, y una sola vez
            st.session_state.pop("admin_temporal")
        elif temporal:
            st.warning(f"🔑 Contraseña temporal de {nombre_visible(nombre)}. Cópiala ahora: no se volverá a mostrar. "
                       "Entrégala por un canal privado y pide a la persona que no la comparta.")
            st.code(temporal[1], language=None)

        g1, g2 = st.columns(2)
        with g1:
            with st.container(border=True):
                st.markdown("##### 🔑 Restablecer contraseña")
                st.caption("Genera una contraseña temporal aleatoria y reemplaza la actual. La anterior deja de funcionar.")
                if st.button("Generar contraseña temporal", key=f"restablecer_{elegido}", width="stretch"):
                    ok, msj, registrado, nueva = GestionUsuarios().restablecer_password(elegido)
                    if ok:
                        bitacora.registrar("restablecer_password", {"usuario": registrado}, IP_ADMIN)
                        st.session_state["admin_temporal"] = (elegido, nueva)
                        st.rerun()
                    else:
                        st.error(f"❌ {msj}")
        with g2:
            with st.container(border=True):
                st.markdown("##### 🗑️ Eliminar cuenta")
                st.caption("Se borran también: " + ", ".join(DATOS_EN_CASCADA)
                           + ". Los intentos de acceso se conservan como historial de seguridad. No se puede deshacer.")
                entiende = st.checkbox(f"Entiendo que se borrará {nombre_visible(nombre)} con todos sus datos.",
                                       key=f"entiende_{elegido}")
                escrito = st.text_input("Escribe ELIMINAR para confirmar", key=f"confirmar_{elegido}")
                listo = entiende and escrito.strip().upper() == "ELIMINAR"
                if st.button("Eliminar cuenta definitivamente", key=f"eliminar_{elegido}", type="primary",
                             width="stretch", disabled=not listo):
                    ok, msj, registrado = GestionUsuarios().eliminar(elegido)
                    if ok:
                        bitacora.registrar("eliminar_usuario", {"usuario": registrado, "datos": {
                            "reglas": fila.get("Reglas", 0), "anomalías": fila.get("Anomalías actuales", 0)}}, IP_ADMIN)
                        cache.datos_admin.clear()
                        st.session_state.pop("admin_exportes", None)
                        st.session_state.pop("admin_temporal", None)
                        st.session_state["admin_aviso_gestion"] = f"✅ {msj}"
                        st.rerun()
                    else:
                        st.error(f"❌ {msj}")

elif seccion == "alertas":
    st.caption("Solo visibles para el administrador. 🔴 Crítica: bloqueos y ataques al acceso de administrador · "
               "🟠 Alta: fuerza bruta o acceso tras varios fallos · 🟡 Media: usuarios inexistentes o cambio rápido de IP.")
    if not alertas:
        st.success("✅ Sin alertas de seguridad en el periodo.")
    else:
        nivel = st.radio("Nivel", ["Todas", "critica", "alta", "media"], horizontal=True, key="admin_nivel_alerta",
                         format_func=lambda n: {"Todas": "Todas", "critica": "🔴 Crítica", "alta": "🟠 Alta",
                                                "media": "🟡 Media"}[n])
        filas = para_mostrar(alertas, None if nivel == "Todas" else nivel)
        tabla(filas, alto=400 if len(filas) > 12 else "auto")

elif seccion == "salud":
    st.caption("Calculado con lo ya registrado (escaneos, pruebas de conexión y diagnósticos): no se conecta a las "
               "bases de datos de los usuarios.")
    salud = resumen_salud(datos, registros_recientes(limite=1000))

    st.markdown("##### Motores: éxito, errores y tiempos")
    tabla(salud["motores"])

    r1, r2 = st.columns(2)
    with r1:
        st.markdown("##### Validación pre-escritura (RNF: menos de 3 s)")
        tabla([{"Indicador": k, "Valor": v} for k, v in salud["rendimiento"]["validacion"].items()])
    with r2:
        st.markdown("##### Escaneo por lotes")
        tabla([{"Indicador": k, "Valor": v} for k, v in salud["rendimiento"]["escaneo"].items()])

    st.markdown("##### Errores y advertencias recientes del log")
    k1, k2 = st.columns(2)
    for columna, (etiqueta, valor) in zip((k1, k2), salud["kpis"].items()):
        columna.metric(etiqueta, valor)
    st.caption("Últimos registros de este servidor desde su último reinicio (Streamlit Cloud reinicia la app al "
               "desplegar o tras un tiempo sin uso). Las URI con credenciales aparecen enmascaradas.")
    tabla(salud["errores_log"], alto=400 if len(salud["errores_log"]) > 12 else "auto")

    with st.expander("🌐 Diagnóstico de IP (tu conexión actual)"):
        st.caption("Sirve para comprobar que la IP que se guarda es la del visitante y no la de un proxy interno "
                   "de Streamlit Cloud (10.x, 172.16.x, 192.168.x). Solo muestra tu propia conexión.")
        try:
            cabeceras = dict(st.context.headers or {})
            directa = st.context.ip_address
        except Exception:
            cabeceras, directa = {}, None
        presentes = {k.lower(): v for k, v in cabeceras.items()}
        tabla([{"Origen": nombre, "Valor": presentes[nombre]} for nombre in CABECERAS_IP if nombre in presentes]
              + [{"Origen": "conexión directa", "Valor": directa or "—"}])
        st.markdown(f"**IP que se guarda:** `{ip_desde_cabeceras(cabeceras, directa) or '—'}` "
                    f"· candidatas: {', '.join(candidatas_ip(cabeceras, directa)) or '—'}")
