"""
aliexpress_fetch.py — Busca produtos na API de afiliados do AliExpress (Portals).

Gateway api-sg.aliexpress.com/sync, assinado como o SDK oficial:
MD5(secret + chaves ordenadas com valores + secret). O produto já vem com o
link de afiliado (promotion_link), então não precisa gerar link à parte.

Cada execução faz, para o canal:
  1. aliexpress.affiliate.product.query — 3 termos em rodízio (mais vendidos primeiro)
  2. aliexpress.affiliate.hotproduct.query — 1 termo, comissão maior (só com aliexpress_hot)
  3. aliexpress.affiliate.featuredpromo.products.get — 1 promoção oficial
     (Black Friday, Cyber Monday, enviados do Brasil), só quando o canal tem categorias

Opções do config.yml do canal (todas opcionais):
  termos_aliexpress          termos próprios (em inglês o buscador acha mais)
  aliexpress_categorias      IDs de categoria do AliExpress (ver diagnostico_aliexpress.py)
  aliexpress_preco_minimo    abaixo disso não posta (padrão R$ 15: bugiganga rende centavos)
  aliexpress_entrega_dias    3, 5, 7 ou 10 — no diagnóstico de 23/11 não mudou o resultado
  aliexpress_hot             true liga os hot products (a conta ainda não tem permissão)
  aliexpress_promocoes       trechos de nome das promoções aceitas (padrão: PROMOCOES_PADRAO)
  aliexpress_tracking_id     tracking ID só deste canal (crie antes no portal de afiliados), para
                             ver a comissão do canal na métrica; sem ele, ALIEXPRESS_TRACKING_ID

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
PRECO_MINIMO_PADRAO = 15.0
# Desconto acima disso costuma ser preço "de" inflado
DESCONTO_MAXIMO_CONFIAVEL = 0.85
# Promoções oficiais aceitas (trecho do nome). "ShipFromBR" = enviado do Brasil,
# chega rápido. A lista da API tem promoções de dezenas de países (UK, US, Polônia...).
PROMOCOES_PADRAO = ["Black/Super Friday", "Cyber Monday", "ShipFromBR"]

# Parâmetros que toda busca de produto leva
_BASE = dict(ship_to_country="BR", target_currency="BRL", target_language="PT")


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


def _resultado(corpo: dict, chave: str) -> dict:
    """Desembrulha {chave: {resp_result: {resp_code, result}}}; erro vira exceção."""
    resp = (corpo.get(chave) or {}).get("resp_result") or {}
    if str(resp.get("resp_code", "200")) != "200":
        raise RuntimeError(f"{resp.get('resp_code')} {resp.get('resp_msg')}")
    return resp.get("result") or {}


def _lista_produtos(resultado: dict) -> list:
    produtos = ((resultado.get("products") or {}).get("product")) or []
    return produtos if isinstance(produtos, list) else [produtos]


def _num(valor) -> float:
    try:
        return float(str(valor).replace("%", "").replace(",", ".").strip())
    except (TypeError, ValueError):
        return 0.0


def video_oficial(url) -> str:
    """URL do vídeo do anúncio, só https e só dos servidores do próprio AliExpress/Alibaba
    (nunca vídeo de terceiros)."""
    url = str(url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    host = url.split("/")[2].lower() if url.startswith("https://") and url.count("/") >= 3 else ""
    oficiais = ("aliexpress-media.com", "aliexpress.com", "alicdn.com", "taobao.com", "alibaba.com", "aliyuncs.com")
    return url if any(host == d or host.endswith("." + d) for d in oficiais) else ""


def _normalizar(item: dict, preco_minimo: float = PRECO_MINIMO_PADRAO) -> dict | None:
    link = item.get("promotion_link")
    if not link:
        return None  # sem link de afiliado não gera comissão
    preco = _num(item.get("target_sale_price") or item.get("sale_price"))
    original = _num(item.get("target_original_price") or item.get("original_price")) or preco
    if preco <= 0 or preco < preco_minimo:
        return None
    desconto = (original - preco) / original if original > preco else 0.0
    if desconto < 0.10 or desconto > DESCONTO_MAXIMO_CONFIAVEL:
        return None
    # evaluate_rate é a % de avaliações positivas ("96.5%"): 100% = 5 estrelas
    aprovacao = _num(item.get("evaluate_rate"))
    vendas = item.get("lastest_volume")
    # Comissão: a de "hot product" vale quando existe (é maior)
    comissoes = [_num(item.get(k)) for k in ("hot_product_commission_rate", "commission_rate")]
    comissao = max(comissoes) if any(comissoes) else None
    return {
        "itemId": f"ali-{item.get('product_id')}",
        "productName": str(item.get("product_title") or "")[:100],
        "priceMin": round(preco * 100_000),
        "priceDiscountRate": round(desconto, 4),
        "ratingStar": round(aprovacao / 20, 2) if aprovacao else None,
        "sales": int(_num(vendas)) if vendas not in (None, "") else None,
        "freeShipping": None,
        "comissao": comissao,  # % (ex.: 7.0); entra no score
        "offerLink": link,
        "productLink": item.get("product_detail_url") or link,
        "imagem": item.get("product_main_image_url", ""),
        # vídeo oficial do anúncio (campo "product_video_url" da API de afiliados); "" se não tiver
        "video": video_oficial(item.get("product_video_url")),
        "fonte": "aliexpress",
    }


def buscar_keyword(keyword: str, categorias: str = "", entrega_dias=None,
                   metodo: str = "aliexpress.affiliate.product.query", tracking: str = "") -> list:
    """Uma página de 50 produtos (mais vendidos primeiro) para um termo."""
    chave = metodo.replace(".", "_") + "_response"
    corpo = _chamar(metodo, keywords=keyword, category_ids=categorias,
                    delivery_days=entrega_dias, page_no=1, page_size=POR_PAGINA,
                    sort="LAST_VOLUME_DESC", tracking_id=tracking or TRACKING_ID, **_BASE)
    return _lista_produtos(_resultado(corpo, chave))


def listar_promocoes() -> list:
    """Promoções oficiais em destaque (nome, descrição, nº de produtos)."""
    corpo = _chamar("aliexpress.affiliate.featuredpromo.get")
    promos = ((_resultado(corpo, "aliexpress_affiliate_featuredpromo_get_response")
               .get("promos") or {}).get("promo")) or []
    return promos if isinstance(promos, list) else [promos]


def buscar_promocao(nome_promo: str, categoria: str, tracking: str = "") -> list:
    corpo = _chamar("aliexpress.affiliate.featuredpromo.products.get",
                    promotion_name=nome_promo, category_id=categoria,
                    page_no=1, page_size=POR_PAGINA, sort="LAST_VOLUME_DESC",
                    tracking_id=tracking or TRACKING_ID, country="BR",
                    target_currency="BRL", target_language="PT")
    return _lista_produtos(_resultado(corpo, "aliexpress_affiliate_featuredpromo_products_get_response"))


def detalhar(ids: list, tracking: str = "") -> list:
    """Produtos pelo código (até 20), como a API devolve. [] quando nenhum está mais à venda."""
    corpo = _chamar("aliexpress.affiliate.productdetail.get", product_ids=",".join(ids[:20]),
                    target_currency="BRL", target_language="PT", country="BR",
                    tracking_id=tracking or TRACKING_ID)
    chave = "aliexpress_affiliate_productdetail_get_response"
    resp = (corpo.get(chave) or {}).get("resp_result") or {}
    if str(resp.get("resp_code")) == "405":  # "The result is empty"
        return []
    if not resp:
        raise RuntimeError("resposta sem resultado")
    return _lista_produtos(_resultado(corpo, chave))


def _opcoes(cfg: dict | None) -> dict:
    cfg = cfg or {}
    categorias = cfg.get("aliexpress_categorias") or []
    return {
        "categorias": ",".join(str(c) for c in categorias),
        "preco_minimo": float(cfg.get("aliexpress_preco_minimo", PRECO_MINIMO_PADRAO)),
        "entrega_dias": cfg.get("aliexpress_entrega_dias"),
        "hot": bool(cfg.get("aliexpress_hot", False)),
        "promocoes": cfg.get("aliexpress_promocoes") or PROMOCOES_PADRAO,
        "tracking": str(cfg.get("aliexpress_tracking_id") or "").strip() or TRACKING_ID,
    }


def buscar_produtos_aliexpress(termos: list, cfg: dict | None = None) -> list:
    """
    Busca o canal no AliExpress e devolve no formato padrão do bot. Cada produto
    leva "_termo" (de onde veio), para o main.py não postar vários da mesma busca.
    """
    if not configurado():
        print("[AliExpress] Sem credenciais (ALIEXPRESS_APP_KEY/SECRET/TRACKING_ID), pulando...")
        return []
    if not termos:
        return []
    op = _opcoes(cfg)
    escolhidos = escolher_termos(termos, TERMOS_POR_EXECUCAO)
    print(f"[AliExpress] Termos desta execução: {', '.join(escolhidos)}"
          + (f" | categorias {op['categorias']}" if op["categorias"] else "")
          + (f" | entrega até {op['entrega_dias']} dias" if op["entrega_dias"] else ""))

    vistos, resultado = set(), []

    def juntar(itens: list, origem: str, termo: str):
        normalizados = [n for i in itens if (n := _normalizar(i, op["preco_minimo"]))]
        for p in normalizados:
            if p["itemId"] not in vistos:
                vistos.add(p["itemId"])
                p["_termo"] = termo
                p["_sub_id"] = op["tracking"]  # a métrica soma a comissão por tracking ID
                resultado.append(p)
        print(f"[AliExpress] {origem}: {len(itens)} encontrados, {len(normalizados)} com desconto "
              f"e acima de R$ {op['preco_minimo']:.0f}")

    def buscar(termo: str, metodo: str) -> list:
        itens = buscar_keyword(termo, op["categorias"], op["entrega_dias"], metodo, op["tracking"])
        if not itens and (op["categorias"] or op["entrega_dias"]):
            # Categoria ou prazo apertado demais para este termo: tenta sem eles
            itens = buscar_keyword(termo, metodo=metodo, tracking=op["tracking"])
        return itens

    # 1. Busca normal, 3 termos
    for termo in escolhidos:
        try:
            juntar(buscar(termo, "aliexpress.affiliate.product.query"), f"'{termo}'", termo)
        except Exception as e:
            print(f"[AliExpress] Erro ao buscar '{termo}': {e}")

    # 2. Hot products (comissão maior), 1 termo. Desligado por padrão: no
    # diagnóstico de 23/11 a conta respondeu "InsufficientPermission" para ele.
    if op["hot"]:
        termo_hot = escolhidos[0]
        try:
            juntar(buscar(termo_hot, "aliexpress.affiliate.hotproduct.query"),
                   f"comissão alta '{termo_hot}'", termo_hot)
        except Exception as e:
            print(f"[AliExpress] Hot products indisponível: {e}")

    # 3. Promoção oficial em destaque, só com categoria (sem ela traz qualquer nicho).
    # Só as promoções que servem para o Brasil (a lista tem dezenas de outros países).
    if op["categorias"]:
        try:
            promos = [p for p in listar_promocoes() if p.get("promo_name")
                      and any(x.lower() in p["promo_name"].lower() for x in op["promocoes"])]
            if promos:
                promo = escolher_termos(promos, 1)[0]
                nome = promo["promo_name"]
                categoria = op["categorias"].split(",")[0]
                juntar(buscar_promocao(nome, categoria, op["tracking"]), f"promoção '{nome}'", f"promo:{nome}")
        except Exception as e:
            print(f"[AliExpress] Promoções indisponíveis: {e}")

    return resultado
