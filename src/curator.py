import re
import unicodedata


def envio_nacional(p: dict) -> bool | None:
    """True: sai do Brasil (lojas nacionais e AliExpress da promoção ShipFromBR).
    False: AliExpress importado. None: fonte que não dá para saber (Shopee, manual).
    A busca do AliExpress não informa de onde envia; só a promoção ShipFromBR garante."""
    fonte = p.get("fonte")
    if fonte == "aliexpress":
        return "shipfrombr" in str(p.get("_termo") or "").lower()
    if fonte in ("lomadee", "amazon", "mercadolivre"):
        return True
    return None


def _normalizar_nome(texto: str) -> str:
    """Minúsculas, sem acento, hífen vira espaço e número colado em letra se
    separa ("20mg" → "20 mg"), para comparar palavra por palavra."""
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"(\d)([a-z])", r"\1 \2", texto)
    return re.sub(r"[-_/]+", " ", texto)


_PALAVRAS_IGNORADAS = {
    # ligações que as lojas põem ou tiram ("Chaveiro de Pelúcia" / "Chaveiro Pelúcia")
    "de", "da", "do", "das", "dos", "com", "e", "para", "p", "em", "a", "o",
    # cores: o mesmo produto em outra cor conta como repetição
    "preto", "preta", "branco", "branca", "azul", "vermelho", "vermelha", "rosa",
    "verde", "amarelo", "amarela", "cinza", "roxo", "roxa", "lilas", "laranja",
    "marrom", "bege", "dourado", "dourada", "prata", "prateado", "prateada",
    "grafite", "nude", "offwhite", "linho", "natural", "transparente", "marinho",
    "celeste", "turquesa", "coral", "mostarda", "chumbo", "off", "white",
    "black", "pink", "blue", "red", "claro", "clara", "escuro", "escura",
    # cores de loja de moda (19/11: "Carteira Couro Mari - Cinza" e "- Merlot" saíram juntas)
    "merlot", "vinho", "bordo", "caramelo", "camel", "terracota", "oliva", "areia",
    "fendi", "caqui", "kaki", "salmao", "petroleo", "militar", "mescla", "estampado", "estampada",
}


def chave_produto(nome: str) -> str:
    """
    Nome reduzido para reconhecer o mesmo produto vendido por lojas diferentes
    (cada loja tem um código próprio na Lomadee). Tira acento, pontuação,
    palavras de ligação e cores, e usa os 45 primeiros caracteres: o
    posts_log.json guarda só 60 do nome, e as lojas mudam o final
    ("450g Cosmed" / "450g - Cosmed"). Assim o mesmo produto em outra cor
    também conta como repetição.
    """
    texto = _normalizar_nome(nome)
    texto = re.sub(r"[^a-z0-9 ]+", " ", texto)
    palavras = [w for w in texto.split() if w not in _PALAVRAS_IGNORADAS]
    return " ".join(palavras)[:45]


def palavras_produto(nome: str) -> frozenset:
    """Palavras do nome (60 primeiros caracteres, como no posts_log.json), sem
    acento, ligações e cores. A ordem não importa."""
    texto = _normalizar_nome(str(nome or "")[:60])
    texto = re.sub(r"[^a-z0-9 ]+", " ", texto)
    return frozenset(w for w in texto.split() if w not in _PALAVRAS_IGNORADAS)


def parecido(palavras: frozenset, conhecidos, limite: float = 0.6) -> bool:
    """
    True se o nome divide pelo menos `limite` das palavras (Jaccard) com algum
    dos conhecidos. Pega o mesmo produto com as palavras em outra ordem
    ("Tênis de Corrida Masculino Marathon" / "Tênis de Corrida Marathon
    Masculino") e a versão 127V/220V do mesmo modelo.
    """
    if len(palavras) < 2:
        return False
    for outro in conhecidos:
        if outro and len(palavras & outro) / len(palavras | outro) >= limite:
            return True
    return False


def termo_recusado(nome: str, recusados: list) -> str:
    """
    Devolve o primeiro termo da lista `recusados` (do config.yml do canal)
    que aparece no nome do produto, ou "" se nenhum aparece.
    Compara palavra inteira, sem acento e aceitando plural: "boneca" pega
    "Bonecas", mas não "Bonecão"; "caixa de som" pega só a expressão inteira.
    """
    texto = _normalizar_nome(nome)
    for termo in recusados or []:
        alvo = _normalizar_nome(termo).strip()
        if alvo and re.search(rf"\b{re.escape(alvo)}(s|es)?\b", texto):
            return termo
    return ""


