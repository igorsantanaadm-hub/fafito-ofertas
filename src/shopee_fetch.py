import os
import json
import requests
from utils import sign_request

APP_ID = os.environ.get("SHOPEE_APP_ID", "")
SECRET = os.environ.get("SHOPEE_APP_SECRET", "")
API_URL = "https://open-api.affiliate.shopee.com.br/graphql"

QUERY = """
query {
  productOfferV2(productCatId: CATEGORIA, limit: LIMITE, sortType: 2) {
    nodes {
      itemId
      productName
      priceMin
      priceMax
      priceDiscountRate
      ratingStar
      sales
      imageUrl
      productLink
      offerLink
      commissionRate
      shopName
    }
  }
}
"""


def fetch_products(category_id: int, limit: int = 50) -> list:
    """Busca produtos na Shopee Affiliate API pelo ID de categoria."""
    # Números direto na consulta: a API recusa variável com tipo diferente do que ela espera
    query = QUERY.replace("CATEGORIA", str(int(category_id))).replace("LIMITE", str(int(limit)))
    body = json.dumps({"query": query})
    path = "/graphql"
    headers = sign_request(APP_ID, SECRET, path, body)

    resp = requests.post(API_URL, headers=headers, data=body, timeout=30)
    resp.raise_for_status()

    data = resp.json()

    # Conta ou API ainda não aprovada (ou erro na consulta): não posta nada da
    # Shopee. Antes caía nos produtos de teste, que foram postados com link falso.
    if data.get("errors"):
        print(f"[Shopee] Erro da API: {str(data['errors'])[:300]}")
    if not data.get("data") or not (data["data"].get("productOfferV2") or {}).get("nodes"):
        print(f"[Shopee] Resposta sem produtos (conta/API pendente?): {str(data)[:300]}")
        return []

    nodes = data["data"]["productOfferV2"]["nodes"]
    produtos = [n for item in nodes if (n := _normalizar(item))]
    print(f"[Shopee] {len(nodes)} encontrados, {len(produtos)} válidos")
    return produtos


BUSCA = """
query {
  productOfferV2(keyword: TERMO, limit: LIMITE, sortType: 2) {
    nodes {
      itemId
      productName
      priceMin
      priceMax
      priceDiscountRate
      ratingStar
      sales
      imageUrl
      productLink
      offerLink
      commissionRate
      shopName
    }
  }
}
"""
TERMOS_POR_EXECUCAO = 3


def buscar_produtos_shopee(termos: list, cfg: dict | None = None, limite: int = 20) -> list:
    """Busca na Shopee pelos termos do canal (a busca por categoria deu "System Error" no Brasil).
    Cada produto leva "_termo", para o main.py não postar vários da mesma busca."""
    if not (APP_ID and SECRET) or not termos:
        return []
    from lomadee_fetch import escolher_termos
    escolhidos = escolher_termos(list(termos), TERMOS_POR_EXECUCAO)
    print(f"[Shopee] Termos desta execução: {', '.join(escolhidos)}")
    vistos, saida = set(), []
    for termo in escolhidos:
        consulta = BUSCA.replace("TERMO", json.dumps(str(termo))).replace("LIMITE", str(int(limite)))
        body = json.dumps({"query": consulta})
        try:
            resp = requests.post(API_URL, headers=sign_request(APP_ID, SECRET, "/graphql", body), data=body, timeout=30)
            data = resp.json()
        except (requests.RequestException, ValueError) as e:
            print(f"[Shopee] '{termo}': erro {e}")
            continue
        if data.get("errors"):
            print(f"[Shopee] '{termo}': {str(data['errors'])[:200]}")
            continue
        nodes = ((data.get("data") or {}).get("productOfferV2") or {}).get("nodes") or []
        validos = [n for item in nodes if (n := _normalizar(item))]
        for p in validos:
            if p["itemId"] not in vistos:
                vistos.add(p["itemId"])
                p["_termo"] = termo
                saida.append(p)
        print(f"[Shopee] '{termo}': {len(nodes)} encontrados, {len(validos)} válidos")
    return saida


