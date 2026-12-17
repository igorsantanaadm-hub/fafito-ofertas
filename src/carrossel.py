"""
carrossel.py — Carrossel no Instagram (4:5, 1080x1350), 3 por semana, pela API da Meta.

  slide 1     capa com o gancho do tema ("5 PRESENTES ATÉ R$ 50") e as fotos;
  slides 2-6  1 produto por slide: foto grande, nome, "Na loja" riscado → "Aqui";
  último      "Salva pra não perder · link na bio" com o Fafito.

Mesma identidade dos vídeos (identidade.py) e mesmos temas do Top 5 (top5.py). Os JPGs
vão para o Worker (link público de 7 dias, que a Meta baixa) e o carrossel é publicado
por meta_redes.publicar_carrossel. Sem META_TOKEN (ou PUBLICAR_REDES=nao), os slides
vão para o chat de alertas para postar à mão.

    python src/carrossel.py

Secrets: META_TOKEN, BUSCA_BOT_TOKEN (link público), TELEGRAM_BOT_TOKEN e
TELEGRAM_ALERT_CHAT_ID (como ALERT_CHAT_ID).
"""

from __future__ import annotations

import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

import identidade as idv
from identidade import AMARELO, BRANCO, CREME, LARANJA, VERMELHO, colar, reais, sem_emoji

RAIZ = Path(__file__).parent.parent
LOG = RAIZ / "channels" / "carrosseis_log.json"
W, H = 1080, 1350
MARGEM = 70
CX = W // 2


def _nome(p: dict, palavras: int = 9) -> str:
    import narracao
    return narracao._nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""), palavras)


def slide_capa(tema: dict, fotos: list) -> Image.Image:
    q = idv.fundo_desfocado(next((f for f in reversed(fotos) if f is not None), None), W, H)
    colar(q, idv.pilula("TOP 5 DO FAFITO", 40, fundo=LARANJA, cor=BRANCO), CX, 110)
    gancho = idv.texto(tema["gancho"], 104, W - 2 * MARGEM, 3, cor=BRANCO, reduzir_ate=72)
    colar(q, gancho, CX, 190 + gancho.height / 2)
    mini = [idv.sombra(idv.foto_recortada(f, 300, 300, raio=28), raio=12) if f is not None else None for f in fotos]
    pos = [(CX - 300, 760, -7), (CX, 720, 3), (CX + 300, 760, 7), (CX - 160, 1040, 5), (CX + 160, 1040, -5)]
    for m, (x, y, a) in zip(mini, pos):
        colar(q, m, x, y, angulo=a)
    seta = idv.pilula("ARRASTA PRO LADO", 42, fundo=idv.AZUL, cor=CREME)
    colar(q, seta, CX, H - 90)
    return q


def slide_produto(canal: str, p: dict, foto: Image.Image | None, pos: int) -> Image.Image:
    q = idv.fundo_desfocado(foto, W, H)
    numero = idv.pilula(f"#{pos}", 64, fundo=AMARELO, cor=idv.PRETO, pad_x=30, pad_y=14)
    colar(q, numero, MARGEM + numero.width / 2, 90)
    etq = idv.etiqueta(canal, 34)
    colar(q, etq, W - MARGEM - etq.width / 2, 90)
    if foto is not None:
        colar(q, idv.sombra(idv.foto_recortada(foto, 780, 700), raio=20, alfa=170), CX, 540)
    nome = idv.texto(_nome(p), 54, W - 2 * MARGEM, 2, cor=CREME)
    colar(q, nome, CX, 960)
    y = 1070
    ref = idv.preco_referencia(p)
    if ref:
        na_loja = idv.texto(f"Na loja: {reais(ref)}", 50, W - 2 * MARGEM, 1, cor=CREME)
        colar(q, na_loja, CX, y)
        x0 = CX - na_loja.width / 2
        from PIL import ImageDraw
        ImageDraw.Draw(q).line([x0 - 8, y + 6, x0 + na_loja.width + 8, y - 4], fill=VERMELHO + (255,), width=10)
        y += 100
    aqui = idv.texto(f"Aqui: {reais(p['priceMin'] / 100_000)}", 100, W - 2 * MARGEM, 1, cor=AMARELO,
                     reduzir_ate=70, espessura=8)
    colar(q, aqui, CX, y + 20)
    colar(q, idv.texto(idv.ARROBA, 34, 600, 1, cor=CREME, espessura=3), CX, H - 50)
    return q


