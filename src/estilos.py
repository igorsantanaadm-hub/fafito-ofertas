"""
estilos.py — Estilos visuais dos fundos do Fafito (24/12/2026): vídeos, Top 5, carrossel e stories
ganham outra cara a cada peça, sem repetir as últimas.

Só o FUNDO muda. A foto do produto, o preço, o nome e os textos nunca são alterados (a pessoa precisa
ver o produto como ele é). Tudo em Pillow, de graça. Deu erro? Fica o fundo desfocado de sempre.
Para desligar: variável de ambiente FAFITO_ESTILOS=off.
"""

from __future__ import annotations

import hashlib
import math
import os
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

AZUL, NOITE, LARANJA, AMARELO, CREME = (29, 63, 191), (11, 22, 64), (249, 115, 22), (250, 204, 21), (255, 244, 224)


def _cobrir(foto, w, h):
    return ImageOps.fit(foto.convert("RGB"), (w, h), Image.LANCZOS)


def _tinta(cinza, escuro, claro):
    return ImageOps.colorize(cinza, escuro, claro)


def _grao(w, h, forca=22):
    return Image.effect_noise((w // 2, h // 2), forca).resize((w, h), Image.BILINEAR)


def _papel(img, forca=22):
    """Textura de papel por cima (multiplica, então o texto claro continua legível)."""
    g = _grao(*img.size, forca).point(lambda v: min(255, max(150, v + 95)))
    return ImageChops.multiply(img, Image.merge("RGB", (g, g, g)))


def _bolinhas(cinza, passo, cor, fundo):
    """Retícula de jornal: bolinha maior onde a foto é mais clara."""
    w, h = cinza.size
    peq = cinza.resize((w // passo + 1, h // passo + 1), Image.BOX)
    img = Image.new("RGB", (w * 2, h * 2), fundo)
    d, px, r = ImageDraw.Draw(img), peq.load(), passo
    for j in range(peq.height):
        for i in range(peq.width):
            raio = r * 0.95 * math.sqrt(px[i, j] / 255)
            if raio > 1:
                x, y = (i * passo + (passo // 2 if j % 2 else 0)) * 2, j * passo * 2
                d.ellipse([x - raio, y - raio, x + raio, y + raio], fill=cor)
    return img.resize((w, h), Image.LANCZOS)


def reticula(foto, w, h, r):
    return _bolinhas(ImageOps.autocontrast(_cobrir(foto, w, h).convert("L")), 22, (52, 88, 214), NOITE)


def pixel(foto, w, h, r):
    b = 30
    p = _cobrir(foto, w, h).resize((w // b, h // b), Image.BOX).convert("L")
    p = p.quantize(5).convert("L")
    return ImageOps.fit(_tinta(p, NOITE, (62, 96, 220)).resize((p.width * b, p.height * b), Image.NEAREST), (w, h), Image.NEAREST)


def risografia(foto, w, h, r):
    c = ImageOps.autocontrast(_cobrir(foto, w, h).convert("L").filter(ImageFilter.GaussianBlur(3)))
    a = _tinta(c.point(lambda v: v // 64 * 85), NOITE, (40, 78, 205))
    b = _tinta(ImageChops.offset(c, 16, 12).point(lambda v: 255 if v < 80 else 0), (0, 0, 0), (120, 44, 6))
    return _papel(ImageChops.add(a, b))


def quadrinho(foto, w, h, r):
    """Raios de gibi saindo do meio, com pontinhos."""
    img = Image.new("RGB", (w, h), (24, 50, 156))
    d, cx, cy, raio = ImageDraw.Draw(img), w / 2, h * 0.45, w + h
    giro = r.random() * 0.3
    for k in range(0, 28, 2):
        a, b = giro + k * math.pi / 14, giro + (k + 1) * math.pi / 14
        d.polygon([(cx, cy), (cx + raio * math.cos(a), cy + raio * math.sin(a)), (cx + raio * math.cos(b), cy + raio * math.sin(b))], fill=(38, 74, 205))
    brilho = ImageOps.invert(Image.radial_gradient("L")).resize((w, h))
    return ImageChops.multiply(img, _bolinhas(brilho.point(lambda v: 90 + v * 165 // 255), 26, (255, 255, 255), (150, 160, 210)))


def _rasgado(w, y0, y1, r, passo=18, amp=16):
    """Contorno de uma faixa de papel com as bordas rasgadas."""
    cima = [(x, y0 + r.uniform(-amp, amp)) for x in range(-20, w + 40, passo)]
    baixo = [(x, y1 + r.uniform(-amp, amp)) for x in range(-20, w + 40, passo)]
    return cima + baixo[::-1]


def colagem(foto, w, h, r):
    """Papéis rasgados: a foto em azul no meio e faixas de papel laranja e azul em volta."""
    img = _tinta(ImageOps.autocontrast(_cobrir(foto, w, h).convert("L")), NOITE, (64, 96, 214))
    d = ImageDraw.Draw(img)
    for y0, y1, cor in ((-60, h * 0.13, (20, 44, 140)), (h * 0.13, h * 0.145, (196, 84, 12)), (h * 0.84, h * 0.86, (196, 84, 12)), (h * 0.86, h + 60, (20, 44, 140))):
        d.polygon(_rasgado(w, y0 - 7, y1 + 7, r), fill=(225, 214, 194))
        d.polygon(_rasgado(w, y0, y1, r), fill=cor)
    return _papel(img)


def camadas(foto, w, h, r):
    """Papel recortado em camadas: ondas de azul, cada uma com a sua sombra."""
    img = Image.new("RGB", (w, h), (52, 92, 226))
    tons = [(44, 82, 212), (36, 70, 190), (29, 58, 164), (22, 46, 136), (16, 34, 104), (11, 24, 74)]
    for n, cor in enumerate(tons):
        base, fase, amp = h * (0.14 + n * 0.145), r.random() * 6.28, h * 0.028
        pts = [(x, base + amp * math.sin(fase + x / w * 5) + amp * 0.5 * math.sin(fase * 2 + x / w * 11)) for x in range(0, w + 12, 12)]
        m = Image.new("L", (w, h), 0)
        ImageDraw.Draw(m).polygon(pts + [(w, h), (0, h)], fill=255)
        sombra = ImageChops.offset(m, 0, -14).filter(ImageFilter.GaussianBlur(16)).point(lambda v: v * 95 // 255)
        img.paste((4, 10, 36), (0, 0), sombra)
        img.paste(cor, (0, 0), m)
    return _papel(img, 16)


def planta(foto, w, h, r):
    """Planta baixa: papel azul quadriculado e o contorno do produto em linha clara."""
    img = Image.new("RGB", (w, h), (18, 46, 142))
    d = ImageDraw.Draw(img)
    for p, cor in ((36, (30, 62, 168)), (180, (52, 88, 200))):
        for x in range(0, w, p):
            d.line([x, 0, x, h], fill=cor, width=2)
        for y in range(0, h, p):
            d.line([0, y, w, y], fill=cor, width=2)
    traco = _cobrir(foto, w, h).convert("L").filter(ImageFilter.GaussianBlur(3)).filter(ImageFilter.FIND_EDGES)
    traco = ImageOps.autocontrast(traco.crop((4, 4, w - 4, h - 4))).resize((w, h)).point(lambda v: min(150, v * 2) if v > 30 else 0)
    img.paste((170, 200, 255), (0, 0), traco)
    return img


ESTILOS = {f.__name__: f for f in (reticula, pixel, risografia, quadrinho, colagem, camadas, planta)}
ORDEM = ["natural", *ESTILOS]


def escolher(peca: str, item: str = "", dia: int | None = None) -> str:
    """Rodízio: cada tipo de peça (vídeo, story, top5, carrossel) anda uma casa por dia na lista, então não repete de um
    dia para o outro. item = nome do produto: no mesmo dia, produtos diferentes caem em estilos diferentes."""
    if os.environ.get("FAFITO_ESTILOS", "").lower() in ("off", "0", "false"):
        return "natural"
    if dia is None:
        from datetime import datetime, timedelta, timezone
        dia = datetime.now(timezone(timedelta(hours=-3))).toordinal()   # dia de Brasília
    casa = {"video": 0, "story": 2, "carrossel": 4, "top5": 6}.get(peca, 1)
    desvio = int(hashlib.md5(item.encode()).hexdigest(), 16) if item else 0
    return ORDEM[(dia + casa + desvio) % len(ORDEM)]


def fundo(foto, w: int, h: int, estilo: str) -> Image.Image | None:
    """O fundo no estilo pedido (RGBA), ou None para usar o desfocado de sempre."""
    if foto is None or estilo not in ESTILOS:
        return None
    try:
        return ESTILOS[estilo](foto, w, h, random.Random(estilo + str(w))).convert("RGBA")
    except Exception as e:  # noqa: BLE001 — o estilo é extra: nunca derruba a arte
        print(f"[Estilo] {estilo} falhou, fica o fundo normal: {e}")
        return None
