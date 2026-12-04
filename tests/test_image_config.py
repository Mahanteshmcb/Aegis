from io import BytesIO
import json
import tarfile

from scripts.verify_image_config import inspect_archive


def add_file(archive, name, contents):
    entry = tarfile.TarInfo(name)
    entry.size = len(contents)
    archive.addfile(entry, BytesIO(contents))


def write_image(path, layers, *, env=(), history=()):
    layer_paths = [f"blobs/sha256/layer-{index}" for index in range(len(layers))]
    config_path = "blobs/sha256/config"
    with tarfile.open(path, "w") as archive:
        add_file(archive, "manifest.json", json.dumps([{
            "RepoTags": ["aegis:test"],
            "Config": config_path,
            "Layers": layer_paths,
        }]).encode())
        add_file(archive, config_path, json.dumps({
            "config": {"Env": env},
            "history": [{"created_by": command} for command in history],
        }).encode())
        for layer_path, files in zip(layer_paths, layers):
            layer_bytes = BytesIO()
            with tarfile.open(fileobj=layer_bytes, mode="w:gz") as layer:
                for filename in files:
                    add_file(layer, filename, b"synthetic fixture")
            add_file(archive, layer_path, layer_bytes.getvalue())


def test_image_check_accepts_public_settings_and_ignores_dependency_fixtures(tmp_path):
    archive = tmp_path / "image.tar"
    write_image(
        archive, [["./app/public/logo.png", "app/node_modules/example/.env.test"]],
        env=["NEXT_PUBLIC_API_URL=https://aegis.example"],
        history=["ARG NEXT_PUBLIC_API_URL=https://aegis.example"],
    )

    assert inspect_archive(archive) == (1, [])


def test_image_check_detects_deleted_files_and_redacts_setting_values(tmp_path):
    archive = tmp_path / "image.tar"
    write_image(
        archive, [["./app/backend/.env.production"], ["app/backend/.wh..env.production"]],
        env=["JWT_SECRET_KEY=synthetic-fixture-value"],
        history=["RUN MIGRATION_DATABASE_URL=synthetic-fixture-value migrate"],
    )

    assert inspect_archive(archive) == (1, [
        "aegis:test: application environment file in an image layer: app/backend/.env.production",
        "aegis:test: runtime setting JWT_SECRET_KEY in image environment",
        "aegis:test: runtime setting MIGRATION_DATABASE_URL assigned in image history",
    ])
