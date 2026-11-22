import os
import json
import hmac
import hashlib
from pathlib import Path
from api.hub.models import ProcessedManifest


class ManifestValidationError(Exception):
    pass


class ManifestValidator:
    """
    R14: Verifies import files against HMAC-signed manifests.
    - Rejects tampered files (file SHA256 mismatch)
    - Rejects invalid HMAC signatures (key mismatch / manifest tampering)
    - Rejects replayed files (nonce reuse prevention)
    """

    def __init__(self, key=None):
        self.key = (key or os.getenv("HMAC_SECRET_KEY", "it312-starter-demo-key-change-me")).encode()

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
            separators=(",", ":")
        ).encode("utf-8")

        expected_sig = hmac.new(self.key, body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, manifest["signature"]):
            return False, f"REJECTED: Manifest signature invalid (tampered manifest or wrong HMAC key)."

        # 3. Verify SHA256 of the actual data file
        hasher = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        file_hash = hasher.hexdigest()

        if file_hash != manifest["sha256"]:
            return False, f"REJECTED: File altered after signing (hash mismatch: expected {manifest['sha256'][:10]}..., got {file_hash[:10]}...)."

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
