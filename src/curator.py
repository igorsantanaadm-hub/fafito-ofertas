def calcular_score(p: dict) -> int:
    """
    Pontua um produto de 0 a 100 com base em:
    - Desconto (40 pts)
    - Avaliacao (25 pts)
    - Volume de vendas (20 pts)
    - Frete gratis (15 pts)
    """
    score = 0

    desc = p.get("priceDiscountRate", 0) * 100
    if desc >= 50:
        score += 40
    elif desc >= 40:
        score += 32
    elif desc >= 30:
        score += 24
    elif desc >= 20:
        score += 16
    else:
        score += 8

    rating = p.get("ratingStar", 0)
    if rating >= 4.8:
        score += 25
    elif rating >= 4.5:
        score += 20
    elif rating >= 4.0:
        score += 15
    else:
        score += 5

    vendas = p.get("sales", 0)
    if vendas >= 10000:
        score += 20
    elif vendas >= 1000:
        score += 15
    elif vendas >= 100:
        score += 10
    else:
        score += 5

    if p.get("freeShipping"):
        score += 15

    return score


def selecionar_top(produtos: list, min_score: int, top_n: int) -> list:
    """Filtra por score minimo e retorna os top_n melhores."""
    scored = [(p, calcular_score(p)) for p in produtos]
    scored = [(p, s) for p, s in scored if s >= min_score]
    scored.sort(key=lambda x: x[1], reverse=True)
    # Injeta o score no produto para ser salvo no log e usado pelo canal geral
    result = []
    for p, s in scored[:top_n]:
        p["_score"] = s
        result.append(p)
    return result
