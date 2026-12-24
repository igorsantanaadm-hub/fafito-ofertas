"""
Testes do formato de 12/2026 (complemento): texto de capa com destaque, legenda em 3 partes com
"Comenta QUERO", vídeo oficial do anúncio (só da loja), trechos do anúncio no vídeo, carrossel
"Achados do Fafito #N" e o pacote de stories manuais. Roda SEM internet e SEM chaves:
  python tests/teste_formato.py
"""

import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("BUSCA_BOT_TOKEN", None)

from PIL import Image, ImageDraw  # noqa: E402

import aliexpress_fetch  # noqa: E402
import carrossel  # noqa: E402
import identidade as idv  # noqa: E402
import legendas  # noqa: E402
import narracao  # noqa: E402
import stories_pacote  # noqa: E402
import video_oferta as vo  # noqa: E402
import videos  # noqa: E402

falhas = []


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperado {esperado!r}, veio {obtido!r}")


def verdade(nome, cond, detalhe=""):
    if not cond:
        falhas.append(f"{nome} {detalhe}".strip())


def cor_presente(img, cor, tol=12):
    b = img.convert("RGB").resize((img.width // 2, img.height // 2)).tobytes()
    return sum(1 for i in range(0, len(b), 3)
               if abs(b[i] - cor[0]) < tol and abs(b[i + 1] - cor[1]) < tol and abs(b[i + 2] - cor[2]) < tol)


AIR = {"itemId": "a1", "productName": "Fritadeira Air Fryer Mondial 4L Antiaderente", "priceMin": 18_990_000,
       "priceDiscountRate": 0.4, "fonte": "aliexpress", "_canal": "casa"}

# --- texto de capa: fonte grossa e UMA palavra na caixa colorida
com = idv.capa_texto("Me chamaram de doido por comprar, agora todo mundo pede o link", "doido")
sem = idv.capa_texto("Me chamaram de doido por comprar, agora todo mundo pede o link", None)
verdade("destaque pinta a caixa amarela", cor_presente(com, idv.AMARELO) > 500, str(cor_presente(com, idv.AMARELO)))
confere("sem destaque, sem caixa", cor_presente(sem, idv.AMARELO), 0)
verdade("capa cabe na largura útil", com.width <= idv.SEGURA_X1 - idv.SEGURA_X0 + 40, str(com.width))
verdade("fonte de capa existe", os.path.exists(idv.FONTE_CAPA))
verdade("licença da fonte junto", (Path(idv.FONTE_CAPA).parent / "OFL-Anton.txt").exists())
longo = idv.capa_texto("palavra " * 40, "palavra", max_linhas=4)
verdade("texto enorme reduz e corta em 4 linhas", longo.height < 700, str(longo.height))

# --- legenda em 3 partes
rot = narracao.roteiro_video(AIR, "casa", usar_ia=False, modelo="troque")
t = videos.textos_redes(AIR, "casa", "https://x.co/1", rot, numero=123)
meta = t["legenda_meta"].splitlines()
confere("1ª linha Instagram/Facebook", meta[0], 'Comenta "QUERO" que te mando o link no direct 🧡')
confere("1ª linha TikTok/YouTube", t["legenda"].splitlines()[0], "🔗 Link na bio")
confere("fim", meta[-1], "#publi · link de afiliado")
verdade("número do post na legenda da Meta", "📌 POST 123" in meta, str(meta))
verdade("TikTok sem número do post", "POST" not in t["legenda"])
linha_palavras = [x for x in meta if x.startswith("achadinhos")]
verdade("linha de palavras-chave", linha_palavras and ", " in linha_palavras[0], str(meta))
verdade("sem preço na legenda", "R$" not in t["legenda_meta"] and "R$" not in t["legenda"])
descricao = meta[2:meta.index("")] if "" in meta[2:] else []
verdade("2 a 3 linhas de descrição", 1 <= len([x for x in meta[2:5] if x and not x.startswith("achadinhos")]) <= 3,
        str(descricao))
sem_numero = videos.textos_redes(AIR, "casa", "https://x.co/1", rot, numero=None)
confere("sem Worker: Meta cai no link na bio", sem_numero["legenda_meta"].splitlines()[0], "🔗 Link na bio")
confere("post guardado nos textos", t["post"], 123)
varios = legendas.montar("a\nb", ["x"], "meta", 7, varios=True).splitlines()[0]
confere("carrossel/top 5: todos os links", varios, 'Comenta "QUERO" que te mando todos os links no direct 🧡')
chamadas = []
f = legendas.uma_vez(lambda: chamadas.append(1) or {"post": 9})
f(), f(), f()
confere("número do post pedido uma vez só", len(chamadas), 1)
confere("sem Worker, sem número", legendas.registrar_post("video", "x", [("a", "https://a")]), None)

# --- vídeo oficial do anúncio: só servidores da loja
confere("aceita AliExpress", aliexpress_fetch.video_oficial(
    "https://video.aliexpress-media.com/play/u/ae_sg_item/1/p/1/e/6/t/10301/2.mp4"),
    "https://video.aliexpress-media.com/play/u/ae_sg_item/1/p/1/e/6/t/10301/2.mp4")
for ruim in ("https://www.tiktok.com/@x/video/1", "https://instagram.com/reel/abc", "http://video.aliexpress-media.com/x.mp4",
             "https://aliexpress-media.com.evil.io/x.mp4", "", None):
    confere(f"recusa {ruim}", aliexpress_fetch.video_oficial(ruim), "")
pasta = tempfile.mkdtemp()
confere("não baixa vídeo de terceiros", vo.baixar_video({"video": "https://www.tiktok.com/x.mp4"}, pasta), None)
confere("sem vídeo, sem download", vo.baixar_video({}, pasta), None)
norm = aliexpress_fetch._normalizar({"product_id": 1, "product_title": "Air fryer 4L", "target_sale_price": "100",
                                     "target_original_price": "200", "product_main_image_url": "https://ae-pic-a1.aliexpress-media.com/kf/a.jpg",
                                     "promotion_link": "https://s.click.aliexpress.com/e/_x", "product_video_url":
                                     "https://video.aliexpress-media.com/play/a.mp4", "lastest_volume": 50,
                                     "evaluate_rate": "98%"}, 1.0)
verdade("produto do AliExpress guarda o vídeo", norm is None or norm.get("video", "").endswith("a.mp4"), str(norm))

# --- trechos do anúncio: um por cena, em ordem, dentro do vídeo
lim = [0.0, 1.5, 3.0, 4.5, 6.0, 9.0, 12.0]
tr = vo.trechos(30.0, lim)
confere("um trecho por cena", len(tr), 6)
confere("durações batem com as cenas", [d for _, d in tr], [1.5, 1.5, 1.5, 1.5, 3.0, 3.0])
verdade("trechos em ordem e distintos", all(b[0] > a[0] for a, b in zip(tr, tr[1:])), str(tr))
verdade("trechos dentro do vídeo", all(i + d <= 30.0 for i, d in tr), str(tr))
curto = vo.trechos(4.0, lim)
verdade("vídeo curto: começa dentro dele", all(0 <= i < 4.0 for i, _ in curto), str(curto))

ffmpeg = vo._ffmpeg()
anuncio = os.path.join(pasta, "anuncio.mp4")
subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=6",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", anuncio], check=True)
info = vo.info_video(ffmpeg, anuncio)
verdade("lê o vídeo", info and abs(info[0] - 6) < 0.2 and info[1:] == (1280, 720), str(info))
confere("arquivo que não é vídeo", vo.info_video(ffmpeg, idv.FONTE_CAPA), None)

