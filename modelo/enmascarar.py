"""Enmascaramiento de datos de conexión para el panel de administrador.

El administrador ve qué motor usa cada persona y dónde está, pero nunca sus secretos:

- contraseñas, tokens y secretos: jamás se muestran (``••••, cifrada``);
- host y usuario de la base de datos: solo parcialmente (``cluster0.ab•••.mongodb.net``, ``ad•••n``);
- motor, proveedor, base de datos o keyspace, puerto y repositorio: completos.

Se trabaja con una lista blanca de campos: un campo nuevo de la configuración que no esté
contemplado aquí no aparece en el panel.
"""

import re
from typing import Dict, Optional
from urllib.parse import unquote

OCULTO = "••••"
SECRETO_GUARDADO = "••••, cifrada"
_PUNTOS = "•••"
_GENERICO = re.compile(r"[a-z]{1,10}\d{0,2}")


def enmascarar_texto(valor: Optional[str], inicio: int = 2, fin: int = 1) -> str:
    """``administrador`` -> ``ad•••r``; textos cortos se ocultan del todo."""
    texto = str(valor or "")
    if not texto:
        return "—"
    if len(texto) <= inicio + fin + 1:
        return _PUNTOS
    return f"{texto[:inicio]}{_PUNTOS}{texto[-fin:] if fin else ''}"


def enmascarar_ip(ip: Optional[str]) -> str:
    """``190.12.34.56`` -> ``190.12.•••.•••``; IPv6 conserva los dos primeros bloques."""
    if not ip:
        return "—"
    if "." in ip and ":" not in ip:
        partes = ip.split(".")
        return ".".join(partes[:2] + [_PUNTOS] * (len(partes) - 2))
    partes = ip.split(":")
    return ":".join(partes[:2]) + ":" + _PUNTOS


def enmascarar_host(host: Optional[str]) -> str:
    """Oculta la parte que identifica la cuenta y deja visible el proveedor.

    ``cluster0.abcde.mongodb.net`` -> ``cluster0.ab•••.mongodb.net``;
    ``immense-gannet-94442.upstash.io`` -> ``im•••.upstash.io``; ``localhost`` se muestra igual.
    """
    host = (host or "").strip()
    if not host:
        return "—"
    if re.fullmatch(r"[\d.]+|[0-9a-fA-F:]+", host) and any(c in host for c in ".:"):
        return enmascarar_ip(host)
    etiquetas = host.split(".")
    if len(etiquetas) == 1:
        return host if host == "localhost" else enmascarar_texto(host, 2, 0)
    if len(etiquetas) == 2:  # dominio sin subdominio (ej. empresa.com): no identifica una cuenta
        return host
    visibles = etiquetas[-2:]
    ocultas = []
    for i, etiqueta in enumerate(etiquetas[:-2]):
        if i == 0 and _GENERICO.fullmatch(etiqueta):
            ocultas.append(etiqueta)
        else:
            ocultas.append(enmascarar_texto(etiqueta, 2, 0))
    return ".".join(ocultas + visibles)


def analizar_uri(uri: Optional[str]) -> Dict[str, Optional[str]]:
    """Separa ``esquema://usuario:contraseña@host1,host2/base?opciones`` sin exponer la contraseña."""
    uri = (uri or "").strip()
    m = re.match(r"^(?P<esquema>[a-zA-Z][\w+.-]*)://(?:(?P<cred>[^@/]*)@)?(?P<hosts>[^/?]*)(?:/(?P<base>[^?]*))?", uri)
    if not m:
        return {"esquema": None, "usuario": None, "tiene_password": False, "hosts": [], "puerto": None, "base": None}
    usuario, tiene_password = None, False
    if m.group("cred") is not None:
        usuario, _, password = m.group("cred").partition(":")
        usuario = unquote(usuario) or None
        tiene_password = bool(password)
    hosts, puertos = [], set()
    for parte in filter(None, m.group("hosts").split(",")):
        h, _, p = parte.rpartition(":") if re.search(r":\d+$", parte) else (parte, "", "")
        hosts.append(h)
        if p:
            puertos.add(p)
    return {"esquema": m.group("esquema").lower(), "usuario": usuario, "tiene_password": tiene_password,
            "hosts": hosts, "puerto": ",".join(sorted(puertos)) or None, "base": unquote(m.group("base") or "") or None}


