"""
nomes.py — O nome do produto como aparece no post: sem propaganda e sem palavra cortada.

Só muda o que a pessoa lê. O "nome" do posts_log.json, usado para não repetir produto
(curator.chave_produto), continua sendo o começo do nome original.
"""

import re

LIMITE_NOME = 60
_CORTE_DA_FONTE = 100  # as buscas guardam até 100 letras do nome: a última palavra pode ter vindo pela metade

# Palavras que não podem ficar no fim do nome ("Vestido De", "Caneta para")
_LIGACAO = {"de", "da", "do", "das", "dos", "com", "sem", "para", "pra", "p", "por", "e", "ou", "em", "no", "na",
            "nos", "nas", "a", "o", "as", "os", "ao", "à", "às", "até", "um", "uma", "que"}
_PONTAS = " \t,.;:!?-–—/|+&*·•(["

_PROPAGANDA = [re.compile(x, re.I) for x in (
    # "sai 43% mais barato", "com 32% de desconto", "20% OFF"
    r"(?:\b(?:sai|saindo|fica|ficando|est[aá]|t[aá]|tem|por)\s+)?(?:\bcom\s+)?(?:\bat[eé]\s+)?\b\d{1,3}\s*%\s*"
    r"(?:mais\s+(?:barat[oa]|em\s+conta)|(?:de\s+)?desconto|off)\b",
    # "atinge menor preço", "Economize 42% no ..."
    r"\b(?:atinge|no|com|pelo)\s+(?:o\s+)?menor\s+pre[cç]o\b",
    r"^economize\s+\d{1,3}\s*%\s+(?:n[oa]s?|em)\s+",
    # "em até 10x sem juros", "12x de R$ 20 sem juros", "sem juros"
    r"(?:\b(?:em\s+)?(?:at[eé]\s+)?\d{1,2}\s*x\s+(?:de\s+R\$\s*[\d.,]+\s+)?)?(?:\bsem|\bs/)\s*juros\b",
    # "ENVIO IMEDIATO", "pronta entrega", "frete grátis"
    r"(?:\bcom\s+)?\b(?:envio|entrega|despacho)\s+(?:imediat[oa]|r[aá]pid[oa])\b",
    r"(?:\b[aà]\s+)?\bpronta\s+entrega\b",
    r"(?:\bcom\s+)?\bfrete\s+gr[aá]tis\b",
    r"\b(?:super\s+)?(?:oferta\s+rel[aâ]mpago|promo[cç][aã]o\s+imperd[ií]vel|oferta\s+imperd[ií]vel|imperd[ií]vel)\b",
)]


def _limpar_fim(texto: str) -> str:
    """Tira do fim a pontuação, as palavras de ligação e o parêntese que ficou aberto."""
    while True:
        antes = texto
        texto = texto.rstrip(_PONTAS)
        if texto.count("(") > texto.count(")"):
            texto = texto[:texto.rindex("(")].rstrip(_PONTAS)
        partes = texto.rsplit(None, 1)
        if len(partes) == 2 and partes[1].lower() in _LIGACAO:
            texto = partes[0]
        if texto == antes:
            return texto


def cortar(texto: str, limite: int) -> str:
    """Até `limite` letras, sempre terminando numa palavra inteira que não seja de ligação.
    Texto que já cabe volta como veio (só sem espaço sobrando)."""
    texto = " ".join(str(texto or "").split())
    if len(texto) <= limite:
        return texto
    corte = texto[:limite]
    if not texto[limite].isspace() and " " in corte:
        corte = corte[:corte.rindex(" ")]  # a última palavra ficou pela metade
    return _limpar_fim(corte) or texto[:limite]


def tirar_propaganda(nome: str) -> str:
    """"Garmin Venu 3 (45 mm) sai 43% mais barato em até 10x sem juros" → "Garmin Venu 3 (45 mm)"."""
    original = " ".join(str(nome or "").split())
    texto = original
    for padrao in _PROPAGANDA:
        texto = padrao.sub(" ", texto)
    if texto == original:
        return original
    texto = re.sub(r"\(\s*\)|\[\s*\]", " ", texto)
    texto = re.sub(r"\s+([,.;:!?])", r"\1", " ".join(texto.split()))
    texto = re.sub(r"(?:\s[-–—|/])+(\s[-–—|/])", r"\1", texto)
    texto = _limpar_fim(texto.lstrip(" ,.;:!?-–—/|+&*·•"))
    return texto if len(re.findall(r"[^\W\d_]", texto)) >= 3 else original


def nome_exibicao(nome: str, limite: int = LIMITE_NOME) -> str:
    """O nome que vai no post."""
    nome = " ".join(str(nome or "").split())
    if len(nome) >= _CORTE_DA_FONTE:
        nome = cortar(nome, _CORTE_DA_FONTE - 1)
    return cortar(tirar_propaganda(nome), limite)
