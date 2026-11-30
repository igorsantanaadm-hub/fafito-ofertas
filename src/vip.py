"""
vip.py — Manda as ofertas que o canal acabou de postar para o @fafitobuscabot,
que avisa no privado quem fez um Pedido VIP ("/avisar air fryer até 300").

Sem secret novo: usa o BUSCA_BOT_TOKEN (o mesmo do deploy do bot de busca).
O endereço do Worker vem do próprio Telegram (getWebhookInfo) e a senha é a
mesma do webhook, derivada do token. Sem o token, ou se falhar, não faz nada:
o aviso é extra e nunca impede o canal de postar.
"""

import hashlib
import os

import requests

from publisher import link_oferta


def _token() -> str:
    return os.getenv("BUSCA_BOT_TOKEN", "").strip()


def worker() -> tuple[str, str] | None:
    """(endereço base do Worker do bot de busca, senha) — None sem token ou sem webhook."""
    token = _token()
    if not token:
        return None
    resp = requests.get(f"https://api.telegram.org/bot{token}/getWebhookInfo", timeout=15)
    url = (resp.json().get("result") or {}).get("url", "")
    if not url.endswith("/webhook"):
        return None
    return url[: -len("/webhook")], hashlib.sha256(token.encode()).hexdigest()[:40]


def _endereco_worker(token: str) -> str:
    w = worker()
    return w[0] + "/vip" if w else ""


def _link_canal(cfg: dict) -> str:
    link = str(cfg.get("link_publico") or "").strip()
    if link.startswith("@"):
        return "https://t.me/" + link[1:]
    return link if link.startswith("https://t.me/") else ""


def oferta_vip(p: dict, cfg: dict) -> dict:
    preco = p["priceMin"] / 100_000
    desconto = p.get("priceDiscountRate") or 0
    return {
        "id": str(p.get("itemId", "")),
        "nome": (p.get("_nome") or p.get("productName") or "")[:120],
        "preco": round(preco, 2),
        "original": round(preco / (1 - desconto), 2) if 0 < desconto < 1 else round(preco, 2),
        "link": link_oferta(p),
        "loja": p.get("_loja") or "",
        "canal_nome": cfg.get("channel_name", ""),
        "canal_link": _link_canal(cfg),
    }


def avisar(produtos: list, cfg: dict) -> None:
    token = _token()
    if not token or not produtos:
        return
    try:
        url = _endereco_worker(token)
        if not url:
            print("[VIP] Bot de busca sem webhook: avisos não enviados")
            return
        ofertas = [o for o in (oferta_vip(p, cfg) for p in produtos) if o["link"] and o["id"]]
        segredo = hashlib.sha256(token.encode()).hexdigest()[:40]
        resp = requests.post(url, json={"ofertas": ofertas}, timeout=60,
                             headers={"X-Fafito-Secret": segredo})
        if resp.status_code >= 400:
            print(f"[VIP] Worker respondeu {resp.status_code}: {resp.text[:200]}")
            return
        r = resp.json()
        print(f"[VIP] {len(ofertas)} oferta(s) conferida(s) com {r.get('pedidos', 0)} pedido(s): "
              f"{r.get('enviados', 0)} aviso(s) enviado(s)")
    except Exception as e:
        print(f"[VIP] Erro, seguindo sem avisos: {e}")
