from __future__ import annotations

import argparse
import hashlib
import os
import sys
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.exceptions import InvalidTag


MAGIC = b"AEGISBKP"
SALT_SIZE = 16
NONCE_SIZE = 12
TAG_SIZE = 16
HEADER_SIZE = len(MAGIC) + SALT_SIZE + NONCE_SIZE
CHUNK_SIZE = 1024 * 1024


def _read_passphrase() -> bytearray:
    value = sys.stdin.buffer.readline()
    if value.endswith(b"\n"):
        value = value[:-1]
    if value.endswith(b"\r"):
        value = value[:-1]
    if sys.stdin.buffer.read(1):
        raise ValueError("Expected the backup password only on standard input.")
    if len(value) < 16 or len(value) > 1024:
        raise ValueError("Use a backup password between 16 and 1024 UTF-8 bytes.")
    return bytearray(value)


def _derive_key(passphrase: bytes, salt: bytes) -> bytes:
    return hashlib.scrypt(
        passphrase,
        salt=salt,
        n=2**15,
        r=8,
        p=1,
        dklen=32,
        maxmem=64 * 1024 * 1024,
    )


def encrypt(source: Path, destination: Path, passphrase: bytes) -> None:
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    encryptor = Cipher(
        algorithms.AES(_derive_key(passphrase, salt)),
        modes.GCM(nonce),
    ).encryptor()
    header = MAGIC + salt + nonce
    encryptor.authenticate_additional_data(header)
    temporary = destination.with_name(destination.name + ".partial")
    try:
        with source.open("rb") as input_file, temporary.open("xb") as output_file:
            os.chmod(temporary, 0o600)
            output_file.write(header)
            for chunk in iter(lambda: input_file.read(CHUNK_SIZE), b""):
                output_file.write(encryptor.update(chunk))
            output_file.write(encryptor.finalize())
            output_file.write(encryptor.tag)
            output_file.flush()
            os.fsync(output_file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def decrypt(source: Path, destination: Path, passphrase: bytes) -> None:
    temporary = destination.with_name(destination.name + ".partial")
    try:
        with source.open("rb") as input_file:
            size = source.stat().st_size
            if size < HEADER_SIZE + TAG_SIZE:
                raise ValueError("The selected file is not a valid Aegis backup.")
            header = input_file.read(HEADER_SIZE)
            if len(header) != HEADER_SIZE or header[: len(MAGIC)] != MAGIC:
                raise ValueError("The selected file is not a supported Aegis backup.")

            salt_start = len(MAGIC)
            salt = header[salt_start : salt_start + SALT_SIZE]
            nonce_start = salt_start + SALT_SIZE
            nonce = header[nonce_start : nonce_start + NONCE_SIZE]
            input_file.seek(size - TAG_SIZE)
            tag = input_file.read(TAG_SIZE)
            input_file.seek(HEADER_SIZE)

            decryptor = Cipher(
                algorithms.AES(_derive_key(passphrase, salt)),
                modes.GCM(nonce, tag),
            ).decryptor()
            decryptor.authenticate_additional_data(header)
            remaining = size - HEADER_SIZE - TAG_SIZE
            with temporary.open("xb") as output_file:
                os.chmod(temporary, 0o600)
                while remaining:
                    chunk = input_file.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise ValueError("The selected backup is truncated.")
                    remaining -= len(chunk)
                    output_file.write(decryptor.update(chunk))
                try:
                    output_file.write(decryptor.finalize())
                except InvalidTag as exc:
                    raise ValueError("The password is incorrect or the backup has been altered.") from exc
                output_file.flush()
                os.fsync(output_file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="operation", required=True)
    for operation in ("encrypt", "decrypt"):
        command = subparsers.add_parser(operation)
        command.add_argument("source", type=Path)
        command.add_argument("destination", type=Path)
    args = parser.parse_args()

    os.umask(0o077)
    try:
        passphrase = _read_passphrase()
        if args.operation == "encrypt":
            encrypt(args.source, args.destination, passphrase)
        else:
            decrypt(args.source, args.destination, passphrase)
    except (OSError, ValueError) as exc:
        print(f"Backup cryptography operation failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if "passphrase" in locals():
            passphrase[:] = b"\0" * len(passphrase)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
