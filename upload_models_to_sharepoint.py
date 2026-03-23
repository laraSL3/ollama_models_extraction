import os
import math
import tarfile
import requests
import msal
from pathlib import Path
from dotenv import load_dotenv

# =============================
# Example usage:
#   uv run upload_models_to_sharepoint.py
# =============================

GRAPH_API = "https://graph.microsoft.com/v1.0"
SHAREPOINT_FOLDER = "Deployment Docs/Pineapple LLMs"
CHUNK_SIZE = 10 * 1024 * 1024  # 10 MB

SOURCE_DIR = Path("extracted_models")
ARCHIVE_PATH = Path("extracted_models.tar.gz")


# ─── Authentication ───────────────────────────────────────────────────────────

def get_access_token(tenant_id: str, client_id: str, client_secret: str) -> str:
    authority = f"https://login.microsoftonline.com/{tenant_id}"
    app = msal.ConfidentialClientApplication(
        client_id,
        authority=authority,
        client_credential=client_secret,
    )
    result = app.acquire_token_for_client(
        scopes=["https://graph.microsoft.com/.default"]
    )
    if "access_token" not in result:
        raise RuntimeError(
            f"Failed to acquire token: {result.get('error_description', result)}"
        )
    return result["access_token"]


# ─── Archive ──────────────────────────────────────────────────────────────────

def create_archive(source_dir: Path, archive_path: Path) -> Path:
    print(f"Creating archive: {archive_path} ...")
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(source_dir, arcname=source_dir.name)
    size_mb = archive_path.stat().st_size / (1024 * 1024)
    print(f"Archive created: {size_mb:.1f} MB")
    return archive_path


# ─── SharePoint Upload ────────────────────────────────────────────────────────

def create_upload_session(token: str, drive_id: str, remote_path: str) -> str:
    url = f"{GRAPH_API}/drives/{drive_id}/root:/{remote_path}:/createUploadSession"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    body = {
        "item": {
            "@microsoft.graph.conflictBehavior": "replace",
        }
    }
    resp = requests.post(url, headers=headers, json=body)
    resp.raise_for_status()
    upload_url = resp.json()["uploadUrl"]
    print("Upload session created.")
    return upload_url


def upload_file_chunked(upload_url: str, file_path: Path, chunk_size: int = CHUNK_SIZE) -> None:
    file_size = file_path.stat().st_size
    total_chunks = math.ceil(file_size / chunk_size)
    print(
        f"Uploading {file_path.name} "
        f"({file_size / (1024 ** 2):.1f} MB) in {total_chunks} chunk(s) ..."
    )

    with open(file_path, "rb") as f:
        chunk_index = 0
        bytes_sent = 0
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            start = bytes_sent
            end = bytes_sent + len(chunk) - 1
            headers = {
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {start}-{end}/{file_size}",
            }
            resp = requests.put(upload_url, headers=headers, data=chunk)
            if resp.status_code not in (200, 201, 202):
                raise RuntimeError(
                    f"Upload failed at chunk {chunk_index + 1}: "
                    f"{resp.status_code} {resp.text}"
                )
            bytes_sent += len(chunk)
            chunk_index += 1
            pct = bytes_sent / file_size * 100
            print(f"  [{chunk_index}/{total_chunks}] {pct:.1f}%")

    print(f"Upload complete: {file_path.name}")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    load_dotenv()

    tenant_id = os.environ["SHAREPOINT_TOOL_TENANT_ID"]
    client_id = os.environ["SHAREPOINT_TOOL_CLIENT_ID"]
    client_secret = os.environ["SHAREPOINT_TOOL_CLIENT_SECRET"]
    drive_id = os.environ["SHAREPOINT_DRIVE_ID"]

    if not SOURCE_DIR.exists():
        raise FileNotFoundError(f"Source directory not found: {SOURCE_DIR}")

    # Step 1: Create .tar.gz archive
    create_archive(SOURCE_DIR, ARCHIVE_PATH)

    # Step 2: Authenticate with Microsoft Graph
    print("Authenticating with Microsoft Graph ...")
    token = get_access_token(tenant_id, client_id, client_secret)
    print("Authentication successful.")

    # Step 3: Create upload session and upload
    remote_path = f"{SHAREPOINT_FOLDER}/{ARCHIVE_PATH.name}"
    upload_url = create_upload_session(token, drive_id, remote_path)
    upload_file_chunked(upload_url, ARCHIVE_PATH)

    print(f"\nDone. File uploaded to: {SHAREPOINT_FOLDER}/{ARCHIVE_PATH.name}")


if __name__ == "__main__":
    main()
