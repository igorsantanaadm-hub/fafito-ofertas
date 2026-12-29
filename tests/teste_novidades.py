"""
Testes do rastreio por sub-ID, da página da bio, do texto do X, da nota explicada e da arte
de story. Rodam SEM internet e SEM chaves:
  python tests/teste_novidades.py
"""

import io
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import bio  # noqa: E402
import buffer_redes  # noqa: E402
import lomadee_fetch  # noqa: E402
import rastreio  # noqa: E402
import story_arte  # noqa: E402
from curator import calcular_score, explicar_score, partes_score  # noqa: E402

falhas = []


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperava {esperado!r}, veio {obtido!r}")


# --- sub-ID
confere("sub-ID do canal", rastreio.sub_id("tg", "pet"), "tg-pet")
confere("sub-ID limpa o nome", rastreio.sub_id("bio", "Relógios & Cia"), "bio-relgioscia")
confere("origem de volta", rastreio.origem_do_sub_id("video-casa"), ("video", "casa"))
confere("origem desconhecida", rastreio.origem_do_sub_id("fafito_pet"), ("", "fafito_pet"))

# --- link com a origem: Lomadee gera outro link (uma vez); as outras lojas ficam com o de sempre
pedidos = []
lomadee_fetch.link_com_mdasc = lambda p, mdasc: pedidos.append(mdasc) or f"https://lmd.ee/x?mdasc={mdasc}"
lmd = {"fonte": "lomadee", "offerLink": "https://lmd.ee/x?mdasc=tg-pet", "_sub_id": "tg-pet",
       "_lomadee_org": "o1", "productLink": "https://loja/x"}
confere("lomadee bio", rastreio.link_com_origem(lmd, "bio", "pet"), "https://lmd.ee/x?mdasc=bio-pet")
rastreio.link_com_origem(lmd, "bio", "pet")
confere("lomadee pede uma vez só", pedidos, ["bio-pet"])
confere("lomadee mesma origem do post", rastreio.link_com_origem(lmd, "tg", "pet"), lmd["offerLink"])
ali = {"fonte": "aliexpress", "offerLink": "https://s.click.aliexpress.com/e/1"}
confere("aliexpress fica igual", rastreio.link_com_origem(ali, "bio", "pet"), ali["offerLink"])
amz = {"fonte": "amazon", "offerLink": "https://www.amazon.com.br/dp/X?tag=fafito-20"}
confere("amazon nunca muda", rastreio.link_com_origem(amz, "video", "tech"), amz["offerLink"])
lomadee_fetch.link_com_mdasc = lambda p, mdasc: ""
sem = {"fonte": "lomadee", "offerLink": "https://lmd.ee/y", "_lomadee_org": "o1", "productLink": "https://l/y"}
confere("lomadee falhou: link de sempre", rastreio.link_com_origem(sem, "bio", "pet"), "https://lmd.ee/y")

# --- bio: só as recentes, mais novas primeiro, com o link da bio quando existe
agora = datetime.now(timezone.utc)
h = lambda horas: (agora - timedelta(hours=horas)).isoformat(timespec="seconds")  # noqa: E731
prod = lambda i, **x: dict({"itemId": i, "productName": f"P{i}", "priceMin": 5_000_000,  # noqa: E731
                            "priceDiscountRate": 0.5, "offerLink": f"https://o/{i}", "imagem": "https://f/i.jpg"}, **x)
log = [{"itemId": "velho", "postado_em": h(24 * 8), "produto_data": prod("velho")},
       {"itemId": "cmp-1", "postado_em": h(1)},
       {"itemId": "a", "postado_em": h(5), "produto_data": prod("a", _link_bio="https://o/a?mdasc=bio-pet")},
       {"itemId": "b", "postado_em": h(1), "produto_data": prod("b")}]
