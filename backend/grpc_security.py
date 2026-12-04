"""gRPC transport security policy for local demos and remote deployments."""
from __future__ import annotations

from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from typing import Any, Sequence

import grpc


class GrpcServiceUnavailableError(ConnectionError):
    """Raised when a configured gRPC operation cannot reach its service."""


@dataclass(frozen=True)
class GrpcTlsSettings:
    root_certificates: str | None = None
    client_certificate: str | None = None
    client_private_key: str | None = None
    server_certificate: str | None = None
    server_private_key: str | None = None
    client_ca: str | None = None


def is_loopback_host(host: str) -> bool:
    if host.casefold() == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _grpc_address(host: str, port: int) -> str:
    normalized_host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    if ":" in normalized_host:
        return f"[{normalized_host}]:{port}"
    return f"{normalized_host}:{port}"


def _read_certificate(path: str | None, label: str, *, required: bool) -> bytes | None:
    if path is None:
        if required:
            raise ValueError(f"{label} must be configured for remote gRPC")
        return None
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise ValueError(f"Unable to read configured {label}: {path}") from exc


def create_client_channel(
    host: str,
    port: int,
    *,
    tls: GrpcTlsSettings = GrpcTlsSettings(),
    aio: bool = False,
    options: Sequence[tuple[str, Any]] | None = None,
    tls_required: bool = False,
) -> Any:
    """Use plaintext only on loopback; require mutual TLS for remote gRPC."""
    target = _grpc_address(host, port)
    if is_loopback_host(host) and not tls_required:
        factory = grpc.aio.insecure_channel if aio else grpc.insecure_channel
        if aio:
            return factory(target, options=options or ())
        return factory(target, options=options or ())

    root_certificates = _read_certificate(
        tls.root_certificates, "gRPC root certificate", required=True
    )
    private_key = _read_certificate(
        tls.client_private_key, "gRPC client private key", required=True
    )
    certificate_chain = _read_certificate(
        tls.client_certificate, "gRPC client certificate", required=True
    )
    credentials = grpc.ssl_channel_credentials(
        root_certificates=root_certificates,
        private_key=private_key,
        certificate_chain=certificate_chain,
    )
    factory = grpc.aio.secure_channel if aio else grpc.secure_channel
    if aio:
        return factory(target, credentials, options=options or ())
    return factory(target, credentials, options=options or ())


def grpc_tls_settings_from_config(settings: Any) -> GrpcTlsSettings:
    return GrpcTlsSettings(
        root_certificates=settings.grpc_root_certificates or None,
        client_certificate=settings.grpc_client_certificate or None,
        client_private_key=settings.grpc_client_private_key or None,
        server_certificate=settings.grpc_server_certificate or None,
        server_private_key=settings.grpc_server_private_key or None,
        client_ca=settings.grpc_client_ca or None,
    )


def bind_grpc_server(
    server: Any,
    host: str,
    port: int,
    *,
    tls: GrpcTlsSettings = GrpcTlsSettings(),
    tls_required: bool = False,
) -> int:
    """Bind loopback demos without TLS and require client-auth TLS remotely."""
    address = _grpc_address(host, port)
    if is_loopback_host(host) and not tls_required:
        bound_port = server.add_insecure_port(address)
    else:
        certificate_chain = _read_certificate(
            tls.server_certificate, "gRPC server certificate", required=True
        )
        private_key = _read_certificate(
            tls.server_private_key, "gRPC server private key", required=True
        )
        client_ca = _read_certificate(tls.client_ca, "gRPC client CA", required=True)
        credentials = grpc.ssl_server_credentials(
            [(private_key, certificate_chain)],
            root_certificates=client_ca,
            require_client_auth=True,
        )
        bound_port = server.add_secure_port(address, credentials)
    if not bound_port:
        raise OSError(f"Could not bind gRPC server to {address}")
    return bound_port
