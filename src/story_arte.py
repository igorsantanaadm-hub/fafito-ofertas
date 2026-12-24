"""
story_arte.py — Arte do story "OFERTA DO DIA" (1080x1920, JPG), para Instagram e Facebook.

Mesma identidade dos vídeos (identidade.py): fundo com a própria foto desfocada no azul do
Fafito, a foto grande, a chamada do redator, "Na loja" riscado → "Aqui" (sem o "Na loja"
quando o desconto passa de 60%) e "LINK NA BIO" com o Fafito. O nicho aparece só numa
etiqueta pequena. A API do Instagram não põe figurinha de link no story: o link fica na bio
(página do Worker, bio.py).

gerar(p, canal) devolve os bytes do JPG, ou None se faltar o Pillow ou a foto.
"""

import io

import identidade as idv
from cupom_arte import Image, _mascote_original
from identidade import AMARELO, BRANCO, CREME, LARANJA, VERMELHO, colar, reais, sem_emoji
from publisher import _foto_jpg, imagem_oferta

L, A = 1080, 1920
MARGEM = 80
ARROBA = idv.ARROBA
_reais = reais


def gerar(p: dict, canal: str = "", foto: bytes | None = None, frase: str | None = None,
          manual: bool = False) -> bytes | None:
    """JPG 1080x1920. frase: texto de capa no topo (no lugar da chamada). manual: story para postar
    à mão, sem o "LINK NA BIO" (no lugar entra a figurinha "LINK DE COMPRA AQUI 👈" do Instagram)."""
    if Image is None:
        return None
    try:
        foto = foto or _foto_jpg(imagem_oferta(p))
        if not foto:
            print("[Story] Oferta sem foto: sem arte")
            return None
        return _desenhar(p, canal, foto, frase, manual)
    except Exception as e:  # noqa: BLE001 — a arte é extra
        print(f"[Story] Não gerou a arte: {e}")
        return None


def _desenhar(p: dict, canal: str, foto: bytes, frase: str | None = None, manual: bool = False) -> bytes:
    from PIL import ImageDraw
    import estilos
    produto = Image.open(io.BytesIO(foto)).convert("RGBA")
    img = idv.fundo_desfocado(produto, L, A, estilo=estilos.escolher("story", str(p.get("_nome") or p.get("productName") or "")))
    util = L - 2 * MARGEM

    # topo (abaixo do nome do perfil, que o Instagram põe no topo): selo + etiqueta do nicho
    colar(img, idv.pilula("OFERTA DO DIA", 54, fundo=LARANJA, cor=BRANCO, pad_x=40, pad_y=20), L / 2, 250)
    etq = idv.etiqueta(canal)
    colar(img, etq, L / 2, 340)
    chamada = sem_emoji(p.get("_chamada") or "").upper()[:48]
    y = 420
    if frase:
        t = idv.capa_texto(frase, None, 84, util, 3, reduzir_ate=60)
        colar(img, t, L / 2, y + t.height / 2)
        y += t.height + 30
    elif chamada:
        t = idv.texto(chamada, 64, util, 2, cor=BRANCO, reduzir_ate=48)
        colar(img, t, L / 2, y + t.height / 2)
        y += t.height + 30

    # a foto grande
    caixa_h = 1090 - y
    f = idv.sombra(idv.foto_recortada(produto, util, caixa_h), raio=22, alfa=170)
    colar(img, f, L / 2, y + caixa_h / 2)

    # nome, "Na loja" riscado e o "Aqui"
    import narracao
    nome = idv.texto(narracao._nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""), 9),
                     50, util, 2, cor=CREME)
    colar(img, nome, L / 2, 1155)
    y = 1268
    ref = idv.preco_referencia(p)
    if ref:
        na_loja = idv.texto(f"Na loja: {reais(ref)}", 54, util, 1, cor=CREME)
        colar(img, na_loja, L / 2, y)
        x0 = L / 2 - na_loja.width / 2
        ImageDraw.Draw(img).line([x0 - 8, y + 6, x0 + na_loja.width + 8, y - 4], fill=VERMELHO + (255,), width=10)
        y += 105
    aqui = idv.texto(f"Aqui: {reais((p.get('priceMin') or 0) / 100_000)}", 112, util, 1, cor=AMARELO,
                     reduzir_ate=80, espessura=9)
    colar(img, aqui, L / 2, y + 10)
    if p.get("_preco_em"):  # Amazon: preço com data e hora (política do Associados)
        colar(img, idv.texto(f"Preço de {p['_preco_em']}, pode mudar", 34, util, 1, cor=CREME, espessura=3),
              L / 2, y + 100)

    # rodapé (acima da caixa de resposta do story): LINK NA BIO + Fafito
    if not manual:  # no manual, esse espaço fica para a figurinha de link
        colar(img, idv.pilula("LINK NA BIO", 72, fundo=LARANJA, cor=BRANCO, pad_x=44, pad_y=22), 380, A - 330)
    colar(img, idv.texto(ARROBA, 42, 560, 1, cor=CREME, espessura=3), 380, A - 235)
    mascote = _mascote_original()
    if mascote is not None:
        mascote = mascote.resize((round(mascote.width * 330 / mascote.height), 330), Image.LANCZOS)
        img.alpha_composite(mascote, (L - mascote.width - 40, A - mascote.height - 110))

    saida = io.BytesIO()
    img.convert("RGB").save(saida, "JPEG", quality=90)
    return saida.getvalue()
