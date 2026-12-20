"""One read-only connection probe. Never emit input, exceptions or driver logs."""
import logging
import re
import socket
import ssl
import struct
import sys
from urllib.parse import unquote

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

if __name__ == "__main__":
    sys.path.insert(0, "/opt/team-data-hub/app")

from deploy.runtime import parameter, validate_url


def settings(value, expected):
    raw = value.removeprefix("postgresql+psycopg://tdh_app:")
    password, sep, _ = raw.rpartition("@")
    if not sep or raw == value or not password:
        sys.exit("URL_FORMAT_OR_LOGIN")
    if (re.search(r"%(?![0-9a-fA-F]{2})|[@/?#\s]", password)
            or "%00" in password):
        sys.exit("URL_PASSWORD_ENCODING")
    try:
        decoded = unquote(password, errors="strict")
    except UnicodeError:
        sys.exit("URL_PASSWORD_ENCODING")
    url = make_url(value)
    if url.password != decoded:
        sys.exit("URL_PASSWORD_ENCODING")
    if url.database != "team_data_hub":
        sys.exit("URL_DATABASE")
    if url.host != expected:
        sys.exit("URL_ENDPOINT")
    if re.search(r"%[0-9a-fA-F]{2}", decoded):
        print("POSSIBLE_DOUBLE_ENCODING")
    return validate_url(value)


def category(exc):
    error = getattr(exc, "orig", exc)
    state = getattr(error, "sqlstate", None)
    if not isinstance(state, str) or not re.fullmatch("[A-Z0-9]{5}", state):
        state = None
    message = str(error).lower()
    if state == "28P01" or "password authentication failed" in message:
        code = "PASSWORD_REJECTED"
    elif state == "3D000" or ("database " in message and "does not exist" in message):
        code = "DATABASE_NOT_FOUND"
    elif state == "28000" or "pg_hba.conf" in message:
        code = "LOGIN_POLICY"
    elif state == "42501" or "permission denied for database" in message:
        code = "DATABASE_PERMISSION"
    elif "certificate verify failed" in message or "does not match host" in message:
        code = "DRIVER_TLS_VERIFY"
    elif "certificate" in message or "ssl error" in message:
        code = "DRIVER_TLS"
    elif "authentication failed" in message:
        code = "AUTH_FAILED"
    else:
        code = "DRIVER_CONNECT"
    return code + (" SQLSTATE=" + state if state else "")


def probe(expected):
    stage = "PARAMETER_READ"
    try:
        value = parameter("database-url")
        stage = "URL_INVALID"
        url = settings(value, expected)
        print("URL_CHECKED")
        stage = "DNS_FAILED"
        socket.getaddrinfo(url.host, 5432, type=socket.SOCK_STREAM)
        print("DNS_OK")
        stage = "TCP_FAILED"
        with socket.create_connection((url.host, 5432), timeout=8) as sock:
            print("TCP_OK")
            stage = "TLS_NEGOTIATION_FAILED"
            sock.sendall(struct.pack("!II", 8, 80877103))
            if sock.recv(1) != b"S":
                sys.exit(stage)
            stage = "TLS_CA_LOAD_FAILED"
            context = ssl.create_default_context(cafile=url.query["sslrootcert"])
            stage = "TLS_HANDSHAKE_FAILED"
            with context.wrap_socket(sock, server_hostname=url.host):
                print("TLS_VERIFIED")
        stage = "ENGINE_SETUP"
        engine = create_engine(url, connect_args={"connect_timeout": 8})
        stage = "DRIVER_CONNECT"
        with engine.connect():
            print("DB_CONNECT_OK")
    except ssl.SSLCertVerificationError:
        sys.exit("TLS_CERT_VERIFY_FAILED")
    except Exception as exc:
        sys.exit(category(exc) if stage == "DRIVER_CONNECT" else stage)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    probe(sys.argv[1])