foto = Image.new("RGBA", (600, 600), (200, 60, 60, 255))
ImageDraw.Draw(foto).ellipse([150, 150, 450, 450], fill=(255, 255, 255, 255))
saida = os.path.join(pasta, "com-video.mp4")
ok = vo.gerar_video(AIR, saida, "casa", foto=foto, narrar=False, rot=rot, musica=False, video=anuncio)
verdade("gera com o vídeo do anúncio", ok)


def quadro(arq, t):
    png = subprocess.run([ffmpeg, "-loglevel", "error", "-ss", str(t), "-i", arq, "-frames:v", "1", "-f", "image2pipe",
                          "-vcodec", "png", "-"], capture_output=True).stdout
    return Image.open(io.BytesIO(png)).convert("RGB")


q = quadro(saida, 2.0)
confere("1080x1920", q.size, (1080, 1920))
# o testsrc2 tem barras coloridas: com o vídeo como base, o meio da tela não é a foto vermelha/branca
meio = q.crop((300, 900, 780, 1300))
verdade("base é o vídeo, não a foto", cor_presente(meio, (200, 60, 60), 30) < 200, str(cor_presente(meio, (200, 60, 60), 30)))
dur = vo.info_video(ffmpeg, saida)[0]
verdade("10 a 14 s", 10 <= dur <= 14.2, str(dur))
saida_foto = os.path.join(pasta, "sem-video.mp4")
ok = vo.gerar_video(AIR, saida_foto, "casa", foto=foto, narrar=False, rot=rot, musica=False, video=False)
verdade("sem vídeo usa a foto", ok and cor_presente(quadro(saida_foto, 2.0).crop((300, 700, 780, 1300)), (200, 60, 60), 30) > 200)

