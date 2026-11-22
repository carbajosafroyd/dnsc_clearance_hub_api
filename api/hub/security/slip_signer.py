import os
import hmac
import hashlib
from django.utils import timezone


class SlipSigner:
    """
    R15: Signs student clearance slips with cryptographic tokens
    that any office can verify through the API or QR scanner.
    """

    def __init__(self, secret=None):
        self.secret = (secret or os.getenv("DJANGO_SECRET_KEY", "hub-slip-default-key")).encode("utf-8")

    def generate_signed_token(self, student_id: str, verification_token: str) -> str:
        payload = f"{student_id}:{verification_token}".encode("utf-8")
        sig = hmac.new(self.secret, payload, hashlib.sha256).hexdigest()[:16]
        return f"{student_id}.{verification_token}.{sig}"

    def verify_signed_token(self, full_token: str):
        try:
            parts = full_token.split(".")
            if len(parts) != 3:
                return False, "Invalid token structure"
            student_id, token_uuid, provided_sig = parts
            payload = f"{student_id}:{token_uuid}".encode("utf-8")
            expected_sig = hmac.new(self.secret, payload, hashlib.sha256).hexdigest()[:16]
            if not hmac.compare_digest(expected_sig, provided_sig):
                return False, "Cryptographic signature invalid or slip has been tampered with"
            return True, {"student_id": student_id, "verification_token": token_uuid}
        except Exception as e:
            return False, f"Token verification error: {e}"
