"""
conferir.py — Confere na loja o preço e o produto antes de uma oferta sair no canal Geral.

O Geral reposta com o que ficou no log do canal de nicho, às vezes horas depois. Antes de sair:

Preço
  - AliExpress e Shopee: pergunta o preço de agora na API oficial. Acabou, subiu ou perdeu o
    desconto → não sai. Baixou → sai com o preço novo.
  - Amazon, Mercado Livre, Lomadee e API fora do ar: não dá para perguntar, então só sai preço
    visto há pouco (horas_sem_conferir no config.yml do Geral, padrão 3). A idade conta da hora em
    que o preço foi visto (_preco_em), não da hora em que o canal de nicho postou.

Produto (só ofertas tiradas de canais do Telegram, em que o nome veio do texto de outra pessoa)
  - Compara o nome com o título da loja (comparar.py). Outro modelo ou variante → não sai.
  - O título vem da API da Shopee, da vitrine do Mercado Livre ou, na Amazon, da prévia que o
    Telegram mostra no post do nosso canal de nicho (a página da Amazon nunca é aberta). No
    AliExpress o nome já é o da API.
  - Sem título: "não conferido", e vale a regra da idade.

Ideia trazida do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT, src/lib/veredito.ts).
"""

import re
from datetime import datetime, timedelta, timezone

from comparar import divergencia
from nomes import tirar_propaganda

HORAS_SEM_CONFERIR = 3
BRT = timezone(timedelta(hours=-3))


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
    return {"preco": atual["priceMin"] / 100_000, "desconto": atual["priceDiscountRate"],
            "titulo": str(item.get("productName") or "")}


_LOJAS = {"aliexpress": _aliexpress, "shopee": _shopee}


def _reais(v: float) -> str:
    from identidade import reais
    return reais(v)


def visto_em(p: dict, postado_em: str, agora: datetime) -> datetime | None:
    """Quando o preço foi visto: _preco_em ("29/12 às 11:58", horário de Brasília) ou, sem ele, a hora do post."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2}) às (\d{1,2}):(\d{2})", str(p.get("_preco_em") or "").strip())
    if m:
        dia, mes, hora, minuto = map(int, m.groups())
        ano = agora.astimezone(BRT).year
        for a in (ano, ano - 1):  # sem o ano no texto: em janeiro, "31/12" é do ano passado
            try:
                d = datetime(a, mes, dia, hora, minuto, tzinfo=BRT)
            except ValueError:
                continue
            if d <= agora + timedelta(hours=1):
                return d
        return None
    try:
        d = datetime.fromisoformat(str(postado_em).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def idade_do_preco(p: dict, postado_em: str = "", agora: datetime | None = None) -> float:
    """Horas desde que o preço foi visto; infinito quando não dá para saber."""
    agora = agora or datetime.now(timezone.utc)
    visto = visto_em(p, postado_em, agora)
    return (agora - visto).total_seconds() / 3600 if visto else float("inf")


def tem_consulta(p: dict) -> bool:
    """True se a loja tem API para perguntar o preço de agora."""
    return p.get("fonte") in _LOJAS


_previas: dict = {}  # canal público → {ASIN: título}, lido uma vez por execução


def titulo_da_previa(p: dict, canal_publico: str) -> str:
    """Título da Amazon no cartão do post do nosso canal de nicho (t.me/s/<canal>). "" se não der."""
    import telegram_fontes as tf
    canal, asin = tf.canal_da_url(canal_publico), str(p.get("itemId") or "").removeprefix("amz-")
    if p.get("fonte") != "amazon" or not canal:
        return ""
    if canal not in _previas:
        try:
            resp = tf.requests.get(f"https://t.me/s/{canal}", timeout=20, headers=tf.CABECALHO)
            resp.raise_for_status()
            _previas[canal] = tf.titulos_das_previas(resp.text)
        except Exception as e:  # noqa: BLE001 — sem a prévia, vale a regra da idade
            print(f"[Conferência] @{canal}: não deu para ler a prévia pública ({e})")
            _previas[canal] = {}
    return _previas[canal].get(asin, "")


def conferir(p: dict, postado_em: str = "", horas_max: float = HORAS_SEM_CONFERIR,
             agora: datetime | None = None, canal_publico: str = "") -> tuple[dict | None, str]:
    """(produto para postar, o que aconteceu). Produto None = não postar. Nunca muda o `p` recebido.
    canal_publico: @ do canal de nicho em que a oferta já saiu, para ler o título na prévia do post."""
    horas = idade_do_preco(p, postado_em, agora)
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
    titulo_api = (atual or {}).get("titulo") or ""
    if atual and atual["preco"] <= 0:
        atual, porque = None, "a API respondeu sem preço"
    if not atual and horas > horas_max:
        return None, f"preço antigo demais para sair sem conferir: {_idade(horas)} ({porque})"

    # É o mesmo produto? Só quando o nome veio do texto de um canal do Telegram
    produto = ""
    if p.get("_origem_tg") and p.get("fonte") != "aliexpress":
        titulo = titulo_api or p.get("_titulo_loja") or titulo_da_previa(p, canal_publico)
        if titulo:
            motivo = divergencia(tirar_propaganda(p.get("productName") or ""), titulo)
            if motivo:
                return None, f"produto trocado, {motivo} (na loja: {titulo[:90]})"
            produto = "; produto confere com o título da loja"
        elif horas > horas_max:
            return None, f"produto não conferido (sem o título da loja) e preço de {_idade(horas)}"
        else:
            produto = "; produto não conferido (sem o título da loja)"

    novo, motivo = _conferir_preco(p, atual, porque, horas, horas_max)
    return novo, motivo + (produto if novo else "")


def _idade(horas: float) -> str:
    return "hora desconhecida" if horas == float("inf") else f"{horas:.1f} h".replace(".", ",")


def _conferir_preco(p: dict, atual: dict | None, porque: str, horas: float, horas_max: float) -> tuple[dict | None, str]:
    if not atual:
        return p, f"preço não conferido, visto há {_idade(horas)} ({porque})"

    antes, preco = p["priceMin"] / 100_000, atual["preco"]
    # Preço que veio de um post do Telegram: a API mostra o preço sem o cupom e o da variação mais
    # barata. Serve para saber se subiu, não para trocar o preço anunciado.
    do_post = p.get("_origem_tg") and p.get("fonte") != "aliexpress"
    if do_post and (p.get("_cupom") or p.get("_condicoes")):
        if horas > horas_max:
            return None, f"preço com cupom ou condição visto há {_idade(horas)}"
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
