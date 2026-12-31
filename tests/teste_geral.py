"""
Testes do canal Geral: produto trocado, ritmo, preço velho, nomes e --simular. SEM internet e SEM chaves:
  python tests/teste_geral.py
"""

import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import requests  # noqa: E402
import yaml  # noqa: E402


def sem_internet(*a, **k):
    raise AssertionError(f"o teste tentou ir à internet: {a[:1]}")


requests.get = requests.post = sem_internet

import conferir as cf  # noqa: E402
import main  # noqa: E402
import publisher  # noqa: E402
import redator  # noqa: E402
import ritmo  # noqa: E402
import shopee_fetch as shp  # noqa: E402
import telegram_fontes as tf  # noqa: E402
from comparar import divergencia  # noqa: E402
from curator import chave_produto  # noqa: E402
from nomes import cortar, nome_exibicao  # noqa: E402

falhas = []
BRT = timezone(timedelta(hours=-3))
CFG = yaml.safe_load((RAIZ / "channels/geral/config.yml").read_text(encoding="utf-8"))
GARMIN = "Garmin Venu 3 (45 mm) sai 43% mais barato em até 10x sem juros"
VENU_3S = "Garmin Relógio Venu 3s Cool Mint 41mm com Monitor Cardíaco de Pulso e GPS"


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperava {esperado!r}, veio {obtido!r}")


def brt(dia, hora, minuto=0, mes=12, ano=2026):
    return datetime(ano, mes, dia, hora, minuto, tzinfo=BRT)


# ------------------------------------------------------------------ 1. produto trocado
for nome, titulo, troca in [
    ("Garmin Venu 3 (45 mm)", VENU_3S, True),
    ("Garmin Venu 3 (45 mm)", "Garmin Venu 3, Relógio 45mm Preto", False),
    ("Garmin Venu 3 (45 mm)", "Garmin Venu 3 Relógio 41 mm", True),
    ("Garmin Venu 3s 41 mm", "Garmin Venu 3 41 mm", True),
    ("iPhone 15 128 GB", "Apple iPhone 15 (256 GB) – Preto", True),
    ("iPhone 15 128 GB", "Apple iPhone 15 (128GB) – Preto", False),
    ("iPhone 15", "Apple iPhone 15 Pro Max 256 GB", True),
    ("Galaxy S24 8GB 128GB", "Samsung Galaxy S24 8GB 256GB", True),
    ("Galaxy S24+ 256GB", "Samsung Galaxy S24 Plus 256 GB", False),
    ("SSD 1TB Kingston", "SSD Kingston NV2 1000GB", False),
    ("Fogão Elgin 1 Boca 127 V", "Fogão Portátil Elgin 1 Boca 220V", True),
    ("Fogão Elgin 1 Boca 110V", "Fogão Portátil Elgin 1 Boca 127V", False),
    ("Cafeteira 220 V", "Cafeteira Bivolt", False),
    ("Cafeteira 127V", "Cafeteira 110/220V", False),
    ("SSD Kingston 480GB", "SSD SanDisk 480GB", True),
    ("Capa para iPhone 15", "Capinha para iPhone 14", True),
    ("Rum Bacardi Big Apple 700ml", "Rum Bacardi Big Apple 980ml", True),
    # títulos reais da Amazon, lidos na prévia do Telegram
    ('Samsung Galaxy Fit3 Grafite 1.6"', 'Smartwatch Samsung Galaxy Fit3 Display 1.6" Grafite', False),
    ("Placa Mãe Gigabyte B760M Aorus Elite DDR5",
     "Placa mãe LGA 1700 - Gigabyte B760M Aorus Elite DDR5 (Micro ATX)", False),
    ("Samsung Galaxy Watch8 44mm LTE com Galaxy AI", "Samsung Galaxy Watch 8 44mm LTE Grafite", False),
]:
    confere(f"troca: {nome} | {titulo}", bool(divergencia(nome, titulo)), troca)

