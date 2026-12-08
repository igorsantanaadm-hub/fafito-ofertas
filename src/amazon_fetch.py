"""
amazon_fetch.py — Ofertas da Amazon Brasil pela Creators API (sucessora da PA-API 5).

Pronto para ligar: só roda quando existirem os secrets AMAZON_CLIENT_ID e
AMAZON_CLIENT_SECRET (Credential ID e Secret criados em Associados → Ferramentas →
Creators API). Sem eles devolve [] e o canal segue com as outras lojas.

Documentação lida em 27/11/2026 (affiliate-program.amazon.com/creatorsapi/docs):
  - token: OAuth 2.0 client_credentials em api.amazon.com/auth/o2/token
    (credencial versão 3.1 = região NA, que inclui o Brasil); vale 1 hora
  - busca: POST https://creatorsapi.amazon/catalog/v1/searchItems, até 10 itens,
    headers Authorization: Bearer + x-marketplace: www.amazon.com.br
  - limite inicial: 1 requisição por segundo e 8640 por dia
  - o link é o detailPageURL devolvido pela API, sem editar parâmetros
    ("Do not edit any of the URL parameters"), senão a venda não é atribuída
  - quem fica 30 dias sem venda qualificada perde o acesso à API

Termos de busca: termos_amazon do config.yml do canal (senão os termos da Lomadee),
3 por execução em rodízio.
"""

import os
import time

import requests

from lomadee_fetch import escolher_termos

TOKEN_URL = "https://api.amazon.com/auth/o2/token"  # região NA (credencial 3.1): US, CA, MX, BR
API_URL = "https://creatorsapi.amazon/catalog/v1"
MARKETPLACE = "www.amazon.com.br"
PARTNER_TAG = os.getenv("AMAZON_TAG") or "fafito-20"
TERMOS_POR_EXECUCAO = 3
RECURSOS = [
    "images.primary.large",
    "itemInfo.title",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "offersV2.listings.dealDetails",
    "offersV2.listings.isBuyBoxWinner",
]

_token = {"valor": "", "expira": 0.0}
_ultima_chamada = [0.0]


def configurado() -> bool:
    return bool(os.getenv("AMAZON_CLIENT_ID") and os.getenv("AMAZON_CLIENT_SECRET"))


def _access_token() -> str:
    if _token["valor"] and time.time() < _token["expira"] - 60:
        return _token["valor"]
    resp = requests.post(TOKEN_URL, json={
        "grant_type": "client_credentials",
        "client_id": os.environ["AMAZON_CLIENT_ID"],
        "client_secret": os.environ["AMAZON_CLIENT_SECRET"],
        "scope": "creatorsapi::default",
    }, timeout=20)
    resp.raise_for_status()
    dados = resp.json()
    _token["valor"] = dados["access_token"]
    _token["expira"] = time.time() + int(dados.get("expires_in", 3600))
    return _token["valor"]


def _chamar(operacao: str, corpo: dict, tag: str = "") -> dict:
    # Limite inicial da conta: 1 requisição por segundo
    espera = 1.1 - (time.time() - _ultima_chamada[0])
    if espera > 0:
        time.sleep(espera)
    _ultima_chamada[0] = time.time()
    resp = requests.post(
        f"{API_URL}/{operacao}",
        headers={"Authorization": f"Bearer {_access_token()}", "Content-Type": "application/json",
                 "x-marketplace": MARKETPLACE},
        json={"partnerTag": tag or PARTNER_TAG, "marketplace": MARKETPLACE, **corpo},
        timeout=30,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"{operacao} respondeu {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def _melhor_oferta(item: dict) -> dict | None:
    listagens = (item.get("offersV2") or {}).get("listings") or []
    vencedoras = [l for l in listagens if l.get("isBuyBoxWinner")]
    return (vencedoras or listagens or [None])[0]


def _normalizar(item: dict) -> dict | None:
    oferta = _melhor_oferta(item)
    link = item.get("detailPageURL")
    if not oferta or not link:
        return None
    if ((oferta.get("availability") or {}).get("type") or "IN_STOCK") != "IN_STOCK":
        return None
    preco_info = oferta.get("price") or {}
    preco = (preco_info.get("money") or {}).get("amount")
    original = ((preco_info.get("savingBasis") or {}).get("money") or {}).get("amount")
    if not preco:
        return None
    original = original if original and original > preco else preco
    desconto = (original - preco) / original if original > preco else 0.0
    titulo = ((item.get("itemInfo") or {}).get("title") or {}).get("displayValue") or ""
    imagem = (((item.get("images") or {}).get("primary") or {}).get("large") or {}).get("url", "")
    oferta_relampago = bool(oferta.get("dealDetails"))
    return {
        "itemId": f"amz-{item.get('asin')}",  # mesmo id do posta-manual: não repete
        "productName": titulo[:100],
        "priceMin": round(preco * 100_000),
        "priceDiscountRate": round(desconto, 4),
        "ratingStar": None,
        "sales": None,
        "freeShipping": None,
        "offerLink": link,
        "productLink": link,
        "imagem": imagem,
        "fonte": "amazon",
        "ofertaRelampago": oferta_relampago,
    }


def buscar_produtos_amazon(termos: list, cfg: dict | None = None) -> list:
    """Ofertas da Amazon para os termos da vez; [] sem credenciais ou em erro."""
    if not configurado():
        print("[Amazon] Sem credenciais da Creators API (AMAZON_CLIENT_ID/SECRET), pulando...")
        return []
    cfg = cfg or {}
    termos = escolher_termos(cfg.get("termos_amazon") or termos, TERMOS_POR_EXECUCAO)
    desconto_minimo = int(cfg.get("min_discount_pct", 20))
    # amazon_tag no config.yml: ID de rastreamento só deste canal (criado antes no painel do
    # Associados), para ver as vendas por canal no relatório da Amazon. Sem ele, fafito-20.
    tag = str(cfg.get("amazon_tag") or "").strip() or PARTNER_TAG
    print(f"[Amazon] Termos desta execução: {', '.join(termos)}")
    produtos, vistos = [], set()
    for termo in termos:
        try:
            dados = _chamar("searchItems", {
                "keywords": termo,
                "itemCount": 10,
                "minSavingPercent": max(desconto_minimo, 1),
                "condition": "New",
                "resources": RECURSOS,
            }, tag)
        except Exception as e:
            print(f"[Amazon] '{termo}': erro na busca: {e}")
            continue
        itens = (dados.get("searchResult") or {}).get("items") or []
        novos = [dict(p, _sub_id=tag) for p in (_normalizar(i) for i in itens) if p and p["itemId"] not in vistos]
        vistos.update(p["itemId"] for p in novos)
        produtos += novos
        print(f"[Amazon] '{termo}': {len(itens)} encontrados, {len(novos)} com desconto")
    return produtos
