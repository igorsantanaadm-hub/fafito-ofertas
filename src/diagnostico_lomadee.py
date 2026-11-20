"""
diagnostico_lomadee.py — Descobre o que a API da Lomadee aceita além da busca
por palavra (search). NÃO posta nada e não grava log: só consulta e imprime.

Roda pelo workflow "Diagnóstico Lomadee". Usa ~20 requisições (limite: 60/min).

Responde:
  1. Quais campos vêm em cada produto (tem categoria? marca? loja?)
  2. A busca funciona sem `search` (lista o catálogo)?
  3. Quais parâmetros mudam o resultado (categoria, marca, ordenação, desconto)
  4. Se existem endpoints de categorias e marcas
"""

import json
import os
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from lomadee_fetch import LOMADEE_API, LOMADEE_API_KEY, _headers  # noqa: E402

PRODUTOS = f"{LOMADEE_API}/affiliate/products"


def get(url: str, params: dict | None = None):
    time.sleep(1.2)  # folga no limite de 60/min
    try:
        r = requests.get(url, params=params, headers=_headers(), timeout=30)
    except Exception as e:
        return None, f"erro de rede: {e}"
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, r.text[:300]


def ids(corpo) -> list:
    if not isinstance(corpo, dict):
        return []
    return [str(i.get("_id") or i.get("id")) for i in corpo.get("data") or []]


def resumo(valor, n=160) -> str:
    return json.dumps(valor, ensure_ascii=False)[:n]


if not LOMADEE_API_KEY:
    print("Falta o secret LOMADEE_SOURCE_ID")
    sys.exit(1)

# ------------------------------------------------------------ 1. campos
print("=" * 70, "\n1. CAMPOS DE UM PRODUTO (busca 'vinho')")
st, base = get(PRODUTOS, {"search": "vinho", "limit": 10, "page": 1})
print(f"status {st} | count={base.get('count') if isinstance(base, dict) else '?'}")
if isinstance(base, dict) and base.get("data"):
    item = base["data"][0]
    for k, v in item.items():
        print(f"  {k}: {resumo(v)}")
    print("  chaves do corpo da resposta:", [k for k in base if k != "data"])
    for k in base:
        if k != "data":
            print(f"    {k}: {resumo(base[k], 300)}")
else:
    print("  resposta:", resumo(base, 400))
    sys.exit(1)
base_ids = ids(base)

# ------------------------------------------------------------ 2. sem search
print("=" * 70, "\n2. SEM 'search' (catálogo inteiro?)")
st, c = get(PRODUTOS, {"limit": 10, "page": 1})
print(f"status {st} | count={c.get('count') if isinstance(c, dict) else '?'} | "
      f"nomes: {[i.get('name', '')[:40] for i in (c.get('data') or [])[:5]] if isinstance(c, dict) else resumo(c)}")

# ------------------------------------------------------------ 3. parâmetros
# Valores tirados do próprio produto quando existirem
cat = None
for chave in ("categories", "category", "categoryIds", "categoryId", "department"):
    v = item.get(chave)
    if v:
        cat = v[0] if isinstance(v, list) else v
        cat = cat.get("_id") or cat.get("id") or cat.get("name") if isinstance(cat, dict) else cat
        break
marca = item.get("brandId") or item.get("brand") or item.get("organizationId")
if isinstance(marca, dict):
    marca = marca.get("_id") or marca.get("id")

print("=" * 70, f"\n3. PARÂMETROS (categoria detectada={cat!r}, marca/loja={marca!r})")
testes = [
    ("category", cat or "bebidas"), ("categoryId", cat or "bebidas"), ("categories", cat or "bebidas"),
    ("brandId", marca), ("organizationId", item.get("organizationId")),
    ("sort", "discount"), ("sortBy", "discount"), ("orderBy", "discount"),
    ("minDiscount", 30), ("hasDiscount", "true"),
]
for nome, valor in testes:
    if valor in (None, ""):
        print(f"  {nome:15} — sem valor para testar")
        continue
    st, c = get(PRODUTOS, {"search": "vinho", "limit": 10, "page": 1, nome: valor})
    if st != 200:
        print(f"  {nome:15} = {str(valor)[:30]:30} → {st}: {resumo(c, 200)}")
        continue
    novos = ids(c)
    efeito = "IGNORADO (mesmo resultado)" if novos == base_ids else \
        f"MUDOU o resultado (count {base.get('count')} → {c.get('count')})"
    print(f"  {nome:15} = {str(valor)[:30]:30} → {efeito}")

# ------------------------------------------------------------ 4. endpoints
print("=" * 70, "\n4. ENDPOINTS DE APOIO")
for caminho in ("/affiliate/categories", "/affiliate/brands", "/affiliate/organizations",
                "/affiliate/products/categories", "/affiliate/stores"):
    st, c = get(f"{LOMADEE_API}{caminho}", {"limit": 50, "page": 1})
    if st == 200 and isinstance(c, dict):
        dados = c.get("data") or []
        print(f"  {caminho:32} → 200, count={c.get('count')} | exemplo: {resumo(dados[:1], 250)}")
        nomes = [d.get("name") for d in dados if isinstance(d, dict) and d.get("name")]
        if nomes:
            print(f"      nomes: {', '.join(map(str, nomes[:50]))}")
    else:
        print(f"  {caminho:32} → {st}: {resumo(c, 150)}")