PAGINA = """<div class="tgme_widget_message_wrap x"><div data-post="fafitomoda/464">
<a class="tgme_widget_message_link_preview" href="https://amazon.com.br/dp/B0CDC6LH5W?tag=fafito-20">
<div class="link_preview_site_name accent_color" dir="auto">Amazon</div>
<div class="link_preview_title" dir="auto">%s</div></a></div>
<div class="tgme_widget_message_wrap x"><a class="tgme_widget_message_link_preview"
 href="https://www.amazon.com.br/dp/B000000001"><div class="link_preview_title">Amazon.com.br</div></a></div>
<div class="tgme_widget_message_wrap x">sem prévia</div>"""
confere("título na prévia do Telegram", tf.titulos_das_previas(PAGINA % VENU_3S), {"B0CDC6LH5W": VENU_3S})


class Pagina:
    status_code = 200

    def __init__(self, texto):
        self.text = texto

    def raise_for_status(self):
        pass


def previa(titulo):
    cf._previas.clear()
    tf.requests.get = (lambda url, **k: Pagina(PAGINA % titulo)) if titulo else sem_internet


def garmin(**extra):
    return {"itemId": "amz-B0CDC6LH5W", "productName": GARMIN, "priceMin": 269_900_000, "priceDiscountRate": 0.43,
            "fonte": "amazon", "offerLink": "https://www.amazon.com.br/dp/B0CDC6LH5W?tag=fafito-20",
            "productLink": "https://www.amazon.com.br/dp/B0CDC6LH5W?tag=fafito-20",
            "_preco_em": "29/12 às 18:13", "_origem_tg": "achadosdotb/16921", **extra}


uma_hora_depois = brt(29, 19, 21)
previa(VENU_3S)
r = cf.conferir(garmin(), "", 3, uma_hora_depois, "@fafitomoda")
confere("Garmin trocado não sai", r[0], None)
confere("Garmin: motivo no log", "venu 3 x venu 3s" in r[1] and "Venu 3s Cool Mint" in r[1], True)
previa("Garmin Venu 3 Relógio 45mm Preto")
r = cf.conferir(garmin(), "", 3, uma_hora_depois, "@fafitomoda")
confere("Garmin certo sai", (bool(r[0]), "produto confere" in r[1]), (True, True))
previa("")  # a prévia não abriu
r = cf.conferir(garmin(), "", 3, uma_hora_depois, "@fafitomoda")
confere("sem título: recente sai como não conferido", (bool(r[0]), "produto não conferido" in r[1]), (True, True))
confere("sem título: preço com mais de 3 h não sai", cf.conferir(garmin(), "", 3, brt(29, 21, 14), "@fafitomoda")[0], None)
r = cf.conferir(garmin(fonte="mercadolivre", itemId="ml-1", _titulo_loja=VENU_3S), "", 3, uma_hora_depois)
confere("título guardado da vitrine", r[0], None)

# Shopee: o título vem na mesma consulta do preço
shp.APP_ID = shp.SECRET = "x"
no_shopee = {"itemId": 222, "priceMin": "100.00", "priceDiscountRate": 40, "productName": "Galaxy A55 256GB"}
shp.detalhar = lambda loja, item: no_shopee
shopee = {"itemId": "shp-222", "productName": "Galaxy A55 128GB", "priceMin": 10_000_000, "priceDiscountRate": 0.4,
          "fonte": "shopee", "productLink": "https://shopee.com.br/product/9/222", "offerLink": "https://s",
          "_origem_tg": "x/1", "_preco_em": "29/12 às 10:00"}
confere("Shopee trocada não sai", cf.conferir(shopee, "", 3, uma_hora_depois)[0], None)
confere("Shopee certa sai", bool(cf.conferir(dict(shopee, productName="Galaxy A55 256 GB"), "", 3, uma_hora_depois)[0]), True)
confere("nome da busca da Shopee não é comparado",
        bool(cf.conferir({k: v for k, v in shopee.items() if k != "_origem_tg"}, "", 3, uma_hora_depois)[0]), True)

