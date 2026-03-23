import json
import shutil
import platform
import argparse
from pathlib import Path

# =============================
# Example usage:
#   uv run model_extractor.py glm-ocr:latest llama3.1:8b --os mac
#   uv run model_extractor.py llama3.1:8b --os ubuntu
# =============================

parser = argparse.ArgumentParser(description="Export one or more Ollama models")
parser.add_argument("models", nargs="+", help="Models in name:tag format")
parser.add_argument("--os", choices=["mac", "ubuntu"], help="Source OS (auto-detected if not provided)")
parser.add_argument("--output", default="ollama_multi_model_backup", help="Output folder name (created on Desktop)")

args = parser.parse_args()

# Detect OS if not provided
if args.os:
    source_os = args.os
else:
    system = platform.system().lower()
    if "darwin" in system:
        source_os = "mac"
    elif "linux" in system:
        source_os = "ubuntu"
    else:
        raise RuntimeError("Unsupported OS")

HOME = Path.home()

# Determine Ollama model path based on OS
if source_os == "mac":
    SOURCE_BASE = HOME / ".ollama" / "models"
elif source_os == "ubuntu":
    # Default service install location
    SERVICE_PATH = Path("/usr/share/ollama/.ollama/models")
    USER_PATH = HOME / ".ollama" / "models"
    try:
        service_accessible = SERVICE_PATH.exists()
    except PermissionError:
        service_accessible = False
        if not USER_PATH.exists():
            raise PermissionError(
                f"Cannot access Ollama service model directory ({SERVICE_PATH}).\n"
                "Your user is not in the 'ollama' group. Fix with:\n"
                "  sudo usermod -aG ollama $USER\n"
                "Then log out and back in, or run: newgrp ollama"
            )
        print(f"Warning: No permission to access {SERVICE_PATH}, falling back to {USER_PATH}")

    SOURCE_BASE = SERVICE_PATH if service_accessible else USER_PATH

# DEST_BASE = HOME / "Desktop" / args.output / "models"
DEST_BASE = Path("extracted_models")

BLOBS_SOURCE = SOURCE_BASE / "blobs"
BLOBS_DEST = DEST_BASE / "blobs"

BLOBS_DEST.mkdir(parents=True, exist_ok=True)

copied_blobs = set()

for model in args.models:
    if ":" not in model:
        raise ValueError(f"Model must be in 'name:tag' format: {model}")

    model_name, tag = model.split(":", 1)

    manifest_path = (
        SOURCE_BASE
        / "manifests"
        / "registry.ollama.ai"
        / "library"
        / model_name
        / tag
    )

    if not manifest_path.exists():
        print(f"Skipping (manifest not found): {model}")
        continue

    manifest_dest = (
        DEST_BASE
        / "manifests"
        / "registry.ollama.ai"
        / "library"
        / model_name
    )
    manifest_dest.mkdir(parents=True, exist_ok=True)

    shutil.copy2(manifest_path, manifest_dest / tag)
    print(f"Copied manifest for {model}")

    with open(manifest_path) as f:
        manifest = json.load(f)

    digests = []

    if "layers" in manifest:
        for layer in manifest["layers"]:
            if "digest" in layer:
                digests.append(layer["digest"])

    if "config" in manifest and "digest" in manifest["config"]:
        digests.append(manifest["config"]["digest"])

    for digest in digests:
        blob_filename = digest.replace(":", "-")
        source_blob = BLOBS_SOURCE / blob_filename
        dest_blob = BLOBS_DEST / blob_filename

        if blob_filename not in copied_blobs:
            if source_blob.exists():
                shutil.copy2(source_blob, dest_blob)
                copied_blobs.add(blob_filename)
                print(f"Copied blob: {blob_filename}")
            else:
                print(f"Missing blob: {blob_filename}")

print("\nDone. Backup folder created at:")
print(DEST_BASE.parent)
