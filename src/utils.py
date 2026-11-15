import hmac
import hashlib
import time


def sign_request(app_id: str, secret: str, path: str, body: str = "") -> dict:
    """Gera headers de autenticacao HMAC-SHA256 para a Shopee Affiliate API."""
    timestamp = int(time.time())
    base = f"{app_id}{path}{timestamp}{body}"
    sig = hmac.new(secret.encode(), base.encode(), hashlib.sha256).hexdigest()
    return {
        "Authorization": f"SHA256 {app_id}:{timestamp}:{sig}",
        "Content-Type": "application/json",
    }
