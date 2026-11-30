"""
cupom_arte.py — Imagem do cupom/oferta de loja (1080x1080) para postar junto do texto.

Fundo na cor da loja (escolhida pelo nome, sempre a mesma para a mesma loja),
o destaque tirado do nome da campanha ("20% OFF", "R$ 500 OFF"), o código num
recorte tracejado e a validade. Não baixa logo de loja: só texto.

Sem o Pillow instalado, ou se algo falhar, gerar() devolve None e o cupom sai
só em texto, como antes.
"""

import hashlib
import io
import re
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow fora do requirements: cupom sai só em texto
    Image = None

LADO = 1080
MASCOTE = Path(__file__).resolve().parent.parent / "assets" / "fafito.png"
ALTURA_MASCOTE = 300
MARGEM = 80

# Cores de fundo (todas escuras o bastante para texto branco)
PALETA = ["#C2410C", "#B91C1C", "#BE185D", "#7E22CE", "#4338CA", "#1D4ED8",
          "#0F766E", "#15803D", "#A16207", "#334155", "#9D174D", "#0E7490"]

FONTES_NEGRITO = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # runner do GitHub (Ubuntu)
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def _fonte(tamanho: int):
    for caminho in FONTES_NEGRITO:
        try:
            return ImageFont.truetype(caminho, tamanho)
        except OSError:
            continue
    return ImageFont.load_default(size=tamanho)


def cor_da_loja(loja: str) -> str:
    h = int(hashlib.md5((loja or "fafito").strip().lower().encode("utf-8")).hexdigest(), 16)
    return PALETA[h % len(PALETA)]


def _escurecer(cor: str, fator: float = 0.75) -> tuple:
    r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
    return int(r * fator), int(g * fator), int(b * fator)


def destaque(nome: str) -> str:
    """O desconto do nome da campanha: 'R$ 500 OFF', '20% OFF', 'ATÉ 70% OFF' ou ''."""
    texto = str(nome or "")
    m = re.search(r"(at[ée]\s+)?(\d{1,2})\s*%\s*off", texto, re.I)
    if m:
        return f"{'ATÉ ' if m.group(1) else ''}{m.group(2)}% OFF"
    m = re.search(r"R\$\s*([\d.]+(?:,\d{2})?)\s*off", texto, re.I)
    if m:
        return f"R$ {m.group(1)} OFF"
    return ""


def _condicao(nome: str) -> str:
    """O resto útil do nome: 'acima de R$ 999,99', 'em todo o site'..."""
    m = re.search(r"(acima de R\$\s*[\d.,]+|em todo (?:o )?site|1ª compra|primeira compra)",
                  str(nome or ""), re.I)
    return m.group(1) if m else ""


def _quebrar(draw, texto: str, fonte, largura: int, max_linhas: int) -> list:
    palavras, linhas, atual = texto.split(), [], ""
    for p in palavras:
        teste = f"{atual} {p}".strip()
        if draw.textlength(teste, font=fonte) <= largura:
            atual = teste
            continue
        if atual:
            linhas.append(atual)
        atual = p
        if len(linhas) == max_linhas:
            break
    if atual and len(linhas) < max_linhas:
        linhas.append(atual)
    if len(linhas) == max_linhas and " ".join(linhas) != " ".join(palavras):
        linhas[-1] = linhas[-1].rstrip(".,;: ") + "…"
    return linhas


def _ajustar(draw, texto: str, tamanho: int, largura: int, minimo: int = 40):
    """Maior fonte (até `tamanho`) em que o texto cabe numa linha."""
    while tamanho > minimo:
        f = _fonte(tamanho)
        if draw.textlength(texto, font=f) <= largura:
            return f
        tamanho -= 6
    return _fonte(minimo)


def _centro(draw, y: int, texto: str, fonte, cor="white"):
    w = draw.textlength(texto, font=fonte)
    draw.text(((LADO - w) / 2, y), texto, font=fonte, fill=cor)


def gerar(c: dict, validade: str = "", assinatura: str = "Fafito Ofertas") -> bytes | None:
    """PNG da campanha da Lomadee (`c` como vem da API, com _loja). None se não der."""
    if Image is None:
        return None
    try:
        return _desenhar(c, validade, assinatura)
    except Exception as e:  # a arte é extra: nunca impede o cupom de sair
        print(f"[Arte] Não gerou a imagem do cupom: {e}")
        return None


