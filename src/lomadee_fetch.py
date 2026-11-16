"""
lomadee_fetch.py — Busca produtos na API nova da Lomadee (api.lomadee.com.br)

Docs: https://docs.lomadee.com.br/api-reference/introduction

Autenticação: header x-api-key (secret LOMADEE_SOURCE_ID ou LOMADEE_API_KEY).
A API antiga (api.lomadee.com/v3 + sourceId) foi desativada.

Fluxo:
  1. buscar_produtos_lomadee(canal)  → GET /affiliate/products (busca por palavra-chave)
  2. gerar_link_afiliado(produto)    → POST /affiliate/shortener/url (link rastreado)
     Chamado só para os produtos que serão postados, para poupar requisições
     (limite: 60 requisições por minuto).
"""

import os
import requests

LOMADEE_API = "https://api.lomadee.com.br"
# Os workflows ainda passam o secret com o nome antigo (LOMADEE_SOURCE_ID);
# basta colocar a chave nova nele. LOMADEE_API_KEY também é aceito.
LOMADEE_API_KEY = os.getenv("LOMADEE_API_KEY") or os.getenv("LOMADEE_SOURCE_ID", "")

# Desconto acima disso costuma ser erro de cadastro ("de R$ 9.999 por R$ 99")
DESCONTO_MAXIMO_CONFIAVEL = 0.85

CANAL_PARA_KEYWORDS = {
    "tech":   ["smartphone", "notebook", "headphone", "smart tv", "tablet"],
    "pet":    ["ração cachorro", "ração gato", "petisco pet", "brinquedo pet"],
    "beleza": ["perfume", "shampoo", "creme hidratante", "maquiagem", "protetor solar"],
    "casa":   ["panela", "organizador", "luminária", "tapete", "cama"],
    "moda":   ["tênis", "camiseta", "mochila", "calça jeans", "bolsa"],
}


def _headers() -> dict:
    return {
        "x-api-key": LOMADEE_API_KEY,
        "Content-Type": "application/json",
        "User-Agent": "FafitoOfertas/1.0",
    }


def buscar_produtos_lomadee(canal: str, limit: int = 25) -> list:
    """Busca produtos por palavra-chave e devolve no formato padrão do bot."""
    if not LOMADEE_API_KEY:
        print("[Lomadee] Chave da API não configurada (secret LOMADEE_SOURCE_ID), pulando...")
        return []

    keywords = CANAL_PARA_KEYWORDS.get(canal, [])
    if not keywords:
        return []

    todos = []
    for keyword in keywords:
        try:
            resp = requests.get(
                f"{LOMADEE_API}/affiliate/products",
                params={
                    "search": keyword,
                    "isAvailable": "true",
                    "limit": max(1, min(limit, 100)),
                    "page": 1,
                },
                timeout=20,
                headers=_headers(),
            )
            if resp.status_code in (401, 403):
                print(f"[Lomadee] Chave recusada ({resp.status_code}): {resp.text[:200]}")
                break  # não adianta tentar as outras palavras
            resp.raise_for_status()
            itens = resp.json().get("data", [])
            normalizados = [n for item in itens if (n := _normalizar_produto(item))]
            print(f"[Lomadee] '{keyword}': {len(itens)} encontrados, {len(normalizados)} com desconto")
            todos.extend(normalizados)
        except Exception as e:
            print(f"[Lomadee] Erro ao buscar '{keyword}': {e}")

    # Remove duplicatas por ID
    vistos = set()
    resultado = []
    for p in todos:
        if p["itemId"] not in vistos:
            vistos.add(p["itemId"])
            resultado.append(p)

    return resultado


def _melhor_preco(item: dict):
    """Entre as variações disponíveis do produto, devolve (preço, preço original) da mais barata, em centavos."""
    melhor = None
    for opcao in item.get("options") or []:
        if opcao.get("available") is False:
            continue
        for pr in opcao.get("pricing") or []:
            preco = pr.get("price") or 0
            original = pr.get("listPrice") or preco
            if preco > 0 and (melhor is None or preco < melhor[0]):
                melhor = (preco, original)
    return melhor


def _normalizar_produto(item: dict) -> dict | None:
    if item.get("available") is False or not item.get("url"):
        return None

    precos = _melhor_preco(item)
    if not precos:
        return None
    preco, preco_original = precos

    desconto = 0.0
    if preco_original > preco:
        desconto = (preco_original - preco) / preco_original

    if desconto < 0.10 or desconto > DESCONTO_MAXIMO_CONFIAVEL:
        return None

    imagens = item.get("images") or []
    imagem = imagens[0].get("url", "") if imagens else ""

    return {
        "itemId": f"lmd-{item.get('_id') or item.get('id', '')}",
        "productName": (item.get("name") or "")[:100],
        "priceMin": preco * 1000,   # centavos → formato da Shopee (reais × 100000)
        "priceDiscountRate": round(desconto, 4),
        # A Lomadee não informa nota, vendas nem frete: None = "sem informação".
        # O curator ignora esses critérios em vez de dar nota baixa.
        "ratingStar": None,
        "sales": None,
        "freeShipping": None,
        "offerLink": "",            # preenchido por gerar_link_afiliado()
        "productLink": item["url"],
        "imagem": imagem,
        "fonte": "lomadee",
        "_lomadee_org": item.get("organizationId", ""),
    }


def gerar_link_afiliado(produto: dict) -> str:
    """
    Gera o link rastreado (encurtado) do produto na Lomadee.
    Devolve "" se não conseguir; nesse caso o produto não deve ser postado,
    porque o link comum da loja não gera comissão.
    """
    try:
        resp = requests.post(
            f"{LOMADEE_API}/affiliate/shortener/url",
            json={
                "organizationId": produto.get("_lomadee_org", ""),
                "type": "Custom",
                "url": produto.get("productLink", ""),
            },
            timeout=20,
            headers=_headers(),
        )
        resp.raise_for_status()
        canais = resp.json()
        if isinstance(canais, dict):
            canais = canais.get("data", [canais])
        for canal in canais:
            urls = canal.get("shortUrls") or []
            if urls:
                return urls[0]
            if canal.get("message"):
                print(f"[Lomadee] Link bloqueado: {canal['message']}")
    except Exception as e:
        print(f"[Lomadee] Erro ao gerar link de afiliado: {e}")
    return ""