def slide_final(fotos: list) -> Image.Image:
    q = idv.fundo_desfocado(next((f for f in fotos if f is not None), None), W, H)
    colar(q, idv.marcador(170), CX, 170)
    colar(q, idv.texto("SALVA PRA NÃO PERDER", 92, W - 2 * MARGEM, 2, cor=BRANCO), CX, 390)
    colar(q, idv.pilula("LINK NA BIO", 78, fundo=LARANJA, cor=BRANCO, pad_x=48, pad_y=24), CX, 580)
    colar(q, idv.texto(f"{idv.ARROBA} · ofertas todo dia", 40, W - 2 * MARGEM, 1, cor=CREME, espessura=3), CX, 680)
    m = idv.mascote(600)
    if m is not None:
        q.alpha_composite(m, (CX - m.width // 2, H - m.height + 20))
    return q


def gerar_slides(tema: dict, itens: list, fotos: list) -> list[bytes]:
    """JPGs do carrossel: capa, 1 por produto (do 5º ao 1º) e o final."""
    imagens = [slide_capa(tema, fotos)]
    n = len(itens)
    for i, ((canal, p), foto) in enumerate(zip(itens, fotos)):
        imagens.append(slide_produto(canal, p, foto, n - i))
    imagens.append(slide_final(fotos))
    saida = []
    for img in imagens:
        b = io.BytesIO()
        img.convert("RGB").save(b, "JPEG", quality=90)
        saida.append(b.getvalue())
    return saida


def legenda(tema: dict, itens: list) -> str:
    from videos import _linha_preco
    hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m")
    linhas = [f"#{len(itens) - i} {_nome(p)}: {_linha_preco(p)}" for i, (_, p) in enumerate(itens)]
    return (f"{tema['gancho']} 👉 arrasta pro lado\n\n" + "\n".join(linhas) +
            f"\n\n📌 Salva pra não perder · todos os links na bio\nPreços de {hoje}, sujeitos a alteração."
            "\n\n#achadinhos #ofertas #promocao #fafitoofertas")


def main():
    import meta_redes
    import top5
    from publisher import _enviar, link_oferta
    from stories import subir_imagem
    from video_oferta import baixar_foto

    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    publicar = os.getenv("PUBLICAR_REDES", "sim").lower() != "nao" and meta_redes.ativo()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    evitar = {i for e in log[-2:] for i in e.get("itens", [])}
    agora = datetime.now(timezone.utc)
    # rodízio próprio (deslocado do Top 5 em vídeo, para não sair o mesmo tema no mesmo dia)
    tema, itens = top5.escolher(agora + timedelta(days=7), evitar=evitar)
    if not tema:
        print("[Carrossel] Nenhum tema com 5 ofertas na semana")
        return
    fotos = [baixar_foto(p) for _, p in itens]
    slides = gerar_slides(tema, itens, fotos)
    texto = legenda(tema, itens)
    print(f"[Carrossel] {tema['id']}: {len(slides)} slides\n{texto}")
    chave = f"carrossel-{agora:%Y%m%d}-{tema['id']}"
    resultado, ids = "", {}
    if publicar:
        urls = [subir_imagem(f"{chave}-{i}.jpg", b) for i, b in enumerate(slides)]
        if all(urls):
            try:
                ids["instagram"] = meta_redes.publicar_carrossel(urls, meta_redes.cortar(texto))
                resultado = "✅ carrossel instagram: publicado"
            except Exception as e:  # noqa: BLE001
                resultado = f"❌ carrossel instagram: {meta_redes._limpar(e)[:300]}"
        else:
            resultado = "❌ carrossel instagram: sem link público das imagens"
        print(f"[Carrossel] {resultado}")
    if chat and (not publicar or resultado.startswith("❌")):
        links = "\n".join(f"#{len(itens) - i} {link_oferta(p)}" for i, (_, p) in enumerate(itens))
        cap = (f"{resultado}\n\n" if resultado else "") + f"{texto}\n\n— links:\n{links}"
        midias = [{"type": "photo", "media": f"attach://s{i}"} for i in range(len(slides))]
        midias[0]["caption"] = cap[:1024]
        _enviar("sendMediaGroup", chat, {"chat_id": chat, "media": json.dumps(midias)},
                arquivos={f"s{i}": (f"s{i}.jpg", b, "image/jpeg") for i, b in enumerate(slides)})
    entrada = {"itemId": chave, "tema": tema["id"], "itens": [str(p["itemId"]) for _, p in itens],
               "gerado_em": agora.isoformat(timespec="seconds")}
    if ids:
        entrada["meta"] = ids
    log.append(entrada)
    LOG.write_text(json.dumps(log[-200:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