# ------------------------------------------------------------------ 2. ritmo
for quando, pode in [(brt(29, 7, 59), False), (brt(29, 8, 0), True), (brt(29, 21, 59), True), (brt(29, 22, 0), False),
                     (brt(30, 0, 35), False), (brt(30, 1, 46), False)]:  # as duas últimas: atrasos reais do cron
    confere(f"janela às {quando:%H:%M}", ritmo.motivo_para_esperar(CFG, [], quando) == "", pode)


def post(quando, canal="tech", **extra):
    return {"itemId": f"x{quando.timestamp()}", "nome": f"Produto {quando:%d%H%M}", "canal": canal,
            "postado_em": quando.astimezone(timezone.utc).isoformat(timespec="seconds"), **extra}


confere("14 min depois: espera", ritmo.motivo_para_esperar(CFG, [post(brt(29, 12))], brt(29, 12, 14)) != "", True)
confere("15 min depois: posta", ritmo.motivo_para_esperar(CFG, [post(brt(29, 12))], brt(29, 12, 15)), "")
manual = {"itemId": "man-1", "nome": "x", "produto_data": {"_preco_em": "29/12 às 12:00"}}  # postar_manual.py
confere("post manual conta no intervalo", ritmo.motivo_para_esperar(CFG, [manual], brt(29, 12, 10)) != "", True)
cheio_24 = [post(brt(29, 8) + timedelta(minutes=30 * i)) for i in range(24)]
confere("24 no dia: para", "limite de 24" in ritmo.motivo_para_esperar(CFG, cheio_24, brt(29, 21, 30)), True)
confere("23 no dia: posta", ritmo.motivo_para_esperar(CFG, cheio_24[:23], brt(29, 21, 30)), "")
confere("dia seguinte: posta", ritmo.motivo_para_esperar(CFG, cheio_24, brt(30, 8, 7)), "")
confere("o dia vira na meia-noite de Brasília, não na do UTC",
        "limite" in ritmo.motivo_para_esperar(CFG, cheio_24[1:] + [post(brt(29, 8, 1))], brt(29, 21, 50)), True)

with tempfile.TemporaryDirectory() as tmp:
    estado = Path(tmp) / "geral" / "estado.json"
    vezes, agora = [], brt(29, 8, 7)
    while agora < brt(30, 0):
        if ritmo.vez_do_sem_nicho(CFG, ritmo.ler_estado(estado), agora):
            ritmo.anotar_sem_nicho(estado, agora)
            vezes.append(f"{agora:%H:%M}")
        agora += timedelta(minutes=30)
    confere("IA: 3 rodadas por dia, espalhadas", vezes, ["08:07", "12:07", "16:07"])
    confere("IA: volta no dia seguinte", ritmo.vez_do_sem_nicho(CFG, ritmo.ler_estado(estado), brt(30, 8, 7)), True)

# ------------------------------------------------------------------ 3. preço velho
rum = {"itemId": "amz-B0DLX423SX", "productName": "Rum Bacardi Big Apple 700ml", "priceMin": 4_169_000,
       "priceDiscountRate": 0.0, "fonte": "amazon", "offerLink": "https://a", "productLink": "https://a",
       "_preco_em": "29/12 às 11:58", "_origem_tg": "urubupromo/46150"}
# postado no nicho agora há pouco, mas com o preço da manhã: vale a hora do preço
confere("rum das 11h58 não sai às 17h55", cf.conferir(rum, brt(29, 17, 50).isoformat(), 3, brt(29, 17, 55))[0], None)
confere("rum das 11h58 sai às 14h58", bool(cf.conferir(rum, "", 3, brt(29, 14, 58))[0]), True)
confere("rum das 11h58 não sai às 14h59", cf.conferir(rum, "", 3, brt(29, 14, 59))[0], None)
confere("virada do ano", round(cf.idade_do_preco({"_preco_em": "31/12 às 23:00"}, "", brt(1, 1, 0, 1, 2027)), 2), 2.0)
confere("sem hora nenhuma não sai", cf.conferir({k: v for k, v in rum.items() if k != "_preco_em"}, "", 3, brt(29, 12))[0], None)
confere("Lomadee sem _preco_em usa a hora do post",
        bool(cf.conferir({"fonte": "lomadee", "itemId": "l", "productName": "x", "priceMin": 1}, brt(29, 10).isoformat(),
                         3, brt(29, 12))[0]), True)

