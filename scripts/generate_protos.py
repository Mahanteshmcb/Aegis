"""Generate or check the checked-in Python bindings for Aegis protobuf schemas."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROTO_DIR = ROOT / "ai" / "protos"
PROTO_FILES = ("device.proto", "robotics.proto", "sensors.proto", "vryndara.proto")
OUTPUTS = tuple(
    filename
    for proto_name in PROTO_FILES
    for filename in (
        f"{Path(proto_name).stem}_pb2.py",
        f"{Path(proto_name).stem}_pb2_grpc.py",
    )
)


def normalized_bytes(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def generate(output_dir: Path) -> None:
    for proto_name in PROTO_FILES:
        command = [
            sys.executable,
            "-m",
            "grpc_tools.protoc",
            f"--proto_path={PROTO_DIR}",
            f"--python_out={output_dir}",
            f"--grpc_python_out={output_dir}",
            proto_name,
        ]
        subprocess.run(command, cwd=PROTO_DIR, check=True)
    for proto_name in PROTO_FILES:
        stem = Path(proto_name).stem
        grpc_file = output_dir / f"{stem}_pb2_grpc.py"
        source = grpc_file.read_text(encoding="utf-8")
        generated_import = f"import {stem}_pb2 as {stem}__pb2"
        package_import = f"from . import {stem}_pb2 as {stem}__pb2"
        if generated_import not in source:
            raise RuntimeError(
                f"Generated gRPC import format changed for {stem}; inspect protoc output"
            )
        grpc_file.write_text(source.replace(generated_import, package_import), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if checked-in bindings are stale")
    args = parser.parse_args()

    if not args.check:
        generate(PROTO_DIR)
        return 0

    with tempfile.TemporaryDirectory(prefix="aegis-proto-") as temporary:
        output_dir = Path(temporary)
        generate(output_dir)
        stale = [
            name for name in OUTPUTS
            if not (PROTO_DIR / name).exists()
            or normalized_bytes(PROTO_DIR / name) != normalized_bytes(output_dir / name)
        ]
    if stale:
        print(f"Generated protobuf bindings are stale: {', '.join(stale)}", file=sys.stderr)
        return 1
    print("Checked-in protobuf bindings match all schemas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