rec = bio.recentes(log)
confere("bio ids", [o["id"] for o in rec], ["b", "a"])
confere("bio link da bio", rec[1]["link"], "https://o/a?mdasc=bio-pet")
confere("bio preço e original", (rec[0]["preco"], rec[0]["original"]), (50.0, 100.0))

# --- X: o link nunca é cortado
link = "https://s.click.aliexpress.com/e/" + "x" * 300
t = buffer_redes.texto_x("CHAMADA\n\n", "Nome muito comprido " * 30, f"\nPor R$ 10,00\n\n👉 {link}\n\n#ofertas")
confere("X cabe", buffer_redes.tamanho_x(t) <= 280, True)
confere("X mantém o link", link in t, True)
confere("X link conta 23", buffer_redes.tamanho_x("ver https://a.com/" + "y" * 100), 4 + 23)
curto = buffer_redes.texto_x("", "Fone", "\n👉 https://a.com/1")
confere("X curto fica igual", curto, "Fone\n👉 https://a.com/1")

# --- nota explicada soma o mesmo que a nota
p = {"priceDiscountRate": 0.42, "ratingStar": 4.6, "sales": 1500, "freeShipping": None,
     "comissao": 8, "fonte": "aliexpress", "_termo": "x"}
partes = partes_score(p)
confere("nota = partes", calcular_score(p), round(sum(x[1] for x in partes) * 100 / sum(x[2] for x in partes)))
confere("explicação", explicar_score(p),
        "desconto 32/40 · avaliação 20/25 · vendas 15/20 · comissão 7/10 · envio nacional 5/15")

# --- arte de story
from PIL import Image  # noqa: E402

foto = io.BytesIO()
Image.new("RGB", (500, 700), "#ccc").save(foto, "JPEG")
jpg = story_arte.gerar({"productName": "Air Fryer 4L", "priceMin": 29_990_000, "priceDiscountRate": 0.3},
                       "casa", foto.getvalue())
confere("story 1080x1920", Image.open(io.BytesIO(jpg)).size if jpg else None, (1080, 1920))
confere("story sem foto", story_arte.gerar({"productName": "x", "priceMin": 1}, "casa", None), None)

# --- canais públicos do Telegram (telegram_fontes.py)
import telegram_fontes as tf  # noqa: E402
from publisher import formatar_mensagem  # noqa: E402

confere("canal @", tf.canal_da_url("@promos_br"), "promos_br")
confere("canal t.me/s", tf.canal_da_url("https://t.me/s/promos_br"), "promos_br")
confere("convite privado", tf.canal_da_url("https://t.me/+AbCdEf"), None)
confere("joinchat", tf.canal_da_url("t.me/joinchat/xyz"), None)

for texto, esperado in [
    ("De R$ 199,90 por R$ 99,90", (99.9, 199.9)),
    ("Fone R$ 99,90 + frete a partir de R$ 12,00", (99.9, None)),
    ("R$ 199,90 ou 10x de R$ 19,99", (199.9, None)),
    ("Frete grátis por R$ 99,90", (99.9, None)),
    ("De R$ 1.299,90 por R$ 899,00 no pix", (899.0, 1299.9)),
    ("~R$ 300~ R$ 150", (150.0, 300.0)),
    ("Cashback de R$ 20 — por R$ 80", (80.0, None)),
    # 27/12: abatimento, cashback depois do valor e frete com muitas palavras viravam o preço
    ("Fone\nR$ 199,90\nR$ 10 de cashback", (199.9, None)),
    ("Air Fryer R$ 299,90 com cupom de R$ 50", (299.9, None)),
    ("Cafeteira\nR$ 349,00\nR$ 40 OFF no cupom CASA40", (349.0, None)),
    ("TV por R$ 1.999\ndesconto de R$ 300 no pix", (1999.0, None)),
    ("frete para todo o estado de São Paulo e Rio R$ 15\nR$ 199,90", (199.9, None)),
    ("R$ 89,90 com cupom", (89.9, None)),
    ("Desconto de R$ 199,90 por R$ 99,90", (99.9, 199.9)),
    ("Frete Full por R$ 99,90", (99.9, None)),
    ("Frete Full de R$ 149,90 por R$ 99,90", (99.9, 149.9)),
    ("Frete rápido, por R$ 99", (99.0, None)),
    ("R$ 99,90\nfrete sai por R$ 12", (99.9, None)),
]:
    confere(f"preço: {texto}", tf.extrair_precos(texto), esperado)

