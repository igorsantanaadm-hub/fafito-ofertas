"""
historico.py — Quanto cada produto costuma custar, para não cair em desconto de enfeite.

A loja anuncia "60% OFF" sobre um preço que ela mesma escolhe. Aqui o robô anota o preço dos
produtos que as buscas do canal trazem (uma leitura por dia, em channels/<canal>/precos.json) e
compara a oferta com o que ele mesmo viu:
  - enfeite: diz que tem desconto, mas custa o mesmo de sempre → não sai no canal;
  - menor preço: ganha ponto na nota e o aviso "Menor preço que vimos em N dias" no post.
Só opina com pelo menos 3 leituras e 7 dias de observação; antes disso, nada muda.

Ideia e regras trazidas do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT,
src/lib/veredito.ts).
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import median

BRT = timezone(timedelta(hours=-3))
MIN_LEITURAS = 3
MIN_DIAS = 7
MAX_LEITURAS = 30     # por produto: cerca de um mês
MAX_PRODUTOS = 1500   # por canal: o arquivo vai para o git, não pode crescer sem limite
SOME_EM_DIAS = 45     # produto que as buscas não trazem mais
SOME_POUCO_VISTO = 10  # o mesmo, para quem ainda tem menos de MIN_LEITURAS


def hoje_brt() -> date:
    return datetime.now(BRT).date()


def _centavos(p: dict) -> int:
    return round((p.get("priceMin") or 0) / 1000)


def carregar(caminho: Path) -> dict:
    """{"dia": última gravação, "produtos": {itemId: [["2026-12-27", centavos], ...]}}"""
    vazio = {"dia": "", "produtos": {}}
    if not caminho.exists():
        return vazio
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        return {"dia": str(dados["dia"]), "produtos": dict(dados["produtos"])}
    except (ValueError, KeyError, TypeError) as e:
        print(f"[Histórico] {caminho.name} ilegível, começando de novo: {e}")
        return vazio


def salvar(caminho: Path, dados: dict) -> None:
    """Um produto por linha: a mudança do dia fica pequena no git."""
    linhas = [f"{json.dumps(k)}: {json.dumps(v, separators=(',', ':'))}"
              for k, v in sorted(dados["produtos"].items())]
    caminho.write_text('{"dia": %s, "produtos": {\n%s\n}}\n' % (json.dumps(dados["dia"]), ",\n".join(linhas)),
                       encoding="utf-8")


def resumir(leituras: list, hoje: date) -> dict | None:
    """{dias, menor, comum} em centavos, só com os dias anteriores. None se ainda não dá para confiar."""
    antes = [(d, v) for d, v in leituras if d < hoje.isoformat()]
    if len(antes) < MIN_LEITURAS:
        return None
    dias = (hoje - date.fromisoformat(min(d for d, _ in antes))).days
    if dias < MIN_DIAS:
        return None
    precos = [v for _, v in antes]
    return {"dias": dias, "menor": min(precos), "comum": median(precos)}


def julgar(p: dict, resumo: dict | None) -> str:
    """'menor', 'enfeite' ou '' (nada a dizer)."""
    preco = _centavos(p)
    if not resumo or preco <= 0:
        return ""
    if preco <= resumo["menor"] and preco < resumo["comum"] * 0.98:
        return "menor"
    # Oferta tirada de post do Telegram só é vista quando está em promoção: o "preço comum" dela
    # já é o promocional, então não serve para acusar enfeite (o AliExpress vem da API e serve)
    so_em_promocao = p.get("_origem_tg") and p.get("fonte") != "aliexpress"
    if (not so_em_promocao and (p.get("priceDiscountRate") or 0) >= 0.15
            and preco > resumo["comum"] * 0.97):
        return "enfeite"
    return ""


def marcar(produtos: list, dados: dict, hoje: date) -> list:
    """Tira os de desconto de enfeite e põe _menor_preco_dias nos que estão no menor preço."""
    ficam = []
    for p in produtos:
        resumo = resumir(dados["produtos"].get(str(p.get("itemId")), []), hoje)
        veredito = julgar(p, resumo)
        if veredito == "enfeite":
            print(f"[Histórico] Desconto de enfeite: diz {p['priceDiscountRate']:.0%} OFF por "
                  f"R$ {_centavos(p) / 100:.2f}, mas costuma custar R$ {resumo['comum'] / 100:.2f} — "
                  f"{p.get('productName', '')[:50]}")
            continue
        if veredito == "menor":
            p["_menor_preco_dias"] = resumo["dias"]
        ficam.append(p)
    return ficam


def anotar(produtos: list, dados: dict, hoje: date, min_desconto: float = 0) -> None:
    """
    Anota o preço de hoje. Produto já acompanhado é anotado com ou sem desconto (senão o "preço
    comum" seria só o das promoções); novo só entra se tiver o desconto mínimo do canal (em %).
    `produtos` vem do melhor para o pior: na falta de espaço, entram os primeiros.
    """
    dia, conhecidos = hoje.isoformat(), dados["produtos"]
    precos, novos = {}, []
    for p in produtos:
        chave, valor = str(p.get("itemId")), _centavos(p)
        if valor <= 0:
            continue
        if chave not in conhecidos and chave not in precos:
            if (p.get("priceDiscountRate") or 0) * 100 < min_desconto:
                continue
            novos.append(chave)
        precos[chave] = min(valor, precos.get(chave, valor))
    for chave in precos.keys() & conhecidos.keys():
        antes = [x for x in conhecidos[chave] if x[0] != dia]
        conhecidos[chave] = (antes + [[dia, precos[chave]]])[-MAX_LEITURAS:]

    def vivo(leituras):
        prazo = SOME_EM_DIAS if len(leituras) >= MIN_LEITURAS else SOME_POUCO_VISTO
        return leituras and leituras[-1][0] >= (hoje - timedelta(days=prazo)).isoformat()
    vivos = {k: v for k, v in conhecidos.items() if vivo(v)}
    for chave in novos[:max(0, MAX_PRODUTOS - len(vivos))]:
        vivos[chave] = [[dia, precos[chave]]]
    dados["produtos"], dados["dia"] = vivos, dia


def aplicar(produtos: list, caminho: Path, min_desconto: float = 0, hoje: date | None = None) -> list:
    """Confere os produtos com o histórico do canal e grava os preços na primeira rodada do dia.
    Devolve os que podem sair. O histórico é extra: um erro aqui nunca para o canal."""
    from curator import calcular_score
    hoje = hoje or hoje_brt()
    try:
        dados = carregar(caminho)
        ficam = marcar(produtos, dados, hoje)
        # Uma gravação por dia: mais que isso só engorda o repositório
        if produtos and dados["dia"] != hoje.isoformat():
            anotar(sorted(produtos, key=calcular_score, reverse=True), dados, hoje, min_desconto)
            salvar(caminho, dados)
        menor = sum("_menor_preco_dias" in p for p in ficam)
        print(f"[Histórico] {len(dados['produtos'])} produto(s) acompanhados | "
              f"{len(produtos) - len(ficam)} com desconto de enfeite | {menor} no menor preço")
        return ficam
    except Exception as e:  # noqa: BLE001
        print(f"[Histórico] Erro, seguindo sem ele: {e}")
        return produtos
