"""Exercise the pilot proxy with synthetic loopback traffic."""

from base64 import b64encode
import hashlib
from http.client import HTTPConnection, parse_headers
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep


HOST = "pilot.example.com"
HTTP_PORT = 18080
HTTPS_PORT = 18443


class Upstream(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.headers.get("Upgrade") == "websocket":
            key = self.headers["Sec-WebSocket-Key"]
            accept = b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept.decode())
            self.end_headers()
            self.wfile.write(bytes((0x81, 2)) + b"ok")
            self.close_connection = True
            return

        payload = json.dumps({
            "port": self.server.server_port,
            "host": self.headers.get("Host"),
            "peer": self.headers.get("X-Forwarded-For"),
            "scheme": self.headers.get("X-Forwarded-Proto"),
            "forwarded": self.headers.get("Forwarded"),
        }).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def tls_socket(context, source="127.0.0.1"):
    raw = socket.create_connection(("127.0.0.1", HTTPS_PORT), timeout=3, source_address=(source, 0))
    return context.wrap_socket(raw, server_hostname=HOST)


def request(path, context=None, source="127.0.0.1", headers=None):
    connection = HTTPConnection("127.0.0.1", HTTP_PORT, timeout=3)
    if context is not None:
        connection.sock = tls_socket(context, source)
    try:
        connection.request("GET", path, headers={"Host": HOST, **(headers or {})})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def make_fixture_config(folder):
    template = Path(__file__).with_name("aegis-pilot.conf").read_text()
    conf = folder / "nginx.conf"
    config = template.replace("listen 80", f"listen 127.0.0.1:{HTTP_PORT}")
    config = config.replace("listen 443", f"listen 127.0.0.1:{HTTPS_PORT}")
    config = config.replace("/etc/nginx/tls/", f"{folder}/").replace("/var/log/nginx/", f"{folder}/")
    config = f"pid {folder}/nginx.pid;\nevents {{}}\nhttp {{\n{config}\n}}"
    conf.write_text(config)
    subprocess.run(["nginx", "-t", "-c", str(conf)], check=True)
    # Short, deterministic checks of the same limiting rules at fixture rates.
    conf.write_text(config.replace("rate=15r/s", "rate=1r/m").replace("rate=120r/s", "rate=1r/m")
                    .replace("burst=30", "burst=2").replace("burst=200", "burst=10"))
    return conf


def verify(context):
    request_marker = "sensitive-fixture-marker"
    status, headers, _ = request(f"/api/v1/health/ready?token={request_marker}")
    assert status == 308 and headers["Location"] == f"https://{HOST}/api/v1/health/ready?token={request_marker}"
    assert request("/", headers={"Host": "wrong.invalid"})[0] == 421
    assert request("/", context, headers={"Host": "wrong.invalid"})[0] == 421
    assert json.loads(request("/", context)[2])["port"] == 3000

    status, headers, data = request(
        f"/api/v1/health/ready?token={request_marker}", context,
        headers={"X-Forwarded-For": "192.0.2.9", "X-Forwarded-Proto": "http",
                 "Forwarded": "for=192.0.2.9", "Authorization": f"Bearer {request_marker}"},
    )
    assert status == 200 and "Strict-Transport-Security" in headers
    assert json.loads(data) == {
        "port": 8001, "host": HOST, "peer": "127.0.0.1", "scheme": "https", "forwarded": None,
    }

    with tls_socket(context) as ws, ws.makefile("rb") as wire:
        ws.sendall((
            f"GET /socket.io/ HTTP/1.1\r\nHost: {HOST}\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
            "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n"
        ).encode())
        assert b" 101 " in wire.readline()
        response_headers = parse_headers(wire)
        assert response_headers["Sec-WebSocket-Accept"] == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
        assert wire.read(4) == bytes((0x81, 2)) + b"ok"

    statuses = [
        request("/api/v1/health/ready", context, source="127.0.0.2",
                headers={"X-Forwarded-For": f"192.0.2.{index}"})[0]
        for index in range(1, 5)
    ]
    assert statuses == [200, 200, 200, 429], statuses
    statuses = [
        request("/api/v1/health/ready", context, source=f"127.0.0.{index}")[0]
        for index in range(3, 12)
    ]
    assert statuses[0] == 200 and statuses[-1] == 429, statuses
    return request_marker


def main():
    servers = [ThreadingHTTPServer(("127.0.0.1", port), Upstream) for port in (8001, 3000)]
    for server in servers:
        Thread(target=server.serve_forever, daemon=True).start()
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        cert, key = folder / "pilot.crt", folder / "pilot.key"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", f"/CN={HOST}", "-addext", f"subjectAltName=DNS:{HOST}",
             "-out", str(cert), "-keyout", str(key)],
            check=True, capture_output=True, timeout=20,
        )
        config = make_fixture_config(folder)
        context = ssl.create_default_context(cafile=str(cert))
        with subprocess.Popen(["nginx", "-c", str(config), "-g", "daemon off;"]) as nginx:
            try:
                deadline = monotonic() + 5
                while True:
                    try:
                        with socket.create_connection(("127.0.0.1", HTTP_PORT), timeout=0.3):
                            break
                    except OSError:
                        if nginx.poll() is not None or monotonic() > deadline:
                            raise
                        sleep(0.05)
                marker = verify(context)
            finally:
                nginx.terminate()
                nginx.wait(timeout=5)
        log = (folder / "aegis-access.log").read_text()
        assert marker not in log
        entries = [json.loads(line) for line in log.splitlines()]
        assert any(entry["route"] == "probe" and entry["rate_limit"] == "REJECTED" for entry in entries)
    print("Pilot edge verified: redirect, TLS, forwarding headers, WebSocket, HTTP 429, and redacted JSON logs.")


if __name__ == "__main__":
    main()