confere("cupom de verdade", tf.extrair_cupom("Use o cupom: VALE10 no app"), "VALE10")
confere("cupom inventado", tf.extrair_cupom("use o cupom abaixo"), "")
confere("fala de cupom", tf.fala_de_cupom("aplique o cupom no carrinho"), True)
confere("nome", tf.extrair_nome("🔥🔥 OFERTA\nFone JBL Tune 510BT Bluetooth\nDe R$ 299 por R$ 199\nhttps://amzn.to/x"),
        "Fone JBL Tune 510BT Bluetooth")

pagina = """<html><div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="promos_br/10">
<div class="tgme_widget_message_text js-message_text" dir="auto">🔥 Air Fryer Mondial 4L Family<br/>De R$ 499,90 por R$ 299,90<br/>
<a href="https://www.amazon.com.br/dp/B0ABCDEF12?tag=outro-20" target="_blank">https://www.amazon.com.br/dp/B0ABCDEF12?tag=ou...</a></div>
<time datetime="DATA" class="time">10:00</time></div></div>
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="promos_br/11">
<div class="tgme_widget_message_text js-message_text" dir="auto">Tênis Corrida Olympikus<br/>R$ 189,90 com cupom no app<br/>
<a href="https://www.amazon.com.br/dp/B0ZZZZZZZ1">link</a></div><time datetime="DATA" class="time">10:05</time></div></div>
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message" data-post="promos_br/12">
<div class="tgme_widget_message_text js-message_text" dir="auto">Caneca Térmica Stanley Original<br/>De R$ 250 por R$ 150<br/>
<a href="https://shopee.com.br/Caneca-i.123.456">https://shopee.com.br/Caneca-i.123.456</a></div><time datetime="DATA" class="time">10:06</time></div></div>
</html>""".replace("DATA", (agora - timedelta(minutes=30)).isoformat())
posts = tf.ler_posts(pagina)
confere("prévia: posts", [p["id"] for p in posts], [10, 11, 12])
confere("prévia: link inteiro", "https://www.amazon.com.br/dp/B0ABCDEF12?tag=outro-20" in posts[0]["texto"], True)

tf.baixar_canal = lambda canal: tf.ler_posts(pagina)
tf.fontes_comuns = lambda: {}  # o teste não depende da lista real em channels/fontes_telegram.yml
import os  # noqa: E402
os.environ.pop("SHOPEE_APP_ID", None)
os.environ.pop("ALIEXPRESS_APP_KEY", None)
prods = tf.buscar_produtos_telegram("casa", {"fontes_telegram": ["@promos_br"]})
confere("telegram: só a Amazon sem cupom (Shopee sem API, cupom sem código)", [p["itemId"] for p in prods], ["amz-B0ABCDEF12"])
p = prods[0]
confere("telegram: link com a SUA tag", p["offerLink"], "https://www.amazon.com.br/dp/B0ABCDEF12?tag=fafito-20")
confere("telegram: preço e desconto do post", (p["priceMin"], p["priceDiscountRate"]), (29_990_000, 0.4001))
confere("telegram: hora do preço", bool(p.get("_preco_em")), True)
confere("telegram: tag por canal", tf.buscar_produtos_telegram("casa", {"fontes_telegram": ["promos_br"], "amazon_tag": "fafitocasa-20"})[0]["offerLink"],
        "https://www.amazon.com.br/dp/B0ABCDEF12?tag=fafitocasa-20")
