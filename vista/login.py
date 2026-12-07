import streamlit as st
import sys
import os
import time

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from controlador.controlador_auth import ControladorAuth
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


def cambiar_a(vista: str) -> None:
    st.session_state["vista_acceso"] = vista


def entrar(cliente: dict, exito_admin: bool, usuario_registrado) -> None:
    """Abre la sesión del administrador o del usuario y recarga la app."""
    ahora = time.time()
    st.session_state.update({"logged_in": True, "inicio_sesion": ahora, "ultima_interaccion": ahora})
    if exito_admin:
        st.session_state.update({"es_admin": True, "admin_ip": cliente.get("ip"), "usuario": None})
    else:
        st.session_state["usuario"] = usuario_registrado
        st.session_state["sesion_id"] = controlador.iniciar_sesion(usuario_registrado, cliente)
    st.rerun()


if "aviso_sesion" in st.session_state:
    st.warning(st.session_state.pop("aviso_sesion"))

vista = st.session_state.setdefault("vista_acceso", "login")

col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    if vista == "login":
        st.markdown("### Inicia sesión")
        if "aviso_registro" in st.session_state:
            st.success(st.session_state.pop("aviso_registro"))
        user_login = st.text_input("Usuario", placeholder="Tu nombre de usuario", key="usuario_login")
        pass_login = st.text_input("Contraseña", type="password", placeholder="••••••••", key="password_login")
        if st.button("Ingresar", width="stretch", type="primary"):
            if user_login and pass_login:
                cliente = cliente_actual()
                # El mismo formulario sirve al administrador: se reconoce por su nombre de usuario
                exito, msj, usuario_registrado, es_admin = controlador.ingresar(user_login, pass_login, cliente)
                if exito:
                    entrar(cliente, es_admin, usuario_registrado)
                else:
                    st.error(f"❌ {msj}")
            else:
                st.warning("Completa ambos campos.")

        st.markdown("<p style='text-align: center; color: #94a3b8; margin: 1rem 0 0.25rem;'>¿No tienes cuenta?</p>",
                    unsafe_allow_html=True)
        st.button("✨ Crear cuenta", width="stretch", key="ir_registro", on_click=cambiar_a, args=("registro",))

    else:
        st.markdown("### Crea tu cuenta")
        user_reg = st.text_input("Nombre de usuario", key="usuario_registro",
                                 help="3 a 30 caracteres: letras, números, guion o guion bajo.")
        pass_reg = st.text_input("Contraseña", type="password", key="password_registro", help="Mínimo 6 caracteres.")
        if st.button("📄 Leer la política de privacidad", key="leer_politica", type="tertiary"):
            ver_politica()
        acepta = st.checkbox("He leído y acepto la política de privacidad y el tratamiento de mis datos "
                             "personales (Ley N.° 29733).", key="acepta_privacidad")
        if st.button("Registrarse", width="stretch", type="primary", disabled=not acepta,
                     help=None if acepta else "Primero acepta la política de privacidad."):
            if user_reg and pass_reg:
                exito, msj = controlador.registrar(user_reg, pass_reg, acepta)
                if exito:
                    # Vuelve al login con el nombre ya escrito
                    st.session_state["aviso_registro"] = "✅ Cuenta creada con éxito. Ahora inicia sesión."
                    st.session_state["usuario_login"] = user_reg.strip()
                    cambiar_a("login")
                    st.rerun()
                else:
                    st.error(f"❌ {msj}")
            else:
                st.warning("Completa ambos campos.")

        st.markdown("<p style='text-align: center; color: #94a3b8; margin: 1rem 0 0.25rem;'>¿Ya tienes cuenta?</p>",
                    unsafe_allow_html=True)
        st.button("🔐 Iniciar sesión", width="stretch", key="ir_login", on_click=cambiar_a, args=("login",))

with col2:
    st.write("")
    if st.button("🔒 Política de privacidad", key="politica_pie", type="tertiary", width="stretch"):
        ver_politica()
