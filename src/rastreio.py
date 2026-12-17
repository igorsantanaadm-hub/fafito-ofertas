"""
rastreio.py — De onde veio cada venda: o link sai com um sub-ID da origem do clique.

Ideia trazida do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT): cada destino
tem a própria identificação na loja, e os pedidos voltam pela API com ela.

Sub-ID = "<origem>-<canal>":  tg-pet (post no canal Pet), tg-geral (repost no Geral),
bio-casa (página da bio), video-tech (vídeo no X/TikTok/YouTube/Instagram).

Como cada loja recebe:
  - Lomadee: campo mdasc no encurtador; os pedidos voltam com "mdasc" (docs.lomadee.com.br,
    "Click sub-ID").
  - Shopee: subIds no generateShortLink da Open API (ex.: ["tg", "pet"]).
  - AliExpress: o link vem pronto da busca, com o tracking ID. Um canal pode ter o próprio
    (aliexpress_tracking_id no config.yml, criado antes no portal de afiliados); sem ele,
    vale o ALIEXPRESS_TRACKING_ID de sempre.
  - Amazon: amazon_tag no config.yml (um "ID de rastreamento" criado no painel do
    Associados); sem ele, fafito-20. Só vale quando a Creators API estiver ligada.
A métrica diária (metricas.py) soma a comissão por sub-ID / tracking ID em "por_origem".
"""

import re

from publisher import link_oferta

ORIGENS = ("tg", "bio", "video", "busca", "carrossel", "stories")  # busca: @fafitobuscabot (Worker)


def sub_id(origem: str, canal: str) -> str:
    """'tg-pet'. Só letras minúsculas, números e '-' (o que a Lomadee aceita sem codificar)."""
    limpo = re.sub(r"[^a-z0-9]+", "", f"{canal or 'geral'}".lower())[:20] or "geral"
    return f"{re.sub(r'[^a-z0-9]+', '', str(origem).lower()) or 'tg'}-{limpo}"


def origem_do_sub_id(valor: str) -> tuple[str, str]:
    """'bio-casa' → ('bio', 'casa'). Valor de fora do padrão → ('', valor)."""
    m = re.fullmatch(r"([a-z0-9]+)-([a-z0-9]+)", str(valor or "").strip().lower())
    return (m.group(1), m.group(2)) if m and m.group(1) in ORIGENS else ("", str(valor or ""))


def link_com_origem(p: dict, origem: str, canal: str) -> str:
    """
    Link da oferta marcado com a origem do clique. Lomadee: gera outro link curto com o
    mdasc da origem (guardado em p["_links"] para não pedir de novo); se falhar, ou nas
    outras lojas, devolve o link de sempre. A Amazon nunca passa por redirecionador.
    """
    padrao = link_oferta(p)
    if p.get("fonte") not in ("lomadee", "shopee"):
        return padrao
    sid = sub_id(origem, canal)
    links = p.setdefault("_links", {})
    if sid in links:
        return links[sid]
    if p.get("_sub_id") == sid:  # o link do post já é desta origem
        return padrao
    try:
        if p.get("fonte") == "shopee":
            from shopee_fetch import link_com_subids
            novo = link_com_subids(p.get("productLink", ""), [origem, canal])
        else:
            from lomadee_fetch import link_com_mdasc
            novo = link_com_mdasc(p, sid)
    except Exception as e:  # noqa: BLE001 — o link de sempre ainda dá comissão
        print(f"[Rastreio] Sem link com sub-ID {sid}: {e}")
        novo = ""
    if novo:
        links[sid] = novo
    return novo or padrao