# ------------------------------------------------------------------ 4. nomes
for nome, esperado in [
    ("REMEDIO ANTI PULGA E CARRAPATO QUE DURA 6 MESES - ENVIO IMEDIATO", "REMEDIO ANTI PULGA E CARRAPATO QUE DURA 6 MESES"),
    ("Roupas Para Cães Primavera E Verão Vestido De Gato De Pelúcia", "Roupas Para Cães Primavera E Verão Vestido De Gato"),
    (GARMIN, "Garmin Venu 3 (45 mm)"),
    ("40 Peças / 46 Peças Jogo De Chave Catraca Caixa De Ferramentas", "40 Peças / 46 Peças Jogo De Chave Catraca Caixa"),
    ("GameSir G8 Plus com 32% de desconto para celular e Switch", "GameSir G8 Plus para celular e Switch"),
    ("Camiseta 100% Algodão", "Camiseta 100% Algodão"),
    ("Economize 42% no GameSir X2s", "GameSir X2s"),
    ("Frete Grátis", "Frete Grátis"),  # sobraria vazio: fica como veio
]:
    confere(f"nome: {nome}", nome_exibicao(nome), esperado)
confere("corte sem parêntese aberto", cortar("Relógio Garmin Venu (45 mm)", 23), "Relógio Garmin Venu")
confere("texto que cabe não muda", cortar("CABE TUDO!", 60), "CABE TUDO!")
confere("palavra única gigante", len(cortar("x" * 90, 60)), 60)
for log in (RAIZ / "channels").glob("*/posts_log.json"):  # os nomes reais dos canais
    for e in json.loads(log.read_text(encoding="utf-8")):
        cheio = " ".join(str((e.get("produto_data") or {}).get("productName") or "").split())
        curto = nome_exibicao(cheio)
        ruim = len(curto) > 60 or (len(cheio) > 60 and re.search(r"(?:\b(?:de|com|para|e)|[,.;:\-–])$", curto, re.I))
        if cheio.startswith(curto) and curto != cheio:  # parou no meio de uma palavra?
            ruim = ruim or cheio[len(curto)].isalnum()
        if cheio and ruim:
            falhas.append(f"nome cortado: {cheio!r} → {curto!r}")
texto = publisher.formatar_mensagem(garmin(_chamada="X"), botao=True)
confere("o post sai com o nome limpo", ("sem jur" in texto, "Garmin Venu 3" in texto), (False, True))
os.environ["GEMINI_API_KEY"] = "x"


class RespostaIA:
    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({
            "nome": "Roupas Para Cães Primavera E Verão Vestido De Gato De Pelúcia",
            "chamada": "essa roupinha deixa o seu cachorro quentinho no inverno inteiro mesmo"})}]}}]}


redator_post, redator._post = redator._post, lambda *a, **k: RespostaIA()
ia = redator.escrever({"productName": "x"}, "pet")
confere("redator não corta palavra", (ia["nome"], ia["chamada"]),
        ("Roupas Para Cães Primavera E Verão Vestido De Gato", "ESSA ROUPINHA DEIXA O SEU CACHORRO QUENTINHO NO INVERNO"))
redator._post = redator_post
del os.environ["GEMINI_API_KEY"]

