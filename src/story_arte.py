"""
story_arte.py — Arte de story (1080x1920, JPG) de uma oferta, para Instagram e Facebook.

Layout inspirado na arte de story do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT),
refeito em Pillow com a cara do Fafito: fundo na cor do canal, a foto do produto num cartão
branco, o desconto em selo, "de R$ X por R$ Y", a chamada do redator e "LINK NA BIO" com o
Fafito no rodapé. A API do Instagram não põe figurinha de link no story: o link fica na bio
(página do Worker, bio.py).

gerar(p, canal) devolve os bytes do JPG, ou None se faltar o Pillow ou a foto.
"""

import io

from cupom_arte import Image, ImageDraw, _escurecer, _fonte, _mascote_original, _quebrar
from publisher import _foto_jpg, imagem_oferta
from video_oferta import _reais, sem_emoji

L, A = 1080, 1920
MARGEM = 80
ARROBA = "@fafitoofertas"

# Cor de cada canal (mesma família das artes de cupom)
CORES = {"tech": "#1D4ED8", "casa": "#C2410C", "beleza": "#BE185D", "moda": "#7E22CE",
         "pet": "#15803D", "fitness": "#B91C1C", "baby": "#0E7490", "livros": "#A16207",
         "relogios": "#334155"}


def _centro(d, y, texto, fonte, cor="white"):
    d.text(((L - d.textlength(texto, font=fonte)) / 2, y), texto, font=fonte, fill=cor)


def _ajustar(d, texto, tamanho, largura, minimo=40):
    while tamanho > minimo and d.textlength(texto, font=_fonte(tamanho)) > largura:
        tamanho -= 4
    return _fonte(tamanho)


def gerar(p: dict, canal: str = "", foto: bytes | None = None) -> bytes | None:
    if Image is None:
        return None
    try:
        foto = foto or _foto_jpg(imagem_oferta(p))
        if not foto:
            print("[Story] Oferta sem foto: sem arte")
            return None
        return _desenhar(p, canal, foto)
    except Exception as e:  # noqa: BLE001 — a arte é extra
        print(f"[Story] Não gerou a arte: {e}")
        return None


def _desenhar(p: dict, canal: str, foto: bytes) -> bytes:
    cor = CORES.get(canal, "#C2410C")
    img = Image.new("RGB", (L, A), cor)
    d = ImageDraw.Draw(img)
    util = L - 2 * MARGEM

    # Topo: chamada do redator (ou "ACHADO DO DIA")
    chamada = sem_emoji(p.get("_chamada") or "").upper()[:40] or "ACHADO DO DIA"
    f_cham = _ajustar(d, chamada, 64, util - 80, 40)
    w = d.textlength(chamada, font=f_cham)
    x0, y0 = (L - w) / 2 - 40, 220  # abaixo do nome do perfil, que o Instagram põe no topo
    d.rounded_rectangle([x0, y0, x0 + w + 80, y0 + 100], radius=50, fill="white")
    d.text((x0 + 40, y0 + (100 - f_cham.size) / 2 - 6), chamada, font=f_cham, fill=cor)

    # Cartão branco com a foto (ocupa o meio da tela)
    cartao = [MARGEM, 370, L - MARGEM, 1030]
    d.rounded_rectangle(cartao, radius=48, fill="white")
    produto = Image.open(io.BytesIO(foto)).convert("RGB")
    produto.thumbnail((cartao[2] - cartao[0] - 80, cartao[3] - cartao[1] - 80))
    img.paste(produto, (int((L - produto.width) / 2), int((cartao[1] + cartao[3] - produto.height) / 2)))

    # Selo do desconto, no canto do cartão
    desc = p.get("priceDiscountRate") or 0
    if 0.05 <= desc < 1:
        selo = f"-{round(desc * 100)}%"
        f_selo = _fonte(76)
        cx, cy, r = L - MARGEM - 50, 400, 110
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#FACC15", outline="white", width=8)
        d.text((cx - d.textlength(selo, font=f_selo) / 2, cy - 48), selo, font=f_selo, fill="#1c1917")

    # Nome (2 linhas), "de" riscado e o preço grande
    y = 1060
    nome = sem_emoji(p.get("_nome") or p.get("productName") or "")
    for linha in _quebrar(d, nome, _fonte(54), util, 2):
        _centro(d, y, linha, _fonte(54))
        y += 68
    preco = (p.get("priceMin") or 0) / 100_000
    y += 20
    if 0 < desc < 1:
        de = f"de {_reais(preco / (1 - desc))}"
        f_de = _fonte(50)
        w = d.textlength(de, font=f_de)
        _centro(d, y, de, f_de, "#FFFFFFB3")
        d.line([(L - w) / 2, y + 32, (L + w) / 2, y + 32], fill="#FFFFFFB3", width=5)
        y += 70
    por = _reais(preco)
    _centro(d, y, por, _ajustar(d, por, 150, util, 80))
    y += 170
    if p.get("_preco_em"):  # Amazon: preço com data e hora (política do Associados)
        _centro(d, y, f"Preço de {p['_preco_em']}, pode mudar", _fonte(34), "#FFFFFFCC")

    # Rodapé: faixa escura, LINK NA BIO e o Fafito (acima da caixa de resposta do story)
    d.rectangle([0, A - 400, L, A], fill=_escurecer(cor, 0.6))
    mascote = _mascote_original()
    texto_x = MARGEM
    if mascote is not None:
        mascote = mascote.resize((round(mascote.width * 430 / mascote.height), 430), Image.LANCZOS)
        img.paste(mascote, (L - mascote.width - 30, A - mascote.height), mascote)
    d.text((texto_x, A - 370), "LINK NA BIO", font=_fonte(88), fill="white")
    d.text((texto_x, A - 262), ARROBA, font=_fonte(50), fill="#FFFFFFCC")
    d.text((texto_x, A - 200), "Preços sujeitos a alteração", font=_fonte(32), fill="#FFFFFF99")

    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=90)
    return saida.getvalue()