def partes_score(p: dict) -> list:
    """
    De onde vem cada ponto da nota: [(critério, pontos, máximo)].
    - Desconto (40 pts)
    - Avaliacao (25 pts)
    - Volume de vendas (20 pts)
    - Frete gratis (10 pts)
    - Comissão (10 pts, só AliExpress)
    - Loja nacional (15 pts; AliExpress importado ganha 5)
    - Menor preço (15 pts, só quando o histórico do canal confirma: historico.py)

    Quando a fonte nao informa um criterio (valor None, ex.: Lomadee nao
    informa avaliacao, vendas nem frete), ele fica de fora da lista e a nota
    (calcular_score) e recalculada sobre os pontos que sobraram, na escala 0-100.
    """
    partes = []

    desc = (p.get("priceDiscountRate") or 0) * 100
    partes.append(("desconto", 40 if desc >= 50 else 32 if desc >= 40 else 24 if desc >= 30
                   else 16 if desc >= 20 else 8, 40))

    rating = p.get("ratingStar", 0)
    if rating is not None:
        partes.append(("avaliação", 25 if rating >= 4.8 else 20 if rating >= 4.5
                       else 15 if rating >= 4.0 else 5, 25))

    vendas = p.get("sales", 0)
    if vendas is not None:
        partes.append(("vendas", 20 if vendas >= 10000 else 15 if vendas >= 1000
                       else 10 if vendas >= 100 else 5, 20))

    frete = p.get("freeShipping", False)
    if frete is not None:
        partes.append(("frete grátis", 10 if frete else 0, 10))

    # Comissão de afiliado em % (só o AliExpress informa): entre dois produtos
    # parecidos, fica à frente o que paga mais
    comissao = p.get("comissao")
    if comissao is not None:
        partes.append(("comissão", 10 if comissao >= 10 else 7 if comissao >= 7
                       else 4 if comissao >= 4 else 2, 10))

    # Loja nacional (entrega rápida, sem taxa de importação) vende mais que o
    # importado barato: AliExpress ganha só parte dos pontos (ajuste de 27/11)
    # AliExpress enviado do Brasil (promoção ShipFromBR) conta como nacional
    partes.append(("envio nacional", 5 if envio_nacional(p) is False else 15, 15))

    if p.get("_menor_preco_dias"):
        partes.append(("menor preço", 15, 15))
    return partes


def calcular_score(p: dict) -> int:
    """Nota de 0 a 100: soma das partes_score sobre o máximo possível com os dados da fonte."""
    partes = partes_score(p)
    return round(sum(x[1] for x in partes) * 100 / sum(x[2] for x in partes))


def explicar_score(p: dict) -> str:
    """'desconto 32/40 · avaliação 20/25 · envio nacional 5/15' — vai para o log do canal."""
    return " · ".join(f"{nome} {pts}/{maximo}" for nome, pts, maximo in partes_score(p))


def sem_preco_antigo(p: dict) -> bool:
    return bool(p.get("_origem_tg")) and p.get("fonte") != "aliexpress" and not p.get("priceDiscountRate")


def passa_regras(p: dict, score: int, min_score: int, min_desconto: float = 0,
                 min_rating: float | None = None) -> bool:
    """
    Regras de corte de cada canal (config.yml):
    - desconto >= min_discount_pct
    - avaliacao >= min_rating, quando a fonte informa a avaliacao
    - score >= min_score so quando a fonte informa avaliacao (Shopee).
      Sem avaliacao (Lomadee) o score depende so do desconto, e o
      min_discount_pct ja faz esse papel; exigir 70 ali significava
      exigir 40% de desconto.
    """
    desc = (p.get("priceDiscountRate") or 0) * 100
    # Oferta de canal público sem o preço "De": não dá para saber o desconto. Entra (o main.py limita a
    # max_sem_desconto por execução) e o post mostra só o preço, sem prometer porcentagem.
    if sem_preco_antigo(p):
        return True
    if desc < min_desconto:
        return False
    rating = p.get("ratingStar")
    if rating is None:
        return True
    if min_rating is not None and rating < min_rating:
        return False
    return score >= min_score


def selecionar_top(produtos: list, min_score: int, top_n: int,
                   min_desconto: float = 0, min_rating: float | None = None) -> list:
    """Filtra pelas regras do canal e retorna os top_n melhores por score."""
    scored = [(p, calcular_score(p)) for p in produtos]
    scored = [(p, s) for p, s in scored
              if passa_regras(p, s, min_score, min_desconto, min_rating)]
    scored.sort(key=lambda x: x[1], reverse=True)
    # Injeta o score no produto para ser salvo no log e usado pelo canal geral
    result = []
    for p, s in scored[:top_n]:
        p["_score"] = s
        result.append(p)
    return result