def detalhar(loja_id: str, item_id: str) -> dict | None:
    """O produto como a API devolve agora; None se não está mais à venda. Erro vira exceção."""
    consulta = ("query { productOfferV2(shopId: %d, itemId: %d, limit: 1) { nodes { itemId productName imageUrl priceMin "
                "priceMax priceDiscountRate offerLink } } }" % (int(loja_id), int(item_id)))
    body = json.dumps({"query": consulta})
    resp = requests.post(API_URL, headers=sign_request(APP_ID, SECRET, "/graphql", body), data=body, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    oferta = (data.get("data") or {}).get("productOfferV2")
    if data.get("errors") or not oferta:
        raise RuntimeError(str(data.get("errors") or "resposta sem dados")[:200])
    return next((n for n in oferta.get("nodes") or [] if str(n.get("itemId")) == str(int(item_id))), None)


def link_com_subids(url_produto: str, subids: list) -> str:
    """Link de afiliado com sub-IDs (generateShortLink), para separar a comissão por canal e origem.
    '' sem credenciais ou em erro (aí fica o offerLink da busca, que também comissiona)."""
    if not (APP_ID and SECRET and url_produto):
        return ""
    import re
    subs = [re.sub(r"[^A-Za-z0-9]", "", str(x))[:20] for x in subids if x][:5]
    consulta = ("mutation { generateShortLink(input: {originUrl: %s, subIds: %s}) { shortLink } }"
                % (json.dumps(url_produto), json.dumps(subs)))
    body = json.dumps({"query": consulta})
    try:
        resp = requests.post(API_URL, headers=sign_request(APP_ID, SECRET, "/graphql", body), data=body, timeout=20)
        return (((resp.json().get("data") or {}).get("generateShortLink") or {}).get("shortLink")) or ""
    except (requests.RequestException, ValueError, AttributeError) as e:
        print(f"[Shopee] Sem link com sub-ID: {e}")
        return ""


def _num(valor) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def _normalizar(item: dict) -> dict | None:
    """
    Converte para o formato interno do bot (o mesmo do mock):
    priceMin em reais × 100000, priceDiscountRate de 0 a 1, ratingStar número.
    A API da Shopee devolve preço como texto em reais ("189.90") e desconto
    em porcentagem (37). Conferir no primeiro log real com a conta aprovada.
    """
    if not item.get("offerLink"):
        return None  # sem link de afiliado não gera comissão
    preco = item.get("priceMin")
    if isinstance(preco, str):
        preco = round(_num(preco) * 100_000)
    desconto = _num(item.get("priceDiscountRate"))
    if desconto > 1:
        desconto = desconto / 100
    rating = item.get("ratingStar")
    comissao = _num(item.get("commissionRate"))
    if 0 < comissao < 1:
        comissao *= 100  # a API manda fração ("0.08"); o score usa % (8.0)
    return {
        **item,
        "itemId": f"shp-{item.get('itemId')}",
        "priceMin": preco or 0,
        "priceDiscountRate": round(desconto, 4),
        "ratingStar": _num(rating) if rating not in (None, "") else None,
        "sales": int(_num(item.get("sales"))) if item.get("sales") is not None else None,
        "comissao": round(comissao, 1) if comissao else None,
        "fonte": "shopee",
    }


# --- Mock para testar sem aprovacao da Shopee ---
def fetch_products_mock(category_id: int, limit: int = 50) -> list:
    """Retorna dados mockados para testar o pipeline sem API real."""
    return [
        {
            "itemId": "1001",
            "productName": "Fone Bluetooth JBL Tune 510BT",
            "priceMin": 18900000,   # R$ 189,00 (em centavos x 100000)
            "priceMax": 18900000,
            "priceDiscountRate": 0.37,
            "ratingStar": 4.8,
            "sales": 15000,
            "imageUrl": "https://example.com/img1.jpg",
            "productLink": "https://shopee.com.br/produto/1001",
            "offerLink": "https://shope.ee/mock1",
            "freeShipping": True,
        },
        {
            "itemId": "1002",
            "productName": "SSD Kingston 480GB SATA III",
            "priceMin": 22000000,
            "priceMax": 22000000,
            "priceDiscountRate": 0.45,
            "ratingStar": 4.7,
            "sales": 8200,
            "imageUrl": "https://example.com/img2.jpg",
            "productLink": "https://shopee.com.br/produto/1002",
            "offerLink": "https://shope.ee/mock2",
            "freeShipping": True,
        },
        {
            "itemId": "1003",
            "productName": "Cabo USB-C 2m Anker",
            "priceMin": 4500000,
            "priceMax": 4500000,
            "priceDiscountRate": 0.25,
            "ratingStar": 4.6,
            "sales": 320,
            "imageUrl": "https://example.com/img3.jpg",
            "productLink": "https://shopee.com.br/produto/1003",
            "offerLink": "https://shope.ee/mock3",
            "freeShipping": False,
        },
    ]
