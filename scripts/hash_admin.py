"""Genera el hash bcrypt de la contraseña del administrador para ``ADMIN_PASSWORD_HASH``.

Uso: ``python scripts/hash_admin.py`` (la contraseña se pide sin mostrarla en pantalla).
"""

import getpass
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from modelo.administrador import generar_hash  # noqa: E402


def main() -> None:
    password = getpass.getpass("Contraseña del administrador (mínimo 10 caracteres): ")
    if len(password) < 10:
        sys.exit("La contraseña del administrador debe tener al menos 10 caracteres.")
    if password != getpass.getpass("Repite la contraseña: "):
        sys.exit("Las contraseñas no coinciden.")
    print("\nCopia esta línea en los secretos de Streamlit Cloud (Settings > Secrets):\n")
    print(f'ADMIN_PASSWORD_HASH = "{generar_hash(password)}"')


if __name__ == "__main__":
    main()