# ------------------------------------------------------------------ a rodada inteira
enviados, avisos, bios, chamadas_ia, encerrou = [], [], [], [], []
main.postar_oferta = lambda canal, p, extra="": enviados.append((canal, p["productName"]))
main.vip.avisar = lambda novos, cfg: avisos.append(len(novos))
main.bio.atualizar = lambda *a, **k: bios.append(1)
main.redator.aplicar = lambda p, canal: None
main._encerrar_com_falhas = encerrou.append
main.classificar = lambda canal, nomes: (chamadas_ia.append(nomes) or [1] * len(nomes), "teste")
sem_nicho = []
main.buscar_produtos_telegram = lambda canal, cfg: [dict(p) for p in sem_nicho]
FILIAIS = ["tech", "pet", "moda"]
NOMES = {"tech": ["Teclado Redragon Kumara", "Webcam Logitech Brio", "Monitor AOC Hero", "Roteador Intelbras Action"],
         "pet": ["Ração Golden Salmão", "Arranhador Torre Sisal", "Coleira Couro Trançado", "Aquário Vidro Curvo"],
         "moda": ["Tênis Olympikus Corre", "Bolsa Tiracolo Feminina", "Jaqueta Jeans Oversized", "Boné Trucker Aba"]}


class Relogio:
    agora = brt(29, 12)


main.agora_utc = lambda: Relogio.agora


class Rodada:
    """Pasta temporária com os canais de nicho cheios de ofertas da Lomadee recém-postadas."""

    def __init__(self, tmp, log=()):
        main.PROJECT_ROOT = Path(tmp)
        self.geral = Path(tmp) / "channels/geral/posts_log.json"
        self.estado = self.geral.parent / "estado.json"
        self.geral.parent.mkdir(parents=True)
        if log:
            self.geral.write_text(json.dumps(list(log)), encoding="utf-8")
        for f in FILIAIS:
            pasta = Path(tmp) / "channels" / f
            pasta.mkdir()
            (pasta / "config.yml").write_text(f'link_publico: "@fafito{f}"\n', encoding="utf-8")
            self.filial(f, [{"itemId": f"{f}-{i}", "nome": n, "score": 90 if f == "moda" else 100,
                             "postado_em": brt(29, 11).isoformat(),
                             "produto_data": {"itemId": f"{f}-{i}", "productName": n, "priceMin": 1_000_000,
                                              "priceDiscountRate": 0.4, "fonte": "outra", "offerLink": "https://x"}}
                            for i, n in enumerate(NOMES[f])])
        for lista in (enviados, avisos, bios, chamadas_ia, encerrou):
            lista.clear()

    def filial(self, f, entradas):
        (main.PROJECT_ROOT / "channels" / f / "posts_log.json").write_text(json.dumps(entradas), encoding="utf-8")

    def log(self):
        return json.loads(self.geral.read_text(encoding="utf-8")) if self.geral.exists() else []

    def rodar(self, quando, **k):
        Relogio.agora = quando
        main.run_geral(dict(CFG, canais_filiais=FILIAIS), self.geral, **k)


with tempfile.TemporaryDirectory() as tmp:
    r = Rodada(tmp)
    for atrasada in (brt(29, 0, 35), brt(29, 1, 46), brt(29, 22, 0)):
        r.rodar(atrasada)
    confere("de madrugada: não posta, não falha, não salva", (enviados, encerrou, r.geral.exists()), ([], [], False))
    r.rodar(brt(29, 12))
    confere("uma oferta por rodada", len(enviados), 1)
    r.rodar(brt(29, 12, 10))
    confere("10 min depois não posta", len(enviados), 1)
    for h, m in ((12, 15), (12, 30)):
        r.rodar(brt(29, h, m))
    confere("rodízio com 1 por rodada", sorted(e["canal"] for e in r.log()), ["moda", "pet", "tech"])
    r.rodar(brt(29, 12, 40))  # não dá 15 min
    confere("continua em 3", len(enviados), 3)
    esperas = []

    def dormir(segundos):
        esperas.append(segundos)
        Relogio.agora += timedelta(seconds=segundos)
    dormir_real, main.time.sleep = main.time.sleep, dormir
    r.rodar(brt(29, 12, 43))  # faltam 2 min: espera longa não, fica para a próxima
    confere("faltando 2 min não espera", (len(enviados), esperas), (3, []))
    r.rodar(brt(29, 12, 44) + timedelta(seconds=50))
    confere("faltando 10 s espera e posta", (len(enviados), esperas), (4, [10]))
    r.rodar(brt(29, 21, 59))
    n = len(enviados)
    r.rodar(brt(29, 22, 13) + timedelta(seconds=50))
    confere("fora da janela nem espera", (len(enviados), esperas), (n, [10]))
    main.time.sleep = dormir_real

    # 21h59 na entrada, 22h na hora do envio
    class Vira:
        horas = [brt(29, 21, 59)] * 4
    main.agora_utc = lambda: Vira.horas.pop(0) if Vira.horas else brt(29, 22, 0)
    main.run_geral(dict(CFG, canais_filiais=FILIAIS, horas_sem_conferir=99), r.geral)
    main.agora_utc = lambda: Relogio.agora
    confere("a hora é conferida de novo antes do envio", len(enviados), n)