def _desenhar(c: dict, validade: str, assinatura: str) -> bytes:
    eh_cupom = c.get("type") == "GenericCoupon"
    loja = str(c.get("_loja") or "").strip()
    nome = " ".join(str(c.get("name") or "").split())
    codigo = str(c.get("code") or "").strip() if eh_cupom else ""
    cor = cor_da_loja(loja or nome)

    img = Image.new("RGB", (LADO, LADO), cor)
    d = ImageDraw.Draw(img)
    util = LADO - 2 * MARGEM

    # Faixa de baixo mais escura com a assinatura; o Fafito no canto direito
    d.rectangle([0, LADO - 130, LADO, LADO], fill=_escurecer(cor, 0.6))
    mascote = _mascote()
    if mascote:
        img.paste(mascote, (LADO - mascote.width - 20, LADO - mascote.height), mascote)
        d.text((MARGEM - 20, LADO - 92), assinatura, font=_ajustar(d, assinatura, 44, 640, 30), fill="#FFFFFFCC")
    else:
        _centro(d, LADO - 92, assinatura, _fonte(44), "#FFFFFFCC")

    # Etiqueta "CUPOM" / "OFERTA" no topo
    rotulo = "CUPOM" if eh_cupom else "OFERTA"
    f_rot = _fonte(46)
    w = d.textlength(rotulo, font=f_rot)
    x0, y0 = (LADO - w) / 2 - 36, 90
    d.rounded_rectangle([x0, y0, x0 + w + 72, y0 + 80], radius=40, fill="white")
    d.text((x0 + 36, y0 + 13), rotulo, font=f_rot, fill=cor)

    # Loja
    y = 215
    if loja:
        _centro(d, y, loja.upper()[:28], _ajustar(d, loja.upper()[:28], 64, util))
    y += 100

    # Destaque grande (ou o nome da campanha, quando não há desconto no nome)
    grande = destaque(nome)
    if grande:
        _centro(d, y, grande, _ajustar(d, grande, 170, util, 80))
        y += 200
        cond = _condicao(nome)
        if cond:
            _centro(d, y, cond, _ajustar(d, cond, 48, util))
        y += 80
    else:
        # Sem desconto no nome: o nome da campanha maior, mais para o meio
        f_nome = _fonte(84)
        linhas = _quebrar(d, nome, f_nome, util, 3)
        if not codigo:
            y = max(y, (LADO - 130 - len(linhas) * 104) // 2)
        for linha in linhas:
            _centro(d, y, linha, f_nome)
            y += 104
        y += 50

    # Código no recorte tracejado
    if codigo:
        f_cod = _ajustar(d, codigo, 96, util - 120, 48)
        caixa = [MARGEM + 20, y + 10, LADO - MARGEM - 20, y + 190]
        d.rounded_rectangle(caixa, radius=28, fill=_escurecer(cor, 0.82))
        _tracejado(d, caixa)
        d.text(((LADO - d.textlength("CÓDIGO", font=_fonte(34))) / 2, y + 30), "CÓDIGO",
               font=_fonte(34), fill="#FFFFFFB3")
        _centro(d, y + 78, codigo, f_cod)
        y += 220

    if validade:
        _centro(d, min(y + 10, LADO - 210), f"Válido até {validade}", _fonte(44), "#FFFFFFE6")

    saida = io.BytesIO()
    img.save(saida, "PNG", optimize=True)
    return saida.getvalue()


def _mascote_original():
    """O Fafito (da cabeça à cintura) com fundo transparente; None se faltar o arquivo."""
    if Image is None:
        return None
    try:
        return Image.open(MASCOTE).convert("RGBA")
    except OSError:
        return None


def _mascote():
    m = _mascote_original()
    if m is None:
        return None
    return m.resize((round(m.width * ALTURA_MASCOTE / m.height), ALTURA_MASCOTE), Image.LANCZOS)


def _tracejado(d, caixa, traco: int = 22, vao: int = 14, cor="white", largura: int = 5):
    x0, y0, x1, y1 = caixa
    for x in range(int(x0) + 30, int(x1) - 30, traco + vao):
        fim = min(x + traco, x1 - 30)
        d.line([x, y0, fim, y0], fill=cor, width=largura)
        d.line([x, y1, fim, y1], fill=cor, width=largura)
    for y in range(int(y0) + 30, int(y1) - 30, traco + vao):
        fim = min(y + traco, y1 - 30)
        d.line([x0, y, x0, fim], fill=cor, width=largura)
        d.line([x1, y, x1, fim], fill=cor, width=largura)
