from unittest.mock import patch

import pytest

from backend.grpc_security import (
    GrpcTlsSettings,
    bind_grpc_server,
    create_client_channel,
    is_loopback_host,
)


def test_plaintext_grpc_is_restricted_to_loopback_hosts():
    assert is_loopback_host("localhost")
    assert is_loopback_host("127.0.0.1")
    assert is_loopback_host("::1")
    assert not is_loopback_host("aegis-gateway.example")

    with pytest.raises(ValueError, match="root certificate"):
        create_client_channel("aegis-gateway.example", 50051)

    with pytest.raises(ValueError, match="server certificate"):
        bind_grpc_server(object(), "0.0.0.0", 50051)


def test_loopback_demo_can_bind_without_remote_tls():
    class Server:
        def __init__(self):
            self.address = None

        def add_insecure_port(self, address):
            self.address = address
            return 50053

    server = Server()
    assert bind_grpc_server(server, "127.0.0.1", 50053) == 50053
    assert server.address == "127.0.0.1:50053"


def test_ipv6_loopback_grpc_addresses_are_bracketed_and_plaintext():
    class Server:
        def __init__(self):
            self.address = None

        def add_insecure_port(self, address):
            self.address = address
            return 50051

    server = Server()
    assert bind_grpc_server(server, "::1", 50051) == 50051
    assert server.address == "[::1]:50051"

    with patch("backend.grpc_security.grpc.insecure_channel") as insecure_channel:
        insecure_channel.return_value = object()
        channel = create_client_channel("::1", 50051)
    assert channel is insecure_channel.return_value
    insecure_channel.assert_called_once_with("[::1]:50051", options=())


def test_remote_grpc_channel_requires_mtls_material(tmp_path):
    root = tmp_path / "root.pem"
    client_cert = tmp_path / "client.pem"
    client_key = tmp_path / "client.key"
    for path in (root, client_cert, client_key):
        path.write_bytes(b"test certificate material")
    tls = GrpcTlsSettings(
        root_certificates=str(root),
        client_certificate=str(client_cert),
        client_private_key=str(client_key),
    )

    with patch("backend.grpc_security.grpc.secure_channel") as secure_channel:
        secure_channel.return_value = object()
        result = create_client_channel("gateway.example", 50053, tls=tls)

    assert result is secure_channel.return_value
    secure_channel.assert_called_once()


def test_remote_grpc_server_requires_client_authentication(tmp_path):
    cert = tmp_path / "server.pem"
    key = tmp_path / "server.key"
    ca = tmp_path / "client-ca.pem"
    for path in (cert, key, ca):
        path.write_bytes(b"test certificate material")
    tls = GrpcTlsSettings(
        server_certificate=str(cert),
        server_private_key=str(key),
        client_ca=str(ca),
    )

    class Server:
        def __init__(self):
            self.credentials = None

        def add_secure_port(self, address, credentials):
            self.credentials = credentials
            return 50053

    server = Server()
    with patch("backend.grpc_security.grpc.ssl_server_credentials") as credentials:
        assert bind_grpc_server(server, "0.0.0.0", 50053, tls=tls) == 50053
        credentials.assert_called_once_with(
            [(b"test certificate material", b"test certificate material")],
            root_certificates=b"test certificate material",
            require_client_auth=True,
        )
    assert server.credentials is credentials.return_value