# o dia inteiro, com tentativas a cada 30 minutos e ofertas sempre frescas
with tempfile.TemporaryDirectory() as tmp:
    r = Rodada(tmp)
    letras = "abcdefghijklmnopqrstuvwxyz"
    for f in FILIAIS:
        r.filial(f, [{"itemId": f"{f}{i}", "nome": f"{f}{letras[i] * 4} {letras[i] * 5}{f}", "score": 90, "postado_em": brt(29, 8).isoformat(),
                      "produto_data": {"itemId": f"{f}{i}", "productName": f"{f}{letras[i] * 4} {letras[i] * 5}{f}", "priceMin": 1,
                                       "fonte": "outra", "offerLink": "https://x"}} for i in range(12)])
    CFG_DIA = dict(CFG, canais_filiais=FILIAIS, horas_sem_conferir=99)
    for i in range(48 * 2):
        Relogio.agora = brt(29, 0, 7) + timedelta(minutes=15 * i)
        main.run_geral(CFG_DIA, r.geral)
    horas = [datetime.fromisoformat(e["postado_em"]).astimezone(BRT) for e in r.log()]
    confere("limite de 24 no dia", len(horas), 24)
    confere("todas na janela", all(8 <= x.hour < 22 for x in horas), True)
    confere("15 min entre elas", min(b - a for a, b in zip(horas, horas[1:])) >= timedelta(minutes=15), True)
    confere("rodízio igual no dia", {f: sum(e["canal"] == f for e in r.log()) for f in FILIAIS}, dict.fromkeys(FILIAIS, 8))
    canais = [e["canal"] for e in r.log()]
    confere("nunca o mesmo canal duas vezes seguidas", any(a == b for a, b in zip(canais, canais[1:])), False)

# produto trocado e preço velho no meio da rodada; sem nicho passa pela conferência
with tempfile.TemporaryDirectory() as tmp:
    r = Rodada(tmp)
    r.filial("tech", [])
    r.filial("pet", [])
    antigo = {"itemId": "amz-B0CDC6LH5W", "nome": GARMIN[:60], "score": 100, "postado_em": brt(29, 19, 6).isoformat(),
              "produto_data": garmin()}
    certo = {"itemId": "moda-9", "nome": "Tênis Olympikus", "score": 85, "postado_em": brt(29, 19).isoformat(),
             "produto_data": {"itemId": "moda-9", "productName": "Tênis Olympikus", "priceMin": 1, "fonte": "outra",
                              "offerLink": "https://x"}}
    r.filial("moda", [certo, antigo])
    previa(VENU_3S)
    sem_nicho[:] = [rum]  # preço das 11h58
    r.rodar(brt(29, 19, 21))
    confere("Garmin trocado e rum velho ficam de fora", [n for _, n in enviados], ["Tênis Olympikus"])
    confere("rum velho nem gasta a IA", (chamadas_ia, r.estado.exists()), ([], False))
    sem_nicho[:] = [dict(rum, _preco_em="29/12 às 20:00")]
    r.rodar(brt(29, 20, 7))
    confere("rum com preço fresco sai", enviados[-1][1], "Rum Bacardi Big Apple 700ml")
    confere("sem nicho: IA contada, VIP avisado, dados no log",
            (len(chamadas_ia), r.estado.exists(), avisos, "produto_data" in r.log()[-1]), (1, True, [1], True))
    # a chave de repetidos é a de sempre: o começo do nome ORIGINAL
    r.filial("moda", [dict(antigo, produto_data=garmin(_origem_tg=""))])
    sem_nicho.clear()
    r.rodar(brt(29, 20, 55))
    confere("chave do histórico não mudou", (r.log()[-1]["nome"], chave_produto(r.log()[-1]["nome"])),
            (GARMIN[:60], chave_produto(GARMIN)))

