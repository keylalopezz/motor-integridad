import streamlit as st
import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import pandas as pd

from controlador.controlador_auth import ControladorAuth
from modelo.estadisticas_comunidad import estadisticas
from vista import cache

st.title("🌍 Comunidad: Motor de Integridad Multibase de Datos No SQL")
st.markdown("Descubre quiénes están trabajando y protegiendo sus bases de datos en este momento.")

controlador = ControladorAuth()
# Consideramos activos a los que tuvieron actividad en los ultimos 5 minutos
usuarios_activos = controlador.obtener_usuarios_activos(minutos=5)

st.divider()

if not usuarios_activos:
    st.info("No hay otros usuarios conectados en este momento.")
else:
    st.subheader(f"🟢 Usuarios en línea ({len(usuarios_activos)})")
    
    # Mostrar usuarios en forma de tarjetas atractivas
    cols = st.columns(4)
    for idx, user in enumerate(usuarios_activos):
        with cols[idx % 4]:
            with st.container(border=True):
                # Si es el usuario actual, lo destacamos
                is_me = (user == st.session_state.get("usuario"))
                if is_me:
                    st.markdown(f"### 🧑‍💻 {user} (Tú)")
                    st.markdown("🟢 **Activo ahora**")
                else:
                    st.markdown(f"### 👤 {user}")
                    st.markdown("🟢 **Activo ahora**")

# --------------------------------------------------------------------------- estadísticas de la comunidad
st.divider()
st.subheader("📈 Cómo protege la comunidad sus datos")
st.caption("Totales anónimos de todos los workspaces: no se muestra quién hizo qué ni ningún dato de sus bases.")

ACENTO = "#6366f1"
PERIODOS = {"Últimos 7 días": 7, "Últimos 30 días": 30, "Últimos 90 días": 90}
periodo = st.selectbox("Periodo de los escaneos", list(PERIODOS), index=1, key="comunidad_periodo")
try:
    resumen = estadisticas(cache.comunidad(PERIODOS[periodo]))
except Exception as e:
    st.info(f"Las estadísticas de la comunidad no están disponibles ahora ({type(e).__name__}).")
    st.stop()

columnas = st.columns(len(resumen["kpis"]))
for columna, (etiqueta, valor) in zip(columnas, resumen["kpis"].items()):
    columna.metric(etiqueta, valor)


def grafico(titulo, filas, x, y, horizontal=True, ordenar=True):
    """Gráfico de una serie; sin datos muestra un aviso en lugar de ejes vacíos."""
    st.markdown(f"**{titulo}**")
    if not filas or not any(f[y] for f in filas):
        st.caption("Aún no hay datos suficientes.")
        return
    st.bar_chart(pd.DataFrame(filas), x=x, y=y, color=ACENTO, horizontal=horizontal, height=240,
                 sort=f"-{y}" if ordenar else False)


g1, g2, g3 = st.columns(3)
with g1:
    grafico("Motores más conectados", resumen["motores"], "Motor", "Conexiones")
with g2:
    grafico("Tipos de regla más usados", resumen["tipos_regla"], "Tipo de regla", "Reglas")
with g3:
    grafico("Anomalías más frecuentes", resumen["tipos_anomalia"], "Tipo de anomalía", "Anomalías")

g1, g2 = st.columns(2)
with g1:
    grafico("Escaneos por día", resumen["escaneos_por_dia"], "Fecha", "Escaneos", horizontal=False, ordenar=False)
with g2:
    grafico("Anomalías encontradas por día", resumen["anomalias_por_dia"], "Fecha", "Anomalías",
            horizontal=False, ordenar=False)

g1, g2 = st.columns(2)
with g1:
    st.markdown("**Anomalías por motor y tipo**")
    if resumen["anomalias_por_motor"]:
        st.dataframe(pd.DataFrame(resumen["anomalias_por_motor"]), hide_index=True, width="stretch")
    else:
        st.caption("Aún no hay anomalías registradas.")
with g2:
    st.markdown("**Reglas más efectivas** (anomalías detectadas por cada regla)")
    if resumen["efectividad"]:
        st.dataframe(pd.DataFrame(resumen["efectividad"]), hide_index=True, width="stretch")
    else:
        st.caption("Aún no hay reglas en la comunidad.")
