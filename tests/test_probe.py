"""Offline probes with synthetic failures and no network access."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from deploy import probe

HOST = "team-data-hub.test.ap-south-2.rds.amazonaws.com"
URL = (f"postgresql+psycopg://tdh_app:example@{HOST}:5432/team_data_hub"
       "?sslmode=verify-full&sslrootcert=/opt/team-data-hub/rds.pem")


@pytest.mark.parametrize("old,new,label", [
    ("example", "x%xx", "URL_PASSWORD_ENCODING"),
    ("example", "x%ff", "URL_PASSWORD_ENCODING"),
    ("example", "x@y", "URL_PASSWORD_ENCODING"),
    ("team_data_hub", "other", "URL_DATABASE"),
    (HOST, "other", "URL_ENDPOINT"),
])
def test_settings(old, new, label):
    with pytest.raises(SystemExit) as result:
        probe.settings(URL.replace(old, new), HOST)
    assert str(result.value) == label


def test_password(capsys):
    assert probe.settings(URL.replace("example", "x%40y"), HOST).password == "x@y"
    probe.settings(URL.replace("example", "x%2540y"), HOST)
    assert capsys.readouterr().out == "POSSIBLE_DOUBLE_ENCODING\n"


@pytest.mark.parametrize("state,message,label", [
    ("28P01", "", "PASSWORD_REJECTED SQLSTATE=28P01"),
    ("3D000", "", "DATABASE_NOT_FOUND SQLSTATE=3D000"),
    ("28000", "", "LOGIN_POLICY SQLSTATE=28000"),
    (None, "password authentication failed", "PASSWORD_REJECTED"),
    ("private-marker", "", "DRIVER_CONNECT"),
])
def test_category(state, message, label):
    error = Exception(message + URL)
    error.sqlstate = state
    assert probe.category(SimpleNamespace(orig=error)) == label


@pytest.mark.parametrize("failure", ["DNS_FAILED", "TCP_FAILED", "TLS_CERT_VERIFY_FAILED",
                                     "PASSWORD_REJECTED", None])
def test_probe(monkeypatch, capsys, failure):
    def step(name, result):
        if name == failure:
            if name == "TLS_CERT_VERIFY_FAILED":
                raise probe.ssl.SSLCertVerificationError(URL)
            raise OSError("password authentication failed " + URL)
        return result

    sock = SimpleNamespace(sendall=lambda data: None, recv=lambda size: b"S")
    tls = SimpleNamespace(wrap_socket=lambda sock, server_hostname:
                          step("TLS_CERT_VERIFY_FAILED", nullcontext()))
    engine = SimpleNamespace(connect=lambda: step("PASSWORD_REJECTED", nullcontext()))
    monkeypatch.setattr(probe, "parameter", lambda name: URL)
    monkeypatch.setattr(probe.socket, "getaddrinfo", lambda *a, **k: step("DNS_FAILED", []))
    monkeypatch.setattr(probe.socket, "create_connection",
                        lambda *a, **k: step("TCP_FAILED", nullcontext(sock)))
    monkeypatch.setattr(probe.ssl, "create_default_context", lambda **kw: tls)
    monkeypatch.setattr(probe, "create_engine", lambda *a, **k: engine)
    if failure:
        with pytest.raises(SystemExit) as result:
            probe.probe(HOST)
        assert str(result.value) == failure
    else:
        probe.probe(HOST)
    out, err = capsys.readouterr()
    assert "example" not in out and not err
    assert ("DB_CONNECT_OK" in out) == (failure is None)