def limpiar_uri(uri: Optional[str]) -> str:
    """URI apta para mostrar: usuario y host parciales, contraseña sustituida por ``••••``.

    ``mongodb+srv://admin:Secreta1@cluster0.abcde.mongodb.net/tienda`` ->
    ``mongodb+srv://ad•••n:••••@cluster0.ab•••.mongodb.net/tienda``
    """
    datos = analizar_uri(uri)
    if not datos["esquema"]:
        return OCULTO if uri else "—"
    credenciales = ""
    if datos["usuario"] or datos["tiene_password"]:
        credenciales = enmascarar_texto(datos["usuario"]) if datos["usuario"] else ""
        credenciales += f":{OCULTO}" if datos["tiene_password"] else ""
        credenciales += "@"
    hosts = ",".join(enmascarar_host(h) for h in datos["hosts"])
    puerto = f":{datos['puerto']}" if datos["puerto"] and "," not in datos["puerto"] else ""
    base = f"/{datos['base']}" if datos["base"] else ""
    return f"{datos['esquema']}://{credenciales}{hosts}{puerto}{base}"


def _proveedor(motor: str, host: str, config: Dict) -> str:
    """Servicio en la nube deducido del host (o ``Servidor propio``)."""
    host = (host or "").lower()
    if motor == "cassandra" and config.get("CASSANDRA_BUNDLE_B64"):
        return "DataStax Astra DB"
    for fragmento, nombre in (("mongodb.net", "MongoDB Atlas"), ("upstash.io", "Upstash"),
                              ("redis-cloud.com", "Redis Cloud"), ("redislabs.com", "Redis Cloud"),
                              ("astra.datastax.com", "DataStax Astra DB")):
        if fragmento in host:
            return nombre
    if motor == "github":
        return "GitHub"
    return "Servidor local" if host in ("localhost", "127.0.0.1") else "Servidor propio"


def _secreto(valor) -> str:
    return SECRETO_GUARDADO if valor else "—"


def resumen_conexion(motor: str, config: Optional[Dict]) -> Dict[str, str]:
    """Ficha segura de una conexión guardada, con los campos de la lista blanca ya enmascarados."""
    config = config or {}
    ficha = {"Motor": motor, "Proveedor": "—", "Host": "—", "Puerto": "—", "Base de datos": "—",
             "Usuario de BD": "—", "Contraseña": "—"}
    if motor == "mongodb":
        datos = analizar_uri(config.get("MONGO_URI"))
        host = ",".join(datos["hosts"])
        ficha.update({
            "Proveedor": _proveedor(motor, host, config),
            "Host": ",".join(enmascarar_host(h) for h in datos["hosts"]) or "—",
            "Puerto": datos["puerto"] or ("SRV (automático)" if datos["esquema"] == "mongodb+srv" else "27017"),
            "Base de datos": config.get("MONGO_DB") or datos["base"] or "—",
            "Usuario de BD": enmascarar_texto(datos["usuario"]),
            "Contraseña": _secreto(datos["tiene_password"]),
            "URI": limpiar_uri(config.get("MONGO_URI")),
        })
    elif motor == "redis":
        host = str(config.get("REDIS_HOST") or "")
        if "://" in host:  # el usuario pegó una URL redis:// completa en el campo Host
            datos = analizar_uri(host)
            ficha["URI"] = limpiar_uri(host)
            ficha["Usuario de BD"] = enmascarar_texto(datos["usuario"])
            host = ",".join(datos["hosts"])
            tiene_password = datos["tiene_password"] or config.get("REDIS_PASSWORD")
        else:
            tiene_password = config.get("REDIS_PASSWORD")
        ficha.update({
            "Proveedor": _proveedor(motor, host, config),
            "Host": enmascarar_host(host),
            "Puerto": str(config.get("REDIS_PORT") or "6379"),
            "Base de datos": f"DB {config.get('REDIS_DB', 0)}",
            "Contraseña": _secreto(tiene_password),
        })
    elif motor == "cassandra":
        if config.get("CASSANDRA_BUNDLE_B64"):
            ficha.update({
                "Proveedor": _proveedor(motor, "", config),
                "Host": "Secure Connect Bundle",
                "Puerto": "29042 (Astra)",
                "Usuario de BD": enmascarar_texto(config.get("CASSANDRA_CLIENT_ID")),
                "Contraseña": _secreto(config.get("CASSANDRA_CLIENT_SECRET")),
            })
        else:
            host = str(config.get("CASSANDRA_HOST") or "")
            ficha.update({
                "Proveedor": _proveedor(motor, host, config),
                "Host": enmascarar_host(host),
                "Puerto": str(config.get("CASSANDRA_PORT") or "9042"),
                "Usuario de BD": enmascarar_texto(config.get("CASSANDRA_USER")),
                "Contraseña": _secreto(config.get("CASSANDRA_PASSWORD")),
            })
        ficha["Base de datos"] = f"Keyspace {config.get('CASSANDRA_KEYSPACE') or '—'}"
    elif motor == "github":
        ficha.update({
            "Proveedor": "GitHub",
            "Host": "api.github.com",
            "Puerto": "443",
            "Base de datos": f"Repositorio {config.get('GITHUB_REPO') or '—'}",
            "Contraseña": _secreto(config.get("GITHUB_TOKEN")).replace("cifrada", "token cifrado"),
        })
    return ficha
