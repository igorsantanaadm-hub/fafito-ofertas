"""
aliexpress_fetch.py — Busca produtos na API de afiliados do AliExpress (Portals).

Método aliexpress.affiliate.product.query no gateway api-sg.aliexpress.com/sync,
assinado como o SDK oficial: MD5(secret + chaves ordenadas com valores + secret).
O produto já vem com o link de afiliado (promotion_link), então não precisa
gerar link à parte como na Lomadee.

Secrets: ALIEXPRESS_APP_KEY, ALIEXPRESS_APP_SECRET e ALIEXPRESS_TRACKING_ID.
"""

import hashlib
import os
import time

import requests

from lomadee_fetch import escolher_termos

API_URL = "https://api-sg.aliexpress.com/sync"
APP_KEY = os.getenv("ALIEXPRESS_APP_KEY", "")
APP_SECRET = os.getenv("ALIEXPRESS_APP_SECRET", "")
TRACKING_ID = os.getenv("ALIEXPRESS_TRACKING_ID", "")

TERMOS_POR_EXECUCAO = 3
POR_PAGINA = 50
# Desconto acima disso costuma ser preço "de" inflado
DESCONTO_MAXIMO_CONFIAVEL = 0.85


def configurado() -> bool:
    return bool(APP_KEY and APP_SECRET and TRACKING_ID)


def assinar(secret: str, params: dict) -> str:
    texto = secret + "".join(f"{k}{params[k]}" for k in sorted(params)) + secret
    return hashlib.md5(texto.encode("utf-8")).hexdigest().upper()


def _chamar(metodo: str, **app_params) -> dict:
    sistema = {
        "app_key": APP_KEY,
        "method": metodo,
        "v": "2.0",
        "format": "json",
        "sign_method": "md5",
        "timestamp": str(int(time.time() * 1000)),
    }
    app_params = {k: str(v) for k, v in app_params.items() if v not in (None, "")}
    sistema["sign"] = assinar(APP_SECRET, {**sistema, **app_params})
    resp = requests.post(API_URL, params=sistema, data=app_params, timeout=30)
    resp.raise_for_status()
    corpo = resp.json()
    if "error_response" in corpo:
        erro = corpo["error_response"]
        raise RuntimeError(f"{erro.get('code')} {erro.get('msg')} {erro.get('sub_msg', '')}".strip())
    return corpo


def _num(valor) -> float:
    try:
        return float(str(valor).replace("%", "").replace(",", ".").strip())
    except (TypeError, ValueError):
        return 0.0


def _normalizar(item: dict) -> dict | None:
    link = item.get("promotion_link")
    if not link:
        return None  # sem link de afiliado não gera comissão
    preco = _num(item.get("target_sale_price") or item.get("sale_price"))
    original = _num(item.get("target_original_price") or item.get("original_price")) or preco
    if preco <= 0:
        return None
    desconto = (original - preco) / original if original > preco else 0.0
    if desconto < 0.10 or desconto > DESCONTO_MAXIMO_CONFIAVEL:
        return None
    # evaluate_rate é a % de avaliações positivas ("96.5%"): 100% = 5 estrelas
    aprovacao = _num(item.get("evaluate_rate"))
    vendas = item.get("lastest_volume")
    return {
        "itemId": f"ali-{item.get('product_id')}",
        "productName": str(item.get("product_title") or "")[:100],
        "priceMin": round(preco * 100_000),
        "priceDiscountRate": round(desconto, 4),
        "ratingStar": round(aprovacao / 20, 2) if aprovacao else None,
        "sales": int(_num(vendas)) if vendas not in (None, "") else None,
        "freeShipping": None,
        "offerLink": link,
        "productLink": item.get("product_detail_url") or link,
        "imagem": item.get("product_main_image_url", ""),
        "fonte": "aliexpress",
    }


def buscar_keyword(keyword: str) -> list:
    corpo = _chamar(
        "aliexpress.affiliate.product.query",
        keywords=keyword,
        page_no=1,
        page_size=POR_PAGINA,
        sort="LAST_VOLUME_DESC",
        ship_to_country="BR",
        target_currency="BRL",
        target_language="PT",
        tracking_id=TRACKING_ID,
    )
    resultado = ((corpo.get("aliexpress_affiliate_product_query_response") or {})
                 .get("resp_result") or {})
    if str(resultado.get("resp_code", "200")) != "200":
        raise RuntimeError(f"{resultado.get('resp_code')} {resultado.get('resp_msg')}")
    produtos = (((resultado.get("result") or {}).get("products") or {}).get("product")) or []
    return produtos if isinstance(produtos, list) else [produtos]


def buscar_produtos_aliexpress(termos: list) -> list:
    """Busca alguns termos do canal (em rodízio) e devolve no formato padrão do bot."""
    if not configurado():
        print("[AliExpress] Sem credenciais (ALIEXPRESS_APP_KEY/SECRET/TRACKING_ID), pulando...")
        return []
    if not termos:
        return []
    escolhidos = escolher_termos(termos, TERMOS_POR_EXECUCAO)
    print(f"[AliExpress] Termos desta execução: {', '.join(escolhidos)}")
    vistos, resultado = set(), []
    for termo in escolhidos:
        try:
            itens = buscar_keyword(termo)
        except Exception as e:
            print(f"[AliExpress] Erro ao buscar '{termo}': {e}")
            continue
        normalizados = [n for i in itens if (n := _normalizar(i))]
        print(f"[AliExpress] '{termo}': {len(itens)} encontrados, {len(normalizados)} com desconto")
        for p in normalizados:
            if p["itemId"] not in vistos:
                vistos.add(p["itemId"])
                resultado.append(p)
    return resultado
