"""
ml_fetch.py — Busca produtos no Mercado Livre com desconto

Usa a API pública do ML (sem autenticação) para buscar itens por categoria
com filtro de desconto. Gera links de afiliado com o padrão do programa
de criadores do ML.

Categorias MLB úteis:
  MLB1648  → Tecnologia (Eletrônicos)
  MLB1182  → Celulares e Telefones
  MLB1051  → Informática
  MLB1246  → TV e Vídeo
  MLB1144  → Pet Shop
  MLB1246  → Casa e Jardim (MLB1574)
  MLB1430  → Beleza e Cuidado Pessoal
  MLB1483  → Roupas e Acessórios (Moda)
"""

import os
import requests
import time

ML_API = "https://api.mercadolibre.com"
# Afiliado do Mercado Livre: etiqueta (matt_word) e código da conta (matt_tool),
# conferidos em 26-27/11 pelo link meli.la do painel e por um clique de teste.
ML_MATT_WORD = os.getenv("ML_MATT_WORD") or "fafito"
ML_MATT_TOOL = os.getenv("ML_MATT_TOOL") or "65165545"

# Mapeamento canal → categoria MLB
CANAL_PARA_CATEGORIA = {
    "tech":    "MLB1648",   # Eletrônicos
    "pet":     "MLB1144",   # Pet Shop
    "beleza":  "MLB1430",   # Beleza e Cuidado Pessoal
    "casa":    "MLB1574",   # Casa e Jardim
    "moda":    "MLB1483",   # Roupas e Acessórios
}


def buscar_produtos_ml(canal: str, limit: int = 50) -> list:
    """
    Busca itens no ML por categoria com filtro de desconto.
    Retorna lista no formato padrão do bot.
    """
    categoria_id = CANAL_PARA_CATEGORIA.get(canal)
    if not categoria_id:
        print(f"[ML] Categoria não mapeada para canal '{canal}'")
        return []

    params = {
        "category": categoria_id,
        "sort": "relevance",
        "limit": min(limit, 50),
        "offset": 0,
        # Filtra apenas itens com desconto
        "discount": "10-100",
    }

    try:
        resp = requests.get(
            f"{ML_API}/sites/MLB/search",
            params=params,
            timeout=15,
            headers={"User-Agent": "FafitoOfertas/1.0"},
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"[ML] Erro na busca: {e}")
        return []

    resultados = data.get("results", [])
    print(f"[ML] {len(resultados)} produtos encontrados na categoria {categoria_id}")

    produtos = []
    for item in resultados:
        produto = _normalizar_item(item, canal)
        if produto:
            produtos.append(produto)

    return produtos


def _normalizar_item(item: dict, canal: str) -> dict | None:
    """Converte item do ML para o formato padrão do bot."""
    preco = item.get("price")
    preco_original = item.get("original_price") or preco
    if not preco or not preco_original:
        return None

    desconto = 0.0
    if preco_original > 0 and preco_original > preco:
        desconto = (preco_original - preco) / preco_original

    # Mínimo 10% de desconto para ser relevante
    if desconto < 0.10:
        return None

    frete_gratis = any(
        m.get("free_shipping") for m in item.get("shipping", {}).get("methods", [])
    ) or item.get("shipping", {}).get("free_shipping", False)

    # Gera link de afiliado (padrão do programa Criadores ML)
    link_base = item.get("permalink", "")
    link = _gerar_link_afiliado(link_base)

    # Avaliação e vendas
    rating = item.get("seller", {}).get("seller_reputation", {}).get("transactions", {})
    rating_star = 4.0  # ML não expõe rating diretamente na busca

    # Tenta pegar reviews se disponível
    reviews = item.get("reviews", {})
    if reviews.get("rating_average"):
        rating_star = float(reviews["rating_average"])

    vendas = item.get("sold_quantity", 0)

    return {
        "itemId": item.get("id", ""),
        "productName": item.get("title", "")[:100],
        "priceMin": int(preco * 100_000),          # mesmo formato da Shopee (÷100000)
        "priceDiscountRate": round(desconto, 4),
        "ratingStar": rating_star,
        "sales": vendas,
        "freeShipping": frete_gratis,
        "offerLink": link,
        "productLink": link,
        "imagem": item.get("thumbnail", ""),
        "fonte": "mercadolivre",
    }


def link_afiliado_ml(url: str) -> str:
    """Link do produto sem os parâmetros de rastreio da navegação, com a etiqueta
    de afiliado: ...?matt_word=fafito&matt_tool=65165545 (clique contou no painel em 27/11)."""
    if not url:
        return url
    base = url.split("#")[0].split("?")[0]
    return f"{base}?matt_word={ML_MATT_WORD}&matt_tool={ML_MATT_TOOL}"


def _gerar_link_afiliado(url: str) -> str:
    return link_afiliado_ml(url)