confere("telegram: post velho fica de fora", tf.buscar_produtos_telegram("casa", {"fontes_telegram": ["promos_br"]},
                                                                        agora=agora + timedelta(hours=5)), [])
msg = formatar_mensagem(dict(p, _canal="casa", _cupom="VALE10"), botao=True)
confere("post mostra o cupom", "🏷️ Cupom: `VALE10`" in msg, True)

# --- lista comum, repetidos entre canais e regras novas do leitor
tf.fontes_comuns = lambda: {"canais": ["promos_br", "https://t.me/promos_br"], "horas": 3}
confere("lista comum sem repetir canal", len(tf.buscar_produtos_telegram("casa", {})), 1)
confere("canal pode recusar a lista comum",
        tf.buscar_produtos_telegram("casa", {"fontes_telegram_comuns": False}), [])
tf.fontes_comuns = lambda: {}

import json  # noqa: E402
import tempfile  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    raiz_real, tf.RAIZ = tf.RAIZ, Path(tmp)
    for canal_log, horas in (("pet", 2), ("geral", 1)):
        (Path(tmp) / "channels" / canal_log).mkdir(parents=True)
        (Path(tmp) / "channels" / canal_log / "posts_log.json").write_text(
            json.dumps([{"itemId": "amz-B0ABCDEF12", "postado_em": h(horas)}]), encoding="utf-8")
    confere("repetido em outro canal fica de fora",
            tf.buscar_produtos_telegram("casa", {"fontes_telegram": ["promos_br"]}), [])
    confere("o próprio canal e o Geral não contam", tf.postados_em_outros("pet", agora), set())
    tf.RAIZ = raiz_real

for texto, esperado in [
    ("de 115,00 por 47,94", (47.94, 115.0)),
    ("por 104,04 à vista", (104.04, None)),
    ("📉 19% OFF\nR$ 1.439,00", (1439.0, 1776.54)),
    ("R$ 50,00 ou 12x de R$ 5,00 — limite de R$ 30", (50.0, None)),
]:
    confere(f"preço: {texto!r}", tf.extrair_precos(texto), esperado)

confere("cupom em moedas não é código", tf.extrair_cupom("Cupom: 631 moedas"), "")
confere("cupons no plural", tf.extrair_cupom("Cupons: BLACK20"), "BLACK20")
confere("condições", tf.condicoes("Ative o cupom no anúncio. Programe e Poupe, exclusivo no app, Prime"),
        [tf.CUPOM_NA_PAGINA, "Preço com Programe e Poupe", "Preço no app", "Preço para assinantes Prime"])
for texto, esperado in [
    ("PELO MENOS ORGANIZE SUA GELADEIRA\nOrganizador de Geladeira Kit 6 peças\nR$ 49,90", "Organizador de Geladeira Kit 6 peças"),
    ("✅ Frete grátis\n- entrega rápida\nMouse Logitech Lift Vertical por R$ 251,92 na Amazon", "Mouse Logitech Lift Vertical"),
    ("Café em Grãos Orfeu 1kg - Oferta Amazon\nPor 104,04", "Café em Grãos Orfeu 1kg"),
    ("só hoje, corre que acaba\nKindle 11ª geração\nR$ 499", "Kindle 11ª geração"),
]:
    confere(f"nome: {texto.splitlines()[0]}", tf.extrair_nome(texto), esperado)

# Cupom sem código: só vale se o post disser que ele se ativa na página do produto
post = lambda t: {"id": 1, "texto": t, "data": agora.isoformat()}  # noqa: E731
confere("cupom só no app sem código: fora",
        tf.oferta_do_post(post("Tênis R$ 99 com cupom no app https://www.amazon.com.br/dp/B0ZZZZZZZ1"), "x"), None)
o = tf.oferta_do_post(post("Tênis R$ 99\nAtive o cupom no anúncio\nhttps://www.amazon.com.br/dp/B0ZZZZZZZ1"), "x")
confere("cupom na página: entra com aviso", (o or {}).get("condicoes"), [tf.CUPOM_NA_PAGINA])

