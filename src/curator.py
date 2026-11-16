def calcular_score(p: dict) -> int:
    """
    Pontua um produto de 0 a 100 com base em:
    - Desconto (40 pts)
    - Avaliacao (25 pts)
    - Volume de vendas (20 pts)
    - Frete gratis (10 pts)

    Quando a fonte nao informa um criterio (valor None, ex.: Lomadee nao
    informa avaliacao, vendas nem frete), ele sai da conta e a nota e
    recalculada sobre os pontos que sobraram, mantendo a escala 0-100.
    (Os criterios somam 95; a nota final e sempre convertida para 0-100.)
    """
    pontos = 0
    possivel = 40

    desc = (p.get("priceDiscountRate") or 0) * 100
    if desc >= 50:
        pontos += 40
    elif desc >= 40:
        pontos += 32
    elif desc >= 30:
        pontos += 24
    elif desc >= 20:
        pontos += 16
    else:
        pontos += 8

    rating = p.get("ratingStar", 0)
    if rating is not None:
        possivel += 25
        if rating >= 4.8:
            pontos += 25
        elif rating >= 4.5:
            pontos += 20
        elif rating >= 4.0:
            pontos += 15
        else:
            pontos += 5

    vendas = p.get("sales", 0)
    if vendas is not None:
        possivel += 20
        if vendas >= 10000:
            pontos += 20
        elif vendas >= 1000:
            pontos += 15
        elif vendas >= 100:
            pontos += 10
        else:
            pontos += 5

    frete = p.get("freeShipping", False)
    if frete is not None:
        possivel += 10
        if frete:
            pontos += 10

    return round(pontos * 100 / possivel)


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
