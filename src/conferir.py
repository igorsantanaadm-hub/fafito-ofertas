"""
conferir.py — Confere na loja o preço de uma oferta antes do repost no canal Geral.

O Geral reposta com o que ficou no log do canal de nicho, às vezes horas depois. Antes de sair:
  - AliExpress e Shopee: pergunta o preço de agora na API oficial. Acabou, subiu ou perdeu o
    desconto → não sai. Baixou → sai com o preço novo.
  - Amazon, Lomadee e API fora do ar: não dá para perguntar, então só sai post recente
    (horas_sem_conferir no config.yml do Geral, padrão 6).

Ideia trazida do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT, src/lib/veredito.ts).
"""

import re
from datetime import datetime, timezone

HORAS_SEM_CONFERIR = 6


class _Acabou(Exception):
    pass


def _aliexpress(p: dict) -> dict | None:
    import aliexpress_fetch as ali
    if not ali.configurado():
        return None
    pid = str(p["itemId"]).removeprefix("ali-")
    item = next((i for i in ali.detalhar([pid]) if str(i.get("product_id")) == pid), None)
    if not item:
        raise _Acabou
    preco = ali._num(item.get("target_sale_price") or item.get("sale_price"))
    original = ali._num(item.get("target_original_price") or item.get("original_price"))
    return {"preco": preco, "desconto": (original - preco) / original if original > preco > 0 else 0.0}


def _shopee(p: dict) -> dict | None:
    import shopee_fetch as shp
    m = re.search(r"/product/(\d+)/(\d+)|-i\.(\d+)\.(\d+)", str(p.get("productLink") or ""))
    if not m or not (shp.APP_ID and shp.SECRET):
        return None
    item = shp.detalhar(m.group(1) or m.group(3), m.group(2) or m.group(4))
    if not item:
        raise _Acabou
    atual = shp._normalizar(dict(item, offerLink=item.get("offerLink") or "-"))
    return {"preco": atual["priceMin"] / 100_000, "desconto": atual["priceDiscountRate"]}


_LOJAS = {"aliexpress": _aliexpress, "shopee": _shopee}


def _reais(v: float) -> str:
    from identidade import reais
    return reais(v)


def _horas(postado_em: str, agora: datetime) -> float:
    try:
        d = datetime.fromisoformat(str(postado_em).replace("Z", "+00:00"))
    except ValueError:
        return float("inf")
    return (agora - (d if d.tzinfo else d.replace(tzinfo=timezone.utc))).total_seconds() / 3600


def conferir(p: dict, postado_em: str = "", horas_max: float = HORAS_SEM_CONFERIR,
             agora: datetime | None = None) -> tuple[dict | None, str]:
    """(produto para postar, o que aconteceu). Produto None = não repostar. Nunca muda o `p` recebido."""
    loja = _LOJAS.get(p.get("fonte"))
    atual, porque = None, "a loja não tem consulta de preço"
    if loja:
        try:
            atual = loja(p)
            porque = "sem credenciais ou sem o código do produto"
        except _Acabou:
            return None, "não está mais à venda (ou saiu do programa de afiliados)"
        except Exception as e:  # noqa: BLE001 — API fora do ar: vale a regra da idade
            porque = f"a API não respondeu: {e}"
        if atual and atual["preco"] <= 0:
            atual, porque = None, "a API respondeu sem preço"
    if not atual:
        horas = _horas(postado_em, agora or datetime.now(timezone.utc))
        if horas > horas_max:
            return None, f"post antigo demais para sair sem conferir ({porque})"
        return p, f"não conferido, post recente ({porque})"

    antes, preco = p["priceMin"] / 100_000, atual["preco"]
    # Preço que veio de um post do Telegram: a API mostra o preço sem o cupom e o da variação mais
    # barata. Serve para saber se subiu, não para trocar o preço anunciado.
    do_post = p.get("_origem_tg") and p.get("fonte") != "aliexpress"
    if do_post and (p.get("_cupom") or p.get("_condicoes")):
        if _horas(postado_em, agora or datetime.now(timezone.utc)) > horas_max:
            return None, "preço com cupom ou condição em post antigo"
        return p, "à venda; preço com cupom ou condição, não dá para comparar"
    if preco > antes * 1.02:
        return None, f"subiu de {_reais(antes)} para {_reais(preco)}"
    if do_post:
        return p, "preço confere"
    if preco < antes * 0.5:
        return None, f"preço estranho: era {_reais(antes)}, a loja mostra {_reais(preco)}"
    if atual["desconto"] <= 0 < (p.get("priceDiscountRate") or 0):
        return None, "a loja tirou o desconto"
    novo = dict(p, priceMin=round(preco * 100_000), priceDiscountRate=round(atual["desconto"], 4))
    if preco > antes:  # subiu centavos: já não dá para dizer que é o menor preço
        novo.pop("_menor_preco_dias", None)
    return novo, (f"baixou de {_reais(antes)} para {_reais(preco)}" if preco < antes * 0.98 else "preço confere")