# Links curtos: Location (link.amazon), Refresh (tecno.click) e nunca uma página da loja
class Resp:
    def __init__(self, headers): self.headers = headers
    def __enter__(self): return self
    def __exit__(self, *a): return False

rotas = {"https://link.amazon/abc": {"Location": "https://www.amazon.com.br/dp/B09J1TB35S?tag=deles-20"},
         "https://tecno.click/q": {"Refresh": "0; url=https://amzn.to/xyz"},
         "https://amzn.to/xyz": {"Location": "https://www.amazon.com.br/gp/product/B07V7H5VHK"},
         "https://s.click.aliexpress.com/e/_k": {"Location": "https://pt.aliexpress.com/item/1005001234567890.html"}}
pedidos_rede = []
get_real = tf.requests.get
tf.requests.get = lambda url, **kw: pedidos_rede.append(url) or Resp(rotas.get(url, {}))
confere("link.amazon", tf.identificar("https://link.amazon/abc"), ("amazon", "B09J1TB35S"))
confere("Refresh + amzn.to", tf.identificar("https://tecno.click/q"), ("amazon", "B07V7H5VHK"))
confere("s.click", tf.identificar("https://s.click.aliexpress.com/e/_k"), ("aliexpress", "1005001234567890"))
rotas["https://meli.la/abc"] = {"Location": "https://www.mercadolivre.com.br/social/fulano?ref=XYZ"}
rotas["https://s.shopee.com.br/a1"] = {"Location": "https://shopee.com.br/opaanlp/1509845472/47909725592?x=1"}
rotas["https://s.shopee.com.br/cupons"] = {"Location": "https://shopee.com.br/m/cupom-de-desconto"}
rotas["https://tecno.click/ml"] = {"Refresh": "0; url=https://www.mercadolivre.com.br/p/MLB80743912?matt_tool=1"}
confere("ML: vitrine", tf.identificar("https://meli.la/abc"),
        ("mercadolivre", "https://www.mercadolivre.com.br/social/fulano?ref=XYZ"))
confere("ML: catálogo sem a etiqueta dos outros", tf.identificar("https://tecno.click/ml"),
        ("mercadolivre", "https://www.mercadolivre.com.br/p/MLB80743912"))
confere("ML: anúncio", tf._ml("https://produto.mercadolivre.com.br/MLB-123-fone-_JM?a=1"),
        "https://produto.mercadolivre.com.br/MLB-123-fone-_JM")
confere("Shopee: link do app", tf.identificar("https://s.shopee.com.br/a1"),
        ("shopee", "https://shopee.com.br/product/1509845472/47909725592"))
o = tf.oferta_do_post(post("Placa de Video RTX 5060\nR$ 3878\nResgate todos os cupons desta página:\n"
                           "https://s.shopee.com.br/cupons\nLink: https://s.shopee.com.br/a1"), "x")
confere("Shopee: pula a página de cupons e avisa", (o["chave"][-11:], o["preco"], o["condicoes"]),
        ("47909725592", 3878.0, [tf.CUPONS_DA_LOJA]))
VITRINE = ('<meta property="og:title" content="Loção Cereja 200ml - R$ 54,90">'
           '<meta property="og:image" content="https://http2.mlstatic.com/D_1.webp">'
           '{"id":"card-featured","x":{"polycards":[{"metadata":{"id":"MLB6","url":"www.mercadolivre.com.br\\u002Flocao\\u002Fp\\u002FMLB65736033"},'
           '"components":[{"price":{"previous_price":{"value":69.9},"current_price":{"value":54.9}}}]},'
           '{"metadata":{"id":"MLB9","url":"www.mercadolivre.com.br/p/MLB999"}}]}}')
confere("ML: destaque da vitrine", tf.produto_da_vitrine(VITRINE),
        {"url": "https://www.mercadolivre.com.br/p/MLB65736033", "nome": "Loção Cereja 200ml", "preco": 54.9,
         "antigo": 69.9, "imagem": "https://http2.mlstatic.com/D_1.webp"})
