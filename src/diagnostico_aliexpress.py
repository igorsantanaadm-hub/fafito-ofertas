"""
diagnostico_aliexpress.py — Mostra o que a API do AliExpress devolve para a conta.
Não posta nada. Rodar pelo workflow "Diagnóstico AliExpress (não posta)".

1. Árvore de categorias (para preencher aliexpress_categorias no config.yml)
2. Campos de um produto de exemplo (comissão, prazo de entrega etc.)
3. Quantos produtos sobram com o filtro de entrega rápida
4. Promoções oficiais em destaque
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import aliexpress_fetch as A


def secao(titulo):
    print(f"\n{'=' * 70}\n{titulo}\n{'=' * 70}")


def main():
    if not A.configurado():
        print("Sem credenciais do AliExpress (ALIEXPRESS_APP_KEY/SECRET/TRACKING_ID)")
        sys.exit(1)

    secao("1. CATEGORIAS (id | nome | id da categoria-mãe)")
    try:
        corpo = A._chamar("aliexpress.affiliate.category.get")
        cats = ((A._resultado(corpo, "aliexpress_affiliate_category_get_response")
                 .get("categories") or {}).get("category")) or []
        maes = [c for c in cats if not c.get("parent_category_id")]
        filhas = {}
        for c in cats:
            if c.get("parent_category_id"):
                filhas.setdefault(str(c["parent_category_id"]), []).append(c)
        print(f"{len(cats)} categorias ({len(maes)} principais)")
        for m in sorted(maes, key=lambda c: str(c.get("category_name"))):
            print(f"\n{m.get('category_id')} | {m.get('category_name')}")
            for f in sorted(filhas.get(str(m.get("category_id")), []), key=lambda c: str(c.get("category_name"))):
                print(f"    {f.get('category_id')} | {f.get('category_name')}")
    except Exception as e:
        print(f"Erro ao listar categorias: {e}")

    secao("2. PRODUTO DE EXEMPLO ('smartwatch') — todos os campos")
    try:
        itens = A.buscar_keyword("smartwatch")
        print(f"{len(itens)} produtos")
        if itens:
            print(json.dumps(itens[0], ensure_ascii=False, indent=2)[:3000])
            com = [A._num(i.get("commission_rate")) for i in itens]
            hot = [A._num(i.get("hot_product_commission_rate")) for i in itens]
            print(f"\ncommission_rate: min {min(com)} / máx {max(com)}")
            print(f"hot_product_commission_rate: min {min(hot)} / máx {max(hot)}")
    except Exception as e:
        print(f"Erro: {e}")

    secao("3. HOT PRODUCTS ('smartwatch')")
    try:
        itens = A.buscar_keyword("smartwatch", metodo="aliexpress.affiliate.hotproduct.query")
        print(f"{len(itens)} produtos")
        for i in itens[:5]:
            print(f"  {i.get('hot_product_commission_rate') or i.get('commission_rate')} | "
                  f"R$ {i.get('target_sale_price')} | {str(i.get('product_title'))[:60]}")
    except Exception as e:
        print(f"Erro: {e}")

    secao("4. ENTREGA RÁPIDA ('smartwatch', delivery_days)")
    for dias in (None, 10, 7, 5, 3):
        try:
            n = len(A.buscar_keyword("smartwatch", entrega_dias=dias))
            print(f"  {'sem filtro' if dias is None else f'até {dias} dias'}: {n} produtos")
        except Exception as e:
            print(f"  {dias} dias: erro {e}")

    secao("6. VÍDEO DO ANÚNCIO (product_video_url)")
    for termo in ("ventilador", "fone bluetooth", "air fryer", "organizador", "luminaria"):
        try:
            itens = A.buscar_keyword(termo)
            com = [i for i in itens if i.get("product_video_url")]
            print(f"  {termo}: {len(com)} de {len(itens)} produtos com vídeo")
            for i in com[:3]:
                n = A._normalizar(i, 0) or {}
                print("    " + json.dumps({"product_id": i.get("product_id"), "titulo": str(i.get("product_title"))[:80],
                                           "preco": i.get("target_sale_price"), "original": i.get("target_original_price"),
                                           "imagem": i.get("product_main_image_url"), "video": i.get("product_video_url"),
                                           "video_aceito": n.get("video", "")}, ensure_ascii=False))
        except Exception as e:
            print(f"  {termo}: erro {e}")

    secao("5. PROMOÇÕES EM DESTAQUE")
    try:
        for p in A.listar_promocoes():
            print(f"  {p.get('promo_name')} | {p.get('product_num')} produtos | {str(p.get('promo_desc'))[:80]}")
    except Exception as e:
        print(f"Erro: {e}")


if __name__ == "__main__":
    main()
