import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from api.hub.models import ProcessedManifest

DEV_DEMO_HMAC_KEY = "it312-starter-demo-key-change-me"


class ManifestValidationError(Exception):
    pass


def resolve_hmac_key(explicit_key: str | None = None) -> bytes:
    """
    R13 & R14: Resolves the HMAC secret key from explicit argument or environment.
    Fails closed in deployed/production environments if HMAC_SECRET_KEY is missing.
    """
    if explicit_key is not None:
        if not explicit_key.strip():
            raise ImproperlyConfigured("Explicit HMAC key cannot be blank.")
        return explicit_key.encode("utf-8")

    env_key = os.getenv("HMAC_SECRET_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")

    is_deployed = getattr(settings, "IS_DEPLOYED", False) or os.getenv("IS_DEPLOYED", "False") == "True"
    if is_deployed or os.getenv("DJANGO_ENV") == "production":
        raise ImproperlyConfigured(
            "HMAC_SECRET_KEY must be configured in production / deployed environments."
        )

    return DEV_DEMO_HMAC_KEY.encode("utf-8")


def compute_file_sha256(file_path: str | Path) -> str:
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def sign_manifest_file(
    data_file_path: str | Path,
    source: str,
    record_count: int,
    key: str | None = None,
) -> Path:
    """
    Creates <data_file_path>.manifest.json signed with HMAC-SHA256.
    """
    path = Path(data_file_path)
    hmac_key = resolve_hmac_key(key)
    manifest = {
        "file": path.name,
        "source": source,
        "sha256": compute_file_sha256(path),
        "record_count": record_count,
        "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "nonce": secrets.token_hex(16),
    }
    body = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    manifest["signature"] = hmac.new(hmac_key, body, hashlib.sha256).hexdigest()

    manifest_path = Path(f"{path}.manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


class ManifestValidator:
    """
    R14: Verifies import files against HMAC-signed manifests.
    - Rejects tampered files (file SHA256 mismatch)
    - Rejects invalid HMAC signatures (key mismatch / manifest tampering)
    - Rejects replayed files (nonce reuse prevention)
    """

    def __init__(self, key=None):
        self.key = resolve_hmac_key(key)

    def verify_file(self, data_file_path: str, record_if_valid: bool = False):
        """
        Verifies <data_file_path> against <data_file_path>.manifest.json.
        Returns (is_valid, manifest_dict_or_error_message).
        """
        path = Path(data_file_path)
        manifest_path = Path(f"{data_file_path}.manifest.json")

        if not path.exists():
            return False, f"Data file does not exist: {path}"

        if not manifest_path.exists():
            return False, f"Manifest file missing: {manifest_path}"

        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception as e:
            return False, f"Malformed manifest JSON: {e}"

        required_keys = ["file", "source", "sha256", "record_count", "nonce", "signature"]
        for k in required_keys:
            if k not in manifest:
                return False, f"Manifest missing required key: {k}"

        # 1. Check Replay Attack via Nonce
        nonce = manifest["nonce"]
        if ProcessedManifest.objects.filter(nonce=nonce).exists():
            return False, f"REJECTED: Replay attack detected. Nonce '{nonce}' has already been processed."

        # 2. Canonicalize body and verify HMAC-SHA256 signature
        body = json.dumps(
            {k: v for k, v in manifest.items() if k != "signature"},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

        expected_sig = hmac.new(self.key, body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, manifest["signature"]):
            return False, "REJECTED: Manifest signature invalid (tampered manifest or wrong HMAC key)."

        # 3. Verify SHA256 of the actual data file
        file_hash = compute_file_sha256(path)
        if file_hash != manifest["sha256"]:
            return False, (
                f"REJECTED: File altered after signing (hash mismatch: expected "
                f"{manifest['sha256'][:10]}..., got {file_hash[:10]}...)."
            )

        # 4. Record as processed if instructed
        if record_if_valid:
            ProcessedManifest.objects.create(
                source=manifest.get("source", "unknown"),
                filename=path.name,
                sha256=file_hash,
                nonce=nonce,
                record_count=manifest.get("record_count", 0),
                status="processed",
            )

        return True, manifest