# story manual com o vídeo do anúncio
story = os.path.join(pasta, "story.mp4")
verdade("clipe de story com o anúncio", vo.clipe_story(AIR, "Não gruda nada", story, dur=4, arq_video=anuncio))
verdade("clipe de story 1080x1920", quadro(story, 1.0).size == (1080, 1920))
confere("sem vídeo, sem clipe", vo.clipe_story({}, "x", os.path.join(pasta, "nada.mp4")), False)

# --- carrossel "Achados do Fafito #N"
confere("primeiro número", carrossel.numero_da_serie([]), 1)
confere("próximo número", carrossel.numero_da_serie([{"serie": 3}, {"itemId": "antigo"}, {"serie": 4}]), 5)
ofertas = []
for i, (canal, nome) in enumerate([("fitness", "Bicicleta Ergométrica Spinning"), ("fitness", "Bicicleta Spinning Pro"),
                                   ("casa", "Organizador de Gaveta"), ("casa", "Air Fryer 4L"), ("casa", "Mop Giratório"),
                                   ("casa", "Luminária Solar"), ("tech", "Fone Bluetooth TWS"), ("tech", "Projetor 4K"),
                                   ("pet", "Comedouro Lento"), ("beleza", "Secador Iônico"), ("baby", "Mordedor"),
                                   ("moda", "Relógio Masculino")]):
    ofertas.append((canal, {"itemId": str(i), "productName": nome, "priceMin": 5_000_000 + i * 100_000,
                            "priceDiscountRate": 0.3, "video": "https://video.aliexpress-media.com/a.mp4" if i == 11 else ""}))
itens = carrossel.escolher_produtos(ofertas)
confere("8 produtos", len(itens), 8)
nomes = [p["productName"] for _, p in itens]
verdade("não repete o tipo (bicicleta)", sum("Bicicleta" in n for n in nomes) <= 1, str(nomes))
dois = carrossel.escolher_produtos([ofertas[0], ofertas[1]] + ofertas[2:4])
verdade("das 2 bicicletas, só 1 entra", sum("Bicicleta" in p["productName"] for _, p in dois) == 1, str(dois))
verdade("no máximo 3 por nicho", max(sum(1 for c, _ in itens if c == k) for k, _ in itens) <= 3)
verdade("vídeo do anúncio ganha prioridade", "Relógio Masculino" in nomes)
modelo, gancho, destaque = carrossel.gancho_serie("doido")
verdade("capa não repete o modelo anterior", modelo != "doido")
verdade("capa sem 'troque'", modelo in carrossel.MODELOS_SERIE and modelo != "troque")
fotos = [foto] * len(itens)
slides = carrossel.gerar_slides(5, gancho, destaque, itens, fotos)
confere("capa + 8 + final", len(slides), 10)
confere("4:5", Image.open(io.BytesIO(slides[0])).size, (1080, 1350))
leg = carrossel.legenda(5, itens, "meta", 77)
verdade("legenda do carrossel com QUERO e número", leg.startswith('Comenta "QUERO"') and "POST 77" in leg, leg)
verdade("legenda do carrossel com a série", "Achados do Fafito #5" in leg)
verdade("carrossel sem preço", "R$" not in leg)
for p in [AIR, {"productName": "x", "_chamada": "SÓ R$ 10 HOJE"}]:
    verdade("frase do slide sem preço", "R$" not in carrossel.frase_curta(p), carrossel.frase_curta(p))

