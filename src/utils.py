import hashlib
import time


def sign_request(app_id: str, secret: str, path: str = "/graphql", body: str = "") -> dict:
    """Cabeçalho de autenticação da Shopee Affiliate Open API:
    Signature = SHA256(AppId + Timestamp + corpo + Secret), em hexadecimal; Timestamp em segundos.
    `path` não entra na conta (fica no parâmetro só para não mudar quem chama)."""
    timestamp = int(time.time())
    sig = hashlib.sha256(f"{app_id}{timestamp}{body}{secret}".encode("utf-8")).hexdigest()
    return {
        "Authorization": f"SHA256 Credential={app_id}, Timestamp={timestamp}, Signature={sig}",
        "Content-Type": "application/json",
    }
