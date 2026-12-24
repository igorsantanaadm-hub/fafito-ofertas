"""
identidade.py — Identidade visual única do Fafito (vídeos, Top 5, carrossel e stories).

Uma paleta fixa, tirada do próprio Fafito (jaqueta azul royal, punho laranja, estrela
amarela), no lugar de uma cor por nicho. O nicho aparece só numa etiqueta pequena.

Também guarda o que todas as artes repetem: preço no padrão brasileiro (R$ 1.197,14),
fundo com a própria foto desfocada, camadas de texto com contorno e as áreas seguras
das redes (TikTok/Reels/Shorts cobrem os ~20% de baixo e os ~15% da direita).
"""

from __future__ import annotations

import math
import os
import re

from PIL import Image, ImageDraw, ImageFilter

from cupom_arte import _fonte, _mascote_original, _quebrar

# ------------------------------------------------------------ paleta (fixa)
AZUL = (29, 63, 191)          # jaqueta do Fafito
AZUL_NOITE = (11, 22, 64)     # fundo escuro
LARANJA = (249, 115, 22)      # punho da jaqueta: destaques e etiquetas
AMARELO = (250, 204, 21)      # estrela: preço "Aqui"
CREME = (255, 244, 224)       # camiseta: texto claro
BRANCO = (255, 255, 255)
PRETO = (17, 17, 17)
VERMELHO = (220, 38, 38)      # risco do preço "Na loja"

ARROBA = "@fafitoofertas"

NICHOS = {"tech": "TECH", "casa": "CASA", "moda": "MODA", "beleza": "BELEZA", "pet": "PET",
          "fitness": "FITNESS", "livros": "LIVROS", "baby": "BEBÊ", "relogios": "RELÓGIOS",
          "geral": "ACHADOS"}

# Acima disto o preço de referência ("De"/"Na loja") costuma ser inflado: não mostra
DESCONTO_MAX_CREDIVEL = 0.60

# ------------------------------------------------------------ áreas seguras (vertical 1080x1920)
L, A = 1080, 1920
SEGURA_X0 = 60
SEGURA_X1 = int(L * 0.85)      # 918: a coluna de botões fica à direita
SEGURA_Y0 = 150                # nome do perfil / abas no topo
SEGURA_Y1 = int(A * 0.80)      # 1536: legenda e barra de música embaixo
CENTRO_X = (SEGURA_X0 + SEGURA_X1) // 2


def reais(v: float) -> str:
    """1197.14 → 'R$ 1.197,14' (padrão brasileiro, em todo lugar)."""
    v = round(float(v) + 0.0, 2)
    sinal = "-" if v < 0 else ""
    inteiro, cent = f"{abs(v):.2f}".split(".")
    return f"{sinal}R$ {int(inteiro):,}".replace(",", ".") + f",{cent}"


def desconto_valido(p: dict) -> float:
    """Taxa de desconto entre 0 e 1 (fora disso: 0)."""
    taxa = p.get("priceDiscountRate") or 0
    try:
        taxa = float(taxa)
    except (TypeError, ValueError):
        return 0.0
    return taxa if 0 < taxa < 1 else 0.0


def preco_referencia(p: dict) -> float | None:
    """Preço "Na loja" / "De", ou None quando não há desconto ou ele passa de 60% (pouco crível)."""
    taxa = desconto_valido(p)
    if not taxa or taxa > DESCONTO_MAX_CREDIVEL:
        return None
    return (p["priceMin"] / 100_000) / (1 - taxa)


def etiqueta_nicho(canal: str) -> str:
    return NICHOS.get(canal or "", (canal or "achados").upper())


def sem_emoji(texto: str) -> str:
    """A fonte das artes não tem emoji: fica só letra, número e pontuação comum."""
    limpo = re.sub(r"[^\w\s.,;:!?%$/()+\-–'\"ºª°&@#]", "", str(texto or ""))
    return " ".join(limpo.split())


# ------------------------------------------------------------ desenho

