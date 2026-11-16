import os
import requests

LOMADEE_API = "https://api.lomadee.com/v3"
LOMADEE_TOKEN = os.getenv("LOMADEE_SOURCE_ID", "")

CANAL_PARA_KEYWORDS = {
    "tech":   ["smartphone", "notebook", "headphone", "smart tv", "tablet"],
    "pet":    ["ração cachorro", "ração gato", "petisco pet", "brinquedo pet"],
    "beleza": ["perfume", "shampoo", "creme hidratante", "maquiagem", "protetor solar"],
    "casa":   ["panela", "organizador", "luminária", "tapete", "cama"],
    "moda":   ["tênis", "camiseta", "mochila", "calça jeans", "bolsa"],
}


def buscar_produtos_lomadee(canal: str, limit: int = 50) -> list:
    if not LOMADEE_TOKEN:
        print(f"[Lomadee] LOMADEE_SOURCE_ID não configurado, pulando...")
        return []

    keywords = CANAL_PARA_KEYWORDS.get(canal, [])
    if not keywords:
        return []

    todos = []
    for keyword in keywords[:2]:  # máx 2 keywords por canal (rate limit: 10 req/min)
        try:
            resp = requests.get(
                f"{LOMADEE_API}/{LOMADEE_TOKEN}/offer/_search",
                params={
                    "sourceId": LOMADEE_TOKEN,
                    "keyword": keyword,
                    "size": min(limit // 2, 25),
                    "page": 1,
                },
                timeout=15,
                headers={"User-Agent": "FafitoOfertas/1.0"},
            )
            resp.raise_for_status()
            data = resp.json()
            offers = data.get("offers", [])
            normalized = [n for item in offers if (n := _normalizar_oferta(item))]
            todos.extend(normalized)
        except Exception as e:
            print(f"[Lomadee] Erro ao buscar '{keyword}': {e}")

    # Remove duplicatas por ID
    vistos = set()
    resultado = []
    for p in todos:
        pid = str(p["itemId"])
        if pid not in vistos:
            vistos.add(pid)
            resultado.append(p)

    return resultado


def _normalizar_oferta(item: dict) -> dict | None:
    preco = item.get("price")
    preco_original = item.get("priceFrom") or preco
    if not preco or not preco_original:
        return None

    desconto = 0.0
    if preco_original > 0 and preco_original > preco:
        desconto = (preco_original - preco) / preco_original

    if desconto < 0.10:
        return None

    thumbnail = item.get("thumbnail", "")
    if not thumbnail:
        images = item.get("images", [])
        thumbnail = images[0] if images else ""

    link = item.get("link", item.get("trackingLink", ""))

    return {
        "itemId": str(item.get("id", "")),
        "productName": item.get("name", "")[:100],
        "priceMin": int(preco * 100_000),
        "priceDiscountRate": round(desconto, 4),
        "ratingStar": 4.0,
        "sales": 0,
        "freeShipping": False,
        "offerLink": link,
        "productLink": link,
        "imagem": thumbnail,
        "fonte": "lomadee",
    }