confere("ML: vitrine sem destaque", tf.produto_da_vitrine('{"id":"card-featured","polycards":[]}'), None)
confere("nunca abre a loja", [u for u in pedidos_rede if tf._host(u).endswith(("amazon.com.br", "pt.aliexpress.com", "mercadolivre.com.br"))
         or tf._host(u) == "shopee.com.br"], [])
orc = {"resolver": 1}
tf.oferta_do_post(post("A R$ 10 https://desconhecido.io/1 https://outro.io/2"), "x", orc)
confere("orçamento de encurtadores", sum(u.startswith(("https://desconhecido", "https://outro")) for u in pedidos_rede), 1)

# Mercado Livre do começo ao fim: vitrine → produto, com a SUA etiqueta, foto e preço "De"
class Pagina(Resp):
    status_code, text = 200, VITRINE
baixar_real, tf.baixar_canal = tf.baixar_canal, lambda c: [post("Loção Corporal Cereja 200ml\npor 34,90 à vista\nhttps://meli.la/abc")]
tf.requests.get = lambda url, **kw: Pagina({}) if "/social/" in url else Resp(rotas.get(url, {}))
ml = tf.buscar_produtos_telegram("beleza", {"fontes_telegram": ["promos_br"]})
confere("ML: produto pronto", [(p["itemId"], p["offerLink"], p["priceMin"], p["priceDiscountRate"], p["imagem"][-8:]) for p in ml],
        [("ml-MLB65736033", "https://www.mercadolivre.com.br/p/MLB65736033?matt_word=fafito&matt_tool=65165545",
          3_490_000, 0.5007, "D_1.webp")])
class Verificacao(Resp):
    status_code, text = 302, ""
tf.requests.get = lambda url, **kw: Verificacao({}) if "/social/" in url else Resp(rotas.get(url, {}))
confere("ML: pediu verificação, fica de fora", tf.buscar_produtos_telegram("beleza", {"fontes_telegram": ["promos_br"]}), [])
tf.baixar_canal = baixar_real
tf.requests.get = get_real

from curator import passa_regras  # noqa: E402
tg = {"_origem_tg": "x/1", "fonte": "mercadolivre", "priceDiscountRate": 0.0}
confere("sem preço De: entra", passa_regras(tg, 0, 70, 25), True)
confere("desconto baixo conhecido: não entra", passa_regras(dict(tg, priceDiscountRate=0.1), 0, 70, 25), False)
confere("busca normal sem desconto: não entra", passa_regras({"fonte": "lomadee", "priceDiscountRate": 0}, 0, 70, 25), False)

import main as robo  # noqa: E402
robo.buscar_produtos_telegram = lambda canal, cfg: [
    {"itemId": "ml-1", "productName": "Creme Crocante Ovomaltine 260g", "priceMin": 1_500_000, "priceDiscountRate": 0.3,
     "ratingStar": None, "sales": None, "fonte": "mercadolivre", "_origem_tg": "x/1", "productLink": "https://ml/1"},
    {"itemId": "ml-2", "productName": "Mouse Gamer Redragon", "priceMin": 9_000_000, "priceDiscountRate": 0.5,
     "ratingStar": None, "sales": None, "fonte": "mercadolivre", "_origem_tg": "x/2", "productLink": "https://ml/2"},
    {"itemId": "ml-3", "productName": "Vinho Tinto Seco 750ml", "priceMin": 3_000_000, "priceDiscountRate": 0.5,
     "ratingStar": None, "sales": None, "fonte": "mercadolivre", "_origem_tg": "x/3", "productLink": "https://ml/3"}]