# ------------------------------------------------------------------ --simular
with tempfile.TemporaryDirectory() as tmp:
    r = Rodada(tmp, [post(brt(29, 2, 40))])
    antes = {str(a): a.read_bytes() for a in Path(tmp).rglob("*") if a.is_file()}
    sem_nicho[:] = [dict(rum, _preco_em="29/12 às 02:30")]
    os.environ["TESTE_CHAT_ID"] = "chat-de-teste"
    import contextlib
    import io
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        r.rodar(brt(29, 3), simular=True)
    confere("simular posta só no chat de teste", [c for c, _ in enviados], ["chat-de-teste"])
    confere("simular não salva nada", {str(a): a.read_bytes() for a in Path(tmp).rglob("*") if a.is_file()}, antes)
    confere("simular não mexe na bio nem no VIP", (bios, avisos), ([], []))
    confere("simular diz se postaria agora", "postaria agora? NÃO: são 03h00" in saida.getvalue(), True)
    for chat in ("", CFG["telegram_channel"]):
        os.environ["TESTE_CHAT_ID"] = chat
        try:
            r.rodar(brt(29, 12), simular=True)
            falhas.append(f"simular aceitou TESTE_CHAT_ID={chat!r}")
        except ValueError:
            pass
    confere("sem chat de teste nada sai", len(enviados), 1)
    try:
        main.run("tech", simular=True)
        falhas.append("--simular rodou um canal de nicho de verdade")
    except ValueError:
        pass

# ------------------------------------------------------------------ config e workflows
confere("valores no config.yml", [CFG[k] for k in ("hora_inicio", "hora_fim", "minutos_entre_posts", "max_posts_por_dia",
        "max_posts_per_run", "horas_sem_conferir", "max_rodadas_sem_nicho_dia")], [8, 22, 15, 24, 1, 3, 3])


def workflow(nome):
    return yaml.safe_load((RAIZ / ".github/workflows" / nome).read_text(encoding="utf-8"))


def ambiente(w, comando):
    return next(p["env"] for j in w["jobs"].values() for p in j["steps"] if p.get("run", "").strip() == comando)


real, sim = workflow("geral.yml"), workflow("simular-geral.yml")
minutos = set()
for c in real[True]["schedule"]:  # o YAML lê a chave "on" como True
    m, h, *_ = c["cron"].split()
    a, _, b = h.partition("-")
    minutos |= {((hora - 3) % 24) * 60 + int(x) for hora in range(int(a), int(b or a) + 1) for x in m.split(",")}
minutos = sorted(minutos)
confere("cron: a cada 15 min, na janela, fora do minuto 0",
        (minutos[0], minutos[-1], {b - a for a, b in zip(minutos, minutos[1:])}, any(x % 60 == 0 for x in minutos)),
        (8 * 60 + 7, 21 * 60 + 52, {15}, False))
confere("simular: só manual", list(sim[True]), ["workflow_dispatch"])
env_sim = ambiente(sim, "python src/main.py geral --simular")
confere("simular: chat de alertas", env_sim.pop("TESTE_CHAT_ID"), "${{ secrets.TELEGRAM_ALERT_CHAT_ID }}")
confere("simular: mesmos secrets", env_sim, ambiente(real, "python src/main.py geral"))

if falhas:
    print("❌ " + str(len(falhas)) + " teste(s) falharam:\n- " + "\n- ".join(falhas))
    sys.exit(1)
print("✅ testes do canal Geral ok")
