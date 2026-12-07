import streamlit as st
import sys
import os
import time

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from controlador.controlador_auth import ControladorAuth
from modelo.administrador import admin_configurado
from modelo import politica_privacidad
from vista.cliente import cliente_actual

st.markdown("<h1 style='text-align: center; color: #f8fafc; font-size: 3rem;'>🛡️ Motor de Integridad Multibase de Datos No SQL</h1>", unsafe_allow_html=True)
st.markdown("<p style='text-align: center; color: #94a3b8; font-size: 1.2rem; margin-bottom: 2rem;'>Tu motor de integridad cloud-native</p>", unsafe_allow_html=True)

controlador = ControladorAuth()


@st.dialog("Política de privacidad", width="large")
def ver_politica():
    """Ventana emergente con la política completa (Ley 29733)."""
    st.markdown(politica_privacidad.texto())
    if st.button("Entendido", type="primary", width="stretch"):
        st.rerun()


if "aviso_sesion" in st.session_state:
    st.warning(st.session_state.pop("aviso_sesion"))

col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    tab1, tab2, tab3 = st.tabs(["🔐 Iniciar Sesión", "✨ Crear Cuenta", "🛡️ Administrador"])

    with tab1:
        st.markdown("### Accede a tu Workspace")
        user_login = st.text_input("Usuario", placeholder="ej. admin_saas")
        pass_login = st.text_input("Contraseña", type="password", placeholder="••••••••")
        submit_login = st.button("Ingresar al panel", width="stretch")
        
        if submit_login:
            if user_login and pass_login:
                cliente = cliente_actual()
                exito, msj, usuario_registrado = controlador.login(user_login, pass_login, cliente)
                if exito:
                    st.session_state["logged_in"] = True
                    st.session_state["usuario"] = usuario_registrado
                    st.session_state["sesion_id"] = controlador.iniciar_sesion(usuario_registrado, cliente)
                    st.session_state["inicio_sesion"] = time.time()
                    st.session_state["ultima_interaccion"] = time.time()
                    st.rerun()
                else:
                    st.error(f"❌ {msj}")
            else:
                st.warning("Completa ambos campos.")
                    
    with tab2:
        st.markdown("### Crea tu cuenta")
        user_reg = st.text_input("Nombre de usuario", help="3 a 30 caracteres: letras, números, guion o guion bajo.")
        pass_reg = st.text_input("Nueva Contraseña", type="password", help="Mínimo 6 caracteres.")
        if st.button("📄 Leer la política de privacidad", key="leer_politica", type="tertiary"):
            ver_politica()
        acepta = st.checkbox("He leído y acepto la política de privacidad y el tratamiento de mis datos "
                             "personales (Ley N.° 29733).", key="acepta_privacidad")
        submit_reg = st.button("Registrarse", width="stretch", disabled=not acepta,
                               help=None if acepta else "Primero acepta la política de privacidad.")

        if submit_reg:
            if user_reg and pass_reg:
                exito, msj = controlador.registrar(user_reg, pass_reg, acepta)
                if exito:
                    st.success("✅ Cuenta creada con éxito. Ahora inicia sesión.")
                else:
                    st.error(f"❌ {msj}")
            else:
                st.warning("Completa ambos campos.")

    with tab3:
        st.markdown("### Acceso de administración")
        st.caption("Solo para el administrador de la plataforma. Los intentos quedan registrados.")
        if not admin_configurado():
            st.info("El acceso de administrador no está configurado en este despliegue.")
        else:
            user_admin = st.text_input("Usuario administrador", key="admin_usuario")
            pass_admin = st.text_input("Contraseña de administrador", type="password", key="admin_password")
            if st.button("Entrar al panel de administración", width="stretch"):
                if user_admin and pass_admin:
                    cliente = cliente_actual()
                    exito, msj = controlador.login_admin(user_admin, pass_admin, cliente)
                    if exito:
                        st.session_state["logged_in"] = True
                        st.session_state["es_admin"] = True
                        st.session_state["admin_ip"] = cliente.get("ip")
                        st.session_state["usuario"] = None
                        st.session_state["inicio_sesion"] = time.time()
                        st.session_state["ultima_interaccion"] = time.time()
                        st.rerun()
                    else:
                        st.error(f"❌ {msj}")
                else:
                    st.warning("Completa ambos campos.")

with col2:
    st.write("")
    if st.button("🔒 Política de privacidad", key="politica_pie", type="tertiary", width="stretch"):
        ver_politica()
