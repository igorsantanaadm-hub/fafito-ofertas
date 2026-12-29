"""
bio.py — Manda as ofertas recentes do canal para a página "link na bio" do Worker
(GET <worker>/bio). Quem vê o vídeo ou o story no TikTok/Instagram cai direto nas
ofertas, sem precisar achar o canal do Telegram.

Sem secret novo: usa o mesmo Worker e a mesma senha dos Pedidos VIP (vip.worker()).
Os links das ofertas novas saem com o sub-ID da bio (rastreio: bio-<canal>) e ficam
guardados no log (produto_data["_link_bio"]). Nunca levanta erro: a bio é extra.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import vip
from publisher import imagem_oferta, link_oferta
from rastreio import link_com_origem

HORAS = 7 * 24     # a página mostra as das últimas 48 h; as outras aparecem na busca dela
MAX_OFERTAS = 60


def _data(texto: str):
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def oferta_bio(p: dict, postado_em: str) -> dict:
    preco = (p.get("priceMin") or 0) / 100_000
    desconto = p.get("priceDiscountRate") or 0
    return {
        "id": str(p.get("itemId", "")),
        "nome": (p.get("_nome") or p.get("productName") or "")[:140],
        "preco": round(preco, 2),
        "original": round(preco / (1 - desconto), 2) if 0 < desconto < 1 else round(preco, 2),
        "link": p.get("_link_bio") or link_oferta(p),
        "imagem": imagem_oferta(p),
        "loja": p.get("_loja") or {"aliexpress": "AliExpress", "amazon": "Amazon", "shopee": "Shopee",
                                  "mercadolivre": "Mercado Livre"}.get(
            p.get("fonte"), ""),
        "postado_em": postado_em,
        "menor_dias": p.get("_menor_preco_dias") or 0,
    }


def recentes(log: list, agora: datetime | None = None) -> list:
    """As ofertas (não cupons) das últimas HORAS horas, mais novas primeiro."""
    limite = (agora or datetime.now(timezone.utc)) - timedelta(hours=HORAS)
    saida = []
    for e in reversed(log):
        p = e.get("produto_data")
        quando = _data(e.get("postado_em") or "")
        if not p or not quando or quando < limite or not p.get("priceMin"):
            continue
        saida.append(oferta_bio(p, e["postado_em"]))
        if len(saida) == MAX_OFERTAS:
            break
    return saida


def _com_precos(canal: str, ofertas: list) -> list:
    """Junta as leituras de preço do canal (historico.py), para a página dizer "já vimos por R$ X"."""
    import historico
    caminho = Path(__file__).parent.parent / "channels" / canal / "precos.json"
    produtos = historico.carregar(caminho)["produtos"] if caminho.exists() else {}
    for o in ofertas:
        o["precos"] = produtos.get(o["id"], [])[-30:]
    return ofertas


def atualizar(canal: str, cfg: dict, log: list, novos: list | None = None) -> None:
    try:
        w = vip.worker()
        if not w:
            return
        for p in novos or []:
            if not p.get("_link_bio"):
                p["_link_bio"] = link_com_origem(p, "bio", canal)
        corpo = {"canal": canal, "nome_canal": cfg.get("channel_name", canal),
                 "link_canal": vip._link_canal(cfg), "ofertas": _com_precos(canal, recentes(log))}
        resp = requests.post(f"{w[0]}/bio", json=corpo, timeout=30, headers={"X-Fafito-Secret": w[1]})
        if resp.status_code >= 400:
            print(f"[Bio] Worker respondeu {resp.status_code}: {resp.text[:200]}")
            return
        print(f"[Bio] {resp.json().get('ofertas', 0)} oferta(s) do canal na página {w[0]}/bio")
    except Exception as e:  # noqa: BLE001
        print(f"[Bio] Erro, seguindo sem atualizar a página: {e}")
