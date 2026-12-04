"""Check a docker image save archive for Aegis runtime configuration."""

import argparse
import json
from pathlib import PurePosixPath
import re
import tarfile


RUNTIME_SETTINGS = {
    "AEGIS_ARDUINO_GATEWAY_TOKEN",
    "AEGIS_BOOTSTRAP_ADMIN_EMAIL",
    "AEGIS_BOOTSTRAP_ADMIN_PASSWORD",
    "DATABASE_URL",
    "GRPC_CLIENT_PRIVATE_KEY",
    "GRPC_SERVER_PRIVATE_KEY",
    "JWT_SECRET_KEY",
    "MIGRATION_DATABASE_URL",
    "POSTGRES_PASSWORD",
}
SETTING_ASSIGNMENT = re.compile(
    r"(?<![A-Z0-9_])(" + "|".join(sorted(RUNTIME_SETTINGS)) + r")\s*="
)


def env_files(layer):
    with tarfile.open(fileobj=layer, mode="r|*") as contents:
        for member in contents:
            path = PurePosixPath(member.name)
            if (
                path.parts[:1] == ("app",)
                and "node_modules" not in path.parts
                and (path.name == ".env" or path.name.startswith(".env."))
            ):
                yield str(path)


def inspect_archive(archive_path):
    findings = set()
    checked_layers = {}
    with tarfile.open(archive_path, mode="r:") as archive:
        with archive.extractfile("manifest.json") as manifest_file:
            manifest = json.load(manifest_file)
        if not manifest:
            raise ValueError("The archive contains no image manifests.")
        for image in manifest:
            names = ", ".join(image.get("RepoTags") or []) or image["Config"]
            with archive.extractfile(image["Config"]) as config_file:
                config = json.load(config_file)
            for entry in (config.get("config") or {}).get("Env") or []:
                key = entry.split("=", 1)[0]
                if key in RUNTIME_SETTINGS:
                    findings.add(f"{names}: runtime setting {key} in image environment")
            for entry in config.get("history") or []:
                for key in SETTING_ASSIGNMENT.findall(entry.get("created_by") or ""):
                    findings.add(f"{names}: runtime setting {key} assigned in image history")
            for layer_name in image["Layers"]:
                if layer_name not in checked_layers:
                    with archive.extractfile(layer_name) as layer:
                        checked_layers[layer_name] = tuple(env_files(layer))
                for path in checked_layers[layer_name]:
                    findings.add(f"{names}: application environment file in an image layer: {path}")
    return len(manifest), sorted(findings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="Uncompressed tar from docker image save")
    args = parser.parse_args()
    count, findings = inspect_archive(args.archive)
    for finding in findings:
        print(finding)
    if findings:
        raise SystemExit(1)
    print(f"Checked {count} saved images for Aegis runtime configuration.")


if __name__ == "__main__":
    main()
