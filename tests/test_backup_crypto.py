from pathlib import Path

import pytest

from customer_package.backup_crypto import decrypt, encrypt


def test_encrypted_backup_round_trips_and_uses_authenticated_data(tmp_path: Path):
    source = tmp_path / "database.dump"
    encrypted = tmp_path / "database.aegisbackup"
    restored = tmp_path / "restored.dump"
    payload = bytes(range(256)) * 8192
    source.write_bytes(payload)

    encrypt(source, encrypted, bytearray(b"correct horse battery staple"))
    assert encrypted.read_bytes().startswith(b"AEGISBKP")
    decrypt(encrypted, restored, bytearray(b"correct horse battery staple"))

    assert restored.read_bytes() == payload


@pytest.mark.parametrize("wrong_password", [bytearray(b"incorrect password"), bytearray(b"")])
def test_failed_decryption_never_leaves_plaintext(tmp_path: Path, wrong_password: bytearray):
    source = tmp_path / "database.dump"
    encrypted = tmp_path / "database.aegisbackup"
    restored = tmp_path / "restored.dump"
    source.write_bytes(b"database snapshot")
    encrypt(source, encrypted, bytearray(b"correct horse battery staple"))

    with pytest.raises(ValueError):
        decrypt(encrypted, restored, wrong_password)

    assert not restored.exists()
    assert not Path(str(restored) + ".partial").exists()


def test_tampered_backup_is_rejected_without_output(tmp_path: Path):
    source = tmp_path / "database.dump"
    encrypted = tmp_path / "database.aegisbackup"
    restored = tmp_path / "restored.dump"
    source.write_bytes(b"database snapshot")
    encrypt(source, encrypted, bytearray(b"correct horse battery staple"))
    tampered = bytearray(encrypted.read_bytes())
    tampered[-1] ^= 1
    encrypted.write_bytes(tampered)

    with pytest.raises(ValueError, match="password is incorrect or the backup has been altered"):
        decrypt(encrypted, restored, bytearray(b"correct horse battery staple"))

    assert not restored.exists()
