"""
Diagnóstico da Shopee Affiliate Open API (não posta nada, não mostra as chaves).
Confere, uma por uma, as consultas que o robô usa:
  1. produtos por categoria (shopee_fetch.py)
  2. produtos por palavra-chave
  3. link de afiliado com sub-ID (telegram_fontes.py)
  4. relatório de conversões (metricas.py)
Uso: SHOPEE_APP_ID=... SHOPEE_APP_SECRET=... python src/diagnostico_shopee.py
"""

import json
import os
import sys
import time

import requests

from utils import sign_request

URL = "https://open-api.affiliate.shopee.com.br/graphql"
APP_ID = os.getenv("SHOPEE_APP_ID", "").strip()
SECRET = os.getenv("SHOPEE_APP_SECRET", "").strip()


def chamar(query: str, variaveis: dict | None = None) -> dict:
    """Valores direto na consulta (a API recusa variável com tipo diferente do que espera)."""
    for nome, valor in (variaveis or {}).items():
        query = query.replace("$" + nome, json.dumps(valor))
    corpo = json.dumps({"query": query})
    try:
        r = requests.post(URL, data=corpo, timeout=30, headers=sign_request(APP_ID, SECRET, "/graphql", corpo))
    except requests.RequestException as e:
        return {"errors": [{"message": f"rede: {e}"}]}
    try:
        return r.json()
    except ValueError:
        return {"errors": [{"message": f"HTTP {r.status_code}: {r.text[:200]}"}]}


def mostrar(nome: str, resp: dict, caminho: str):
    erros = resp.get("errors")
    if erros:
        e = erros[0]
        codigo = (e.get("extensions") or {}).get("code", "")
        print(f"❌ {nome}: {e.get('message')} {codigo}".rstrip())
        return None
    dado = (resp.get("data") or {}).get(caminho)
    print(f"✅ {nome}: ok")
    return dado


PRODUTOS_CAT = """query {
  productOfferV2(productCatId: $cat, limit: $limit, sortType: 2) {
    nodes { itemId productName priceMin priceDiscountRate ratingStar sales commissionRate productLink offerLink }
  }
}"""

PRODUTOS = """query {
  productOfferV2(keyword: $kw, limit: $limit, sortType: 2) {
    nodes { itemId productName priceMin priceDiscountRate ratingStar sales commissionRate productLink offerLink }
  }
}"""

LINK = """mutation {
  generateShortLink(input: {originUrl: $u, subIds: $s}) { shortLink }
}"""

CONVERSOES = """query {
  conversionReport(purchaseTimeStart: $inicio, purchaseTimeEnd: $fim, limit: 5) {
    nodes { conversionId totalCommission }
    pageInfo { hasNextPage }
  }
}"""


def main():
    if not (APP_ID and SECRET):
        print("❌ Faltam os segredos SHOPEE_APP_ID e SHOPEE_APP_SECRET no GitHub")
        sys.exit(1)
    print(f"AppID com {len(APP_ID)} caracteres, Secret com {len(SECRET)} caracteres")

    falhou = False

    def listar(nodes):
        for n in nodes:
            print(f"   - {n.get('productName', '')[:60]} | preço {n.get('priceMin')} | desconto "
                  f"{n.get('priceDiscountRate')} | nota {n.get('ratingStar')} | vendas {n.get('sales')}"
                  f" | comissão {n.get('commissionRate')}")

    dado = mostrar("produtos por palavra-chave (fone bluetooth) — é a busca que o robô usa",
                   chamar(PRODUTOS, {"kw": "fone bluetooth", "limit": 3}), "productOfferV2")
    falhou |= dado is None
    nodes = (dado or {}).get("nodes") or []
    listar(nodes)

    # Só informativo: a busca por categoria deu "System Error" no Brasil e o robô não usa mais
    dado = mostrar("(informativo) produtos por categoria 11000", chamar(PRODUTOS_CAT, {"cat": 11000, "limit": 3}),
                   "productOfferV2")
    listar((dado or {}).get("nodes") or [])

    if nodes:
        dado = mostrar("link de afiliado com sub-ID", chamar(LINK, {"u": nodes[0]["productLink"], "s": ["diag"]}),
                       "generateShortLink")
        falhou |= dado is None
        if dado:
            print(f"   - {dado.get('shortLink')}")

    agora = int(time.time())
    dado = mostrar("relatório de conversões (7 dias)",
                   chamar(CONVERSOES, {"inicio": agora - 7 * 86400, "fim": agora}), "conversionReport")
    falhou |= dado is None
    if dado is not None:
        print(f"   - {len(dado.get('nodes') or [])} conversão(ões) na primeira página")

    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
