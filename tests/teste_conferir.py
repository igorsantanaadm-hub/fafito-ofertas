"""
Testes da conferência de preço antes do repost no Geral (src/conferir.py). SEM internet e SEM chaves:
  python tests/teste_conferir.py
"""

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import aliexpress_fetch as ali  # noqa: E402
import main  # noqa: E402
main.ofertas_sem_nicho = lambda cfg, log, *a: []  # testado em teste_novidades.py (aqui iria à internet)
import shopee_fetch as shp  # noqa: E402
from conferir import conferir  # noqa: E402

falhas = []
AGORA = datetime.now(timezone.utc)


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperava {esperado!r}, veio {obtido!r}")


def h(horas):
    return (AGORA - timedelta(hours=horas)).isoformat()


def prod(fonte, preco=100, **extra):
    ids = {"aliexpress": "ali-111", "shopee": "shp-222", "amazon": "amz-B0", "lomadee": "lmd-1"}
    return {"itemId": ids[fonte], "productName": "Fone", "priceMin": round(preco * 100_000), "priceDiscountRate": 0.5,
            "fonte": fonte, "offerLink": "https://x", "productLink": "https://shopee.com.br/product/9/222", **extra}


def resumo(r):
    """Preço em reais do que vai sair, ou None."""
    return r[0] and r[0]["priceMin"] / 100_000


ali.APP_KEY = ali.APP_SECRET = ali.TRACKING_ID = "x"
shp.APP_ID = shp.SECRET = "x"
CHAVE = "aliexpress_affiliate_productdetail_get_response"


def loja_ali(preco, original=200, pid=111):
    ali._chamar = lambda *a, **k: {CHAVE: {"resp_result": {"resp_code": 200, "result": {"products": {"product": [
        {"product_id": pid, "target_sale_price": str(preco), "target_original_price": str(original)}]}}}}}


class Resp:
    def __init__(self, corpo):
        self.corpo = corpo

    def raise_for_status(self):
        pass

    def json(self):
        return self.corpo


def loja_shp(*nos, **corpo):
    shp.requests.post = lambda *a, **k: Resp(corpo or {"data": {"productOfferV2": {"nodes": list(nos)}}})


p = prod("aliexpress", _menor_preco_dias=20)
for nome, preco, sai, dias in [("igual", 100, 100, 20), ("subiu", 110, None, None), ("baixou", 80, 80, 20),
                               ("subiu centavos", 101, 101, None), ("metade: estranho", 40, None, None)]:
    loja_ali(preco)
    r = conferir(p, h(30))
    confere(f"AliExpress {nome}", (resumo(r), r[0] and r[0].get("_menor_preco_dias")), (sai, dias))
loja_ali(80)
confere("desconto recalculado", conferir(p, h(1))[0]["priceDiscountRate"], 0.6)
confere("não muda o produto do log", p["priceMin"], 10_000_000)
loja_ali(100, original=100)
confere("AliExpress sem desconto", conferir(p, h(1))[0], None)
loja_ali(100, pid=999)
confere("AliExpress: produto sumiu", conferir(p, h(1))[0], None)
ali._chamar = lambda *a, **k: {CHAVE: {"resp_result": {"resp_code": 405, "resp_msg": "The result is empty"}}}
confere("AliExpress: resultado vazio", conferir(p, h(1))[0], None)


def cai(*a, **k):
    raise RuntimeError("fora do ar")


ali._chamar = cai
confere("API fora do ar, post recente", resumo(conferir(p, h(1))), 100)
confere("API fora do ar, post antigo", conferir(p, h(7))[0], None)
ali._chamar = lambda *a, **k: {}
confere("resposta vazia não é produto esgotado", resumo(conferir(p, h(1))), 100)

s = prod("shopee")
no = {"itemId": 222, "priceMin": "100.00", "priceDiscountRate": 40, "offerLink": "https://s"}
loja_shp(no)
r = conferir(s, h(30))
confere("Shopee igual", (resumo(r), r[0]["priceDiscountRate"], r[0]["offerLink"]), (100, 0.4, "https://x"))
loja_shp(dict(no, priceMin="130.00"))
confere("Shopee subiu", conferir(s, h(1))[0], None)
loja_shp()
confere("Shopee acabou", conferir(s, h(1))[0], None)
loja_shp(errors=[{"message": "System Error"}])
confere("Shopee com erro, recente", resumo(conferir(s, h(1))), 100)
confere("Shopee com erro, antigo", conferir(s, h(9))[0], None)
tg = dict(s, _origem_tg="canal/1")
loja_shp(dict(no, priceMin="60.00"))
confere("Shopee do Telegram mantém o preço do post", resumo(conferir(tg, h(1))), 100)
loja_shp(dict(no, priceMin="130.00"))
confere("Shopee do Telegram com cupom não compara", resumo(conferir(dict(tg, _cupom="VALE"), h(1))), 100)
confere("Shopee do Telegram com cupom, antigo", conferir(dict(tg, _cupom="VALE"), h(9))[0], None)

for fonte in ("amazon", "lomadee"):
    confere(f"{fonte} recente", resumo(conferir(prod(fonte), h(2.9))), 100)
    confere(f"{fonte} antigo", conferir(prod(fonte), h(3.1))[0], None)
    confere(f"{fonte} sem data", conferir(prod(fonte), "")[0], None)
    confere(f"{fonte}, limite do config", resumo(conferir(prod(fonte), h(7), 8)), 100)

# --- a rodada do Geral: o primeiro subiu, entra o segundo do mesmo canal, com o preço novo
with tempfile.TemporaryDirectory() as tmp:
    main.PROJECT_ROOT = Path(tmp)
    pasta = Path(tmp) / "channels" / "tech"
    pasta.mkdir(parents=True)
    itens = [("ali-111", "Teclado Mecânico Redragon", 99), ("ali-333", "Webcam Logitech Full HD", 90)]
    log = json.dumps([{"itemId": i, "nome": n, "score": sc, "postado_em": h(20),
                       "produto_data": dict(prod("aliexpress"), itemId=i, productName=n)} for i, n, sc in itens])
    (pasta / "posts_log.json").write_text(log, encoding="utf-8")
    precos = {"111": 150, "333": 90}

    def detalhe(metodo, product_ids="", **k):
        return {CHAVE: {"resp_result": {"resp_code": 200, "result": {"products": {"product": [
            {"product_id": int(product_ids), "target_sale_price": precos[product_ids],
             "target_original_price": 200}]}}}}}
    ali._chamar = detalhe
    postados = []
    main.postar_oferta = lambda canal, p, extra="": postados.append((p["itemId"], p["priceMin"]))
    main._encerrar_com_falhas = lambda f: None
    meio_dia = datetime(2026, 12, 30, 15, tzinfo=timezone.utc)  # 12h em Brasília, dentro da janela
    main.agora_utc = lambda: meio_dia
    main.run_geral({"telegram_channel": "x", "canais_filiais": ["tech"]}, Path(tmp) / "channels/geral/posts_log.json")
    confere("Geral pula o que subiu e usa o preço novo", postados, [("ali-333", 9_000_000)])
    confere("log do canal de nicho não muda", (pasta / "posts_log.json").read_text(encoding="utf-8"), log)

if falhas:
    print("FALHOU:\n" + "\n".join(falhas))
    sys.exit(1)
print("✅ testes da conferência de preço ok")