# --- pacote de stories manuais
txt = stories_pacote.legenda_pacote(2, 5, AIR, "Não gruda nada", "https://s.click.aliexpress.com/e/_x", "arte")
verdade("pacote: número do story", txt.startswith("📲 STORY 2/5"))
verdade("pacote: link de afiliado", "https://s.click.aliexpress.com/e/_x" in txt)
verdade("pacote: frase do topo", "Frase do topo: Não gruda nada" in txt)
verdade("pacote: figurinha", "LINK DE COMPRA AQUI 👈" in txt)

# --- vídeo do dia: quem tem vídeo oficial do anúncio ganha preferência ---
import videos  # noqa: E402
VID = "https://video.aliexpress-media.com/play/u/ae_sg_item/1/p/1/e/6/t/10301/123.mp4"
confere("nota: bônus com vídeo oficial", videos.nota_video({"score": 84}, {"video": VID}), 84 + videos.BONUS_VIDEO)
confere("nota: vídeo de fora não ganha bônus", videos.nota_video({"score": 84}, {"video": "https://www.tiktok.com/x.mp4"}), 84)
confere("nota: sem vídeo", videos.nota_video({"score": 84}, {}), 84)
confere("com vídeo passa à frente de nota parecida", videos.nota_video({"score": 83}, {"video": VID}) > 87, True)
confere("sem vídeo muito melhor continua na frente", videos.nota_video({"score": 83}, {"video": VID}) < 95, True)

# --- estilos do fundo (24/12/2026): rodízio, produto intacto e volta ao normal se falhar ---
import estilos  # noqa: E402
import identidade as idv_e  # noqa: E402
from PIL import Image as ImgE  # noqa: E402
foto_e = ImgE.effect_noise((300, 300), 80).convert("RGB")
for peca in ("video", "story", "top5", "carrossel"):
    semana = [estilos.escolher(peca, dia=d) for d in range(len(estilos.ORDEM))]
    confere(f"estilos: {peca} só repete depois de passar por todos", len(set(semana)), len(estilos.ORDEM))
for nome_e in estilos.ESTILOS:
    pronto = estilos.fundo(foto_e, 270, 480, nome_e)
    confere(f"estilos: {nome_e} no tamanho certo", pronto and (pronto.size, pronto.mode), ((270, 480), "RGBA"))
confere("estilos: desconhecido volta ao fundo normal",
        idv_e.fundo_desfocado(foto_e, 270, 480, estilo="nao_existe").tobytes(), idv_e.fundo_desfocado(foto_e, 270, 480).tobytes())
confere("estilos: sem foto não inventa fundo", estilos.fundo(None, 270, 480, "pixel"), None)
os_e = __import__("os")
os_e.environ["FAFITO_ESTILOS"] = "off"
confere("estilos: desligado é sempre natural", {estilos.escolher("video", dia=d) for d in range(20)}, {"natural"})
del os_e.environ["FAFITO_ESTILOS"]

if falhas:
    print("FALHOU:\n" + "\n".join(falhas))
    sys.exit(1)
print("✅ testes do formato (capa, legenda, QUERO, vídeo do anúncio, carrossel, stories) ok")