def fundo_desfocado(foto: Image.Image | None, w: int = L, h: int = A, escurecer: float = 0.62,
                    estilo: str = "natural") -> Image.Image:
    """A própria foto cobrindo a tela, desfocada e escurecida, com um véu azul da marca.
    Sem foto: degradê azul → azul-noite. estilo: outra cara para o fundo (estilos.py); "natural" é o de sempre."""
    if estilo != "natural":
        import estilos
        pronto = estilos.fundo(foto, w, h, estilo)
        if pronto is not None:
            return pronto
    if foto is None:
        g = Image.new("RGB", (1, h))
        for y in range(h):
            t = y / max(1, h - 1)
            g.putpixel((0, y), tuple(int(AZUL[i] * (1 - t) + AZUL_NOITE[i] * t) for i in range(3)))
        return g.resize((w, h)).convert("RGBA")
    f = foto.convert("RGB")
    esc = max(w / f.width, h / f.height)
    f = f.resize((max(1, math.ceil(f.width * esc)), max(1, math.ceil(f.height * esc))), Image.LANCZOS)
    x, y = (f.width - w) // 2, (f.height - h) // 2
    f = f.crop((x, y, x + w, y + h))
    # desfoca numa versão pequena (rápido) e volta ao tamanho
    peq = f.resize((w // 8, h // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))
    f = peq.resize((w, h), Image.BILINEAR)
    # véu da marca: escurece e puxa para o azul do Fafito (foto de fundo branco vira azul, não cinza)
    veu = Image.new("RGB", (w, h), tuple((AZUL[i] + AZUL_NOITE[i]) // 2 for i in range(3)))
    f = Image.blend(f, veu, escurecer)
    return f.convert("RGBA")


def foto_recortada(foto: Image.Image, caixa_w: int, caixa_h: int, zoom: float = 1.0,
                   foco: tuple[float, float] = (0.5, 0.5), raio: int = 44) -> Image.Image:
    """A foto do produto encaixada numa caixa grande (sem cartão branco pequeno), com zoom
    num ponto de foco (0-1, 0-1) e cantos arredondados."""
    f = foto.convert("RGBA")
    esc = min(caixa_w / f.width, caixa_h / f.height) * zoom
    nw, nh = max(1, int(f.width * esc)), max(1, int(f.height * esc))
    f = f.resize((nw, nh), Image.BICUBIC)
    w, h = min(nw, caixa_w), min(nh, caixa_h)
    cx, cy = foco[0] * nw, foco[1] * nh
    x = int(min(max(cx - w / 2, 0), nw - w))
    y = int(min(max(cy - h / 2, 0), nh - h))
    f = f.crop((x, y, x + w, y + h))
    # foto com transparência (PNG): põe sobre creme para não sumir no fundo escuro
    base = Image.new("RGBA", f.size, CREME + (255,))
    base.alpha_composite(f)
    mascara = Image.new("L", f.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle([0, 0, f.width - 1, f.height - 1], radius=raio, fill=255)
    base.putalpha(mascara)
    return base


def sombra(img: Image.Image, raio: int = 26, alfa: int = 150, desloc: int = 14) -> Image.Image:
    """Camada com sombra suave atrás de img (mesmo centro, um pouco maior)."""
    m = raio * 2
    s = Image.new("RGBA", (img.width + 2 * m, img.height + 2 * m + desloc), (0, 0, 0, 0))
    a = img.getchannel("A").point(lambda v: v * alfa // 255)
    preto = Image.new("RGBA", img.size, (0, 0, 0, 255))
    preto.putalpha(a)
    s.alpha_composite(preto, (m, m + desloc))
    s = s.filter(ImageFilter.GaussianBlur(raio))
    s.alpha_composite(img, (m, m))
    return s


def texto(conteudo: str, tam: int, largura: int, max_linhas: int = 2, cor=BRANCO, contorno=PRETO,
          espessura: int | None = None, alinhar: str = "centro", reduzir_ate: int | None = None) -> Image.Image:
    """Camada de texto com contorno grosso (lê em qualquer fundo). Reduz a fonte até caber em max_linhas."""
    conteudo = sem_emoji(conteudo)
    rasc = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    minimo = reduzir_ate or tam
    while True:
        f = _fonte(tam)
        linhas = _quebrar(rasc, conteudo, f, largura, 99) or [""]
        if len(linhas) <= max_linhas or tam <= minimo:
            linhas = _quebrar(rasc, conteudo, f, largura, max_linhas) or [""]
            break
        tam -= 4
    esp = espessura if espessura is not None else max(3, tam // 14)
    alt = int(tam * 1.18)
    img = Image.new("RGBA", (largura + 2 * esp, alt * len(linhas) + 2 * esp + tam // 5), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cor = tuple(cor) + ((255,) if len(cor) == 3 else ())
    for i, linha in enumerate(linhas):
        w = d.textlength(linha, font=f)
        x = esp + ((largura - w) / 2 if alinhar == "centro" else 0)
        y = esp + i * alt
        if contorno is not None and esp:
            d.text((x, y), linha, font=f, fill=cor, stroke_width=esp, stroke_fill=tuple(contorno) + (255,))
        else:
            d.text((x, y), linha, font=f, fill=cor)
    return img.crop(img.getbbox() or (0, 0, 1, 1))


def pilula(conteudo: str, tam: int, fundo=LARANJA, cor=BRANCO, pad_x: int = 34, pad_y: int = 18,
           largura_max: int = SEGURA_X1 - SEGURA_X0) -> Image.Image:
    """Texto numa pílula colorida (benefícios, etiquetas)."""
    conteudo = sem_emoji(conteudo)
    rasc = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    while tam > 30 and rasc.textlength(conteudo, font=_fonte(tam)) > largura_max - 2 * pad_x:
        tam -= 4
    f = _fonte(tam)
    w = int(rasc.textlength(conteudo, font=f))
    caixa = rasc.textbbox((0, 0), conteudo, font=f)
    h = caixa[3] - caixa[1]
    img = Image.new("RGBA", (w + 2 * pad_x, h + 2 * pad_y), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, img.width - 1, img.height - 1], radius=min(img.height // 2, 40),
                        fill=tuple(fundo) + (255,))
    d.text((pad_x, pad_y - caixa[1]), conteudo, font=f, fill=tuple(cor) + (255,))
    return img


def etiqueta(canal: str, tam: int = 34) -> Image.Image:
    """Etiqueta pequena do nicho (único lugar onde o nicho aparece)."""
    return pilula(etiqueta_nicho(canal), tam, fundo=AZUL, cor=CREME, pad_x=22, pad_y=10)


def marcador(lado: int = 120, cor=AMARELO) -> Image.Image:
    """Ícone de "salvar" (marcador de página), desenhado à mão."""
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w, h = lado * 0.62, lado * 0.86
    x0, y0 = (lado - w) / 2, (lado - h) / 2
    pts = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0 + w / 2, y0 + h * 0.72), (x0, y0 + h)]
    d.polygon(pts, fill=tuple(cor) + (255,), outline=PRETO + (255,), width=max(3, lado // 22))
    return img


def mascote(altura: int) -> Image.Image | None:
    m = _mascote_original()
    if m is None:
        return None
    return m.resize((round(m.width * altura / m.height), altura), Image.LANCZOS)


def colar(q: Image.Image, img: Image.Image | None, x: float, y: float, escala: float = 1.0,
          alfa: float = 1.0, angulo: float = 0.0) -> None:
    """Cola img com o centro em (x, y)."""
    if img is None or alfa <= 0 or escala <= 0.01:
        return
    if abs(escala - 1.0) > 1e-3:
        img = img.resize((max(1, int(img.width * escala)), max(1, int(img.height * escala))), Image.BILINEAR)
    if angulo:
        img = img.rotate(angulo, resample=Image.BICUBIC, expand=True)
    if alfa < 1.0:
        img = img.copy()
        img.putalpha(img.getchannel("A").point(lambda a: int(a * alfa)))
    q.alpha_composite(img, (int(x - img.width / 2), int(y - img.height / 2)))


# ------------------------------------------------------------ texto de capa (estilo "achadinhos")

FONTE_CAPA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fontes", "Anton-Regular.ttf")


def _fonte_capa(tam: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(FONTE_CAPA, tam)
    except OSError:  # sem a fonte (não deveria acontecer): cai na fonte de sempre
        return _fonte(tam)


def _norm(palavra: str) -> str:
    import unicodedata
    p = unicodedata.normalize("NFD", palavra.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in p if unicodedata.category(c) != "Mn"))


def capa_texto(conteudo: str, destaque: str | None, tam: int = 118, largura: int = 858,
               max_linhas: int = 4, cor=BRANCO, fundo_destaque=AMARELO, cor_destaque=AZUL_NOITE,
               reduzir_ate: int = 70) -> Image.Image:
    """Texto de capa: letras grandes e grossas (Anton), brancas com contorno preto, e UMA
    palavra-chave (ou expressão curta) sobre uma caixa colorida. Quebra em até max_linhas,
    reduzindo a fonte se precisar; o destaque nunca é cortado no meio de uma linha."""
    conteudo = sem_emoji(conteudo).upper()
    palavras = conteudo.split()
    alvo = [_norm(x) for x in (destaque or "").split() if _norm(x)]
    marcadas = set()
    if alvo:
        normal = [_norm(x) for x in palavras]
        for i in range(len(palavras) - len(alvo) + 1):
            if normal[i:i + len(alvo)] == alvo:
                marcadas = set(range(i, i + len(alvo)))
                break
    rasc = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    while True:
        f = _fonte_capa(tam)
        esp_branco = rasc.textlength(" ", font=f)
        pad = int(tam * 0.16)
        linhas, atual, w_atual = [], [], 0.0
        for i, pal in enumerate(palavras):
            w = rasc.textlength(pal, font=f) + (2 * pad if i in marcadas else 0)
            junto = w_atual + (esp_branco if atual else 0) + w
            if atual and junto > largura:
                linhas.append(atual)
                atual, w_atual = [i], w
            else:
                atual.append(i)
                w_atual = junto
        if atual:
            linhas.append(atual)
        if len(linhas) <= max_linhas or tam <= reduzir_ate:
            break
        tam -= 4
    linhas = linhas[:max_linhas]
    esp = max(4, tam // 12)
    alt = int(tam * 1.22)
    img = Image.new("RGBA", (largura + 2 * esp + 2 * pad, alt * len(linhas) + 2 * esp + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    branco = tuple(cor) + (255,)
    _, g0, _, g1 = f.getbbox("ÁGJ")   # altura fixa da caixa (acento não muda o tamanho)
    g0 = max(g0, int(tam * 0.12))
    for n, idx in enumerate(linhas):
        larg = sum(rasc.textlength(palavras[i], font=f) for i in idx) + esp_branco * (len(idx) - 1)
        larg += 2 * pad * len({i for i in idx if i in marcadas} and [1])
        x = esp + pad + (largura - larg) / 2
        y = esp + pad + n * alt
        run = [i for i in idx if i in marcadas]   # palavras do destaque nesta linha: uma caixa só
        for i in idx:
            w = rasc.textlength(palavras[i], font=f)
            if run and i == run[0]:
                w_run = sum(rasc.textlength(palavras[j], font=f) for j in run) + esp_branco * (len(run) - 1)
                caixa = [x, y + g0 - pad * 0.55, x + w_run + 2 * pad, y + g1 + pad * 0.55]
                d.rounded_rectangle([caixa[0] + 6, caixa[1] + 8, caixa[2] + 6, caixa[3] + 8], radius=pad,
                                    fill=(0, 0, 0, 150))
                d.rounded_rectangle(caixa, radius=pad, fill=tuple(fundo_destaque) + (255,))
                x += pad
            if i in marcadas:
                d.text((x, y), palavras[i], font=f, fill=tuple(cor_destaque) + (255,))
            else:
                d.text((x, y), palavras[i], font=f, fill=branco, stroke_width=esp, stroke_fill=PRETO + (255,))
            x += w + esp_branco
            if run and i == run[-1]:
                x += pad
    return img.crop(img.getbbox() or (0, 0, 1, 1))