robo.classificar = lambda canal, nomes: ([("Ovomaltine" in n) for n in nomes], "teste")
robo.redator.aplicar = lambda p, canal: None
cfg_geral = {"max_sem_nicho": 2, "recusados": ["vinho"]}
confere("Geral: só a oferta sem nicho", [p["itemId"] for p in robo.ofertas_sem_nicho(cfg_geral, [])], ["ml-1"])
confere("Geral: não repete", robo.ofertas_sem_nicho(cfg_geral, [{"itemId": "ml-1", "nome": "x"}]), [])
robo.classificar = lambda canal, nomes: (None, "")
confere("Geral: sem IA não posta", robo.ofertas_sem_nicho(cfg_geral, []), [])

# --- Shopee: assinatura, busca por termo, números da API e link com sub-ID
import hashlib  # noqa: E402

import shopee_fetch as shp  # noqa: E402
import utils  # noqa: E402

tempo_real = utils.time.time
utils.time.time = lambda: 1700000000
cab = utils.sign_request("APP", "SEGREDO", "/graphql", '{"q":1}')["Authorization"]
utils.time.time = tempo_real
confere("Shopee assinatura", cab, "SHA256 Credential=APP, Timestamp=1700000000, Signature="
        + hashlib.sha256(b'APP1700000000{"q":1}SEGREDO').hexdigest())

n = shp._normalizar({"itemId": 99, "productName": "Fone", "priceMin": "189.90", "priceDiscountRate": 37,
                     "ratingStar": "4.8", "sales": 1500, "commissionRate": "0.08",
                     "productLink": "https://shopee.com.br/product/1/99", "offerLink": "https://s.shopee.com.br/a"})
confere("Shopee números", (n["itemId"], n["priceMin"], n["priceDiscountRate"], n["ratingStar"], n["comissao"]),
        ("shp-99", 18_990_000, 0.37, 4.8, 8.0))
confere("Shopee sem link de afiliado", shp._normalizar({"itemId": 1, "priceMin": "1"}), None)


class RespShp:
    def __init__(self, dado): self.dado = dado
    def json(self): return self.dado


consultas = []


def post_falso(url, data=None, **kw):
    q = __import__("json").loads(data)["query"]
    consultas.append(q)
    if "generateShortLink" in q:
        return RespShp({"data": {"generateShortLink": {"shortLink": "https://s.shopee.com.br/sub"}}})
    if '"erro"' in q:
        return RespShp({"errors": [{"message": "System Error"}]})
    return RespShp({"data": {"productOfferV2": {"nodes": [
        {"itemId": 1, "productName": "Fone", "priceMin": "50.00", "priceDiscountRate": 30,
         "productLink": "https://shopee.com.br/product/9/1", "offerLink": "https://s.shopee.com.br/x"},
        {"itemId": 2, "productName": "Sem link", "priceMin": "10.00"}]}}})


post_real = shp.requests.post
shp.requests.post = post_falso
shp.APP_ID, shp.SECRET = "APP", "SEGREDO"
prods = shp.buscar_produtos_shopee(["fone", "erro", "fone"], {})
confere("Shopee busca por termo", [(p["itemId"], p["_termo"]) for p in prods], [("shp-1", "fone")])
confere("Shopee termo vai na consulta, sem variável", all("$" not in q for q in consultas)
        and any('keyword: "fone"' in q for q in consultas), True)
sp = dict(prods[0], _canal="pet")
confere("Shopee link com sub-ID", rastreio.link_com_origem(sp, "tg", "pet"), "https://s.shopee.com.br/sub")
confere("Shopee sub-IDs na consulta", 'subIds: ["tg", "pet"]' in consultas[-1], True)
shp.requests.post = post_real
shp.APP_ID, shp.SECRET = "", ""
confere("Shopee sem chave: link da busca", rastreio.link_com_origem(dict(prods[0]), "bio", "pet"),
        "https://s.shopee.com.br/x")

if falhas:
    print("❌ " + str(len(falhas)) + " teste(s) falharam:\n- " + "\n- ".join(falhas))
    sys.exit(1)
print("✅ testes das novidades ok")
