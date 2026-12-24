"""
carrossel.py — Série "Achados do Fafito #N" no Instagram (4:5, 1080x1350), 3 por semana, pela API da Meta.

  slide 1      capa: "ACHADOS DO FAFITO #N" + gancho num dos modelos de achadinhos
               (narracao.MODELOS_GANCHO, sem repetir o do carrossel anterior), com a palavra-chave
               na caixa colorida, e as fotos dos produtos;
  slides 2-9   8 produtos, 1 por slide: foto (ou um quadro do vídeo oficial do anúncio) com uma
               frase curta por cima. SEM preço (o preço muda; o link chega no direct);
  slide 10     "Comenta QUERO que te mando todos os links" com o Fafito.

Os 8 links ficam num número só ("POST 123", Worker → D1): quem comenta QUERO recebe todos no
direct (workers/busca/src/quero.js). Legenda em 3 partes (legendas.py). Os JPGs vão para o
Worker (link público de 7 dias, que a Meta baixa) e o carrossel é publicado por
meta_redes.publicar_carrossel. Sem META_TOKEN (ou PUBLICAR_REDES=nao), os slides vão para o
chat de alertas para postar à mão.

    python src/carrossel.py

Secrets: META_TOKEN, BUSCA_BOT_TOKEN (link público + número do post), TELEGRAM_BOT_TOKEN e
TELEGRAM_ALERT_CHAT_ID (como ALERT_CHAT_ID).
"""

from __future__ import annotations

import io
import json
import os
import random
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

import identidade as idv
from identidade import AMARELO, BRANCO, CREME, LARANJA, colar, sem_emoji

RAIZ = Path(__file__).parent.parent
LOG = RAIZ / "channels" / "carrosseis_log.json"
W, H = 1080, 1350
MARGEM = 70
CX = W // 2
N_PRODUTOS = 8                 # capa + 8 + final = 10 slides
POR_NICHO = 3                  # variedade: no máximo 3 do mesmo nicho
FRASE_MAX = 34
# modelos que funcionam para uma lista de achados (o "Troque X… por isso" é de um produto só)
MODELOS_SERIE = ["porcaria", "doido", "julguei", "nao_vejam", "presente"]


def _nome(p: dict, palavras: int = 7) -> str:
    import narracao
    return narracao._nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""), palavras)


# ------------------------------------------------------------ escolha

def numero_da_serie(log: list) -> int:
    """Próximo #N da série (conta só as edições "Achados do Fafito")."""
    return max([int(e.get("serie") or 0) for e in log] + [0]) + 1


_GENERICAS = {"profissional", "original", "bluetooth", "portatil", "portátil", "smart", "kit", "novo", "nova",
              "unidades", "unid", "silicone", "premium", "preto", "preta", "branco", "branca"}


def _tipo(p: dict) -> set:
    """Palavras que dizem o que o produto é (para não repetir 3 bicicletas no mesmo carrossel)."""
    nome = re.sub(r"[^\wÀ-ÿ ]", " ", sem_emoji(p.get("_nome") or p.get("productName") or "")).lower().split()
    return {w for w in nome[:4] if len(w) >= 5 and w not in _GENERICAS and not w.isdigit()}


def escolher_produtos(ofertas: list, evitar: set = frozenset(), n: int = N_PRODUTOS) -> list:
    """[(canal, produto)]: os de melhor nota da semana, sem repetir nome, com variedade de nichos;
    os que têm vídeo do anúncio ganham um empurrão (rendem um quadro melhor)."""
    import top5
    lista = [(c, p) for c, p in ofertas
             if str(p.get("itemId")) not in evitar and p["priceMin"] / 100_000 >= top5.PRECO_MINIMO]
    lista.sort(key=lambda x: -(top5._nota(x[1]) + (5 if x[1].get("video") else 0)))
    escolhidos, nomes, tipos, por_canal = [], set(), set(), {}
    for canal, p in lista:
        nome = sem_emoji(p.get("_nome") or p.get("productName") or "").lower()[:40]
        tipo = _tipo(p)
        if nome in nomes or tipo & tipos or por_canal.get(canal, 0) >= POR_NICHO:
            continue
        escolhidos.append((canal, p))
        nomes.add(nome)
        tipos |= tipo
        por_canal[canal] = por_canal.get(canal, 0) + 1
        if len(escolhidos) == n:
            break
    return escolhidos


def frase_curta(p: dict) -> str:
    """Frase por cima da foto, sem preço: a chamada do redator (se curta) ou o 1º benefício."""
    import narracao
    chamada = sem_emoji(p.get("_chamada") or "").strip()
    if chamada and len(chamada) <= FRASE_MAX and not re.search(r"r\$|reais|%|\d+\s*off", chamada, re.I):
        return chamada
    bens = narracao._beneficios_regras(p)
    return bens[0] if bens else "Achado do dia"


def gancho_serie(evitar: str | None, rng=None) -> tuple[str, str, str]:
    """(modelo, gancho, destaque) da capa, sem repetir o modelo do carrossel anterior."""
    import narracao
    rng = rng or random
    modelo = rng.choice([m for m in MODELOS_SERIE if m != evitar])
    gancho = narracao.gancho_regras({"productName": ""}, None, modelo)
    if modelo == "presente":
        gancho = "POV: você achou os presentes que todo mundo vai amar"
    return modelo, gancho, narracao.destaque_do_gancho(gancho, modelo)


def quadro_do_video(p: dict, segundo: float = 1.2) -> Image.Image | None:
    """Um quadro do vídeo oficial do anúncio (se houver), para usar no lugar da foto."""
    from video_oferta import _ffmpeg, baixar_video
    pasta = tempfile.mkdtemp(prefix="fafito-car-")
    arq = baixar_video(p, pasta)
    if not arq:
        return None
    saida = os.path.join(pasta, "quadro.png")
    proc = subprocess.run([_ffmpeg(), "-loglevel", "error", "-y", "-ss", str(segundo), "-i", arq,
                           "-frames:v", "1", saida], capture_output=True)
    if proc.returncode != 0 or not os.path.exists(saida):
        return None
    return Image.open(saida).convert("RGBA")


# ------------------------------------------------------------ slides

def slide_capa(n: int, gancho: str, destaque: str, fotos: list, estilo: str = "natural") -> Image.Image:
    validas = [f for f in fotos if f is not None]
    q = idv.fundo_desfocado(validas[0] if validas else None, W, H, estilo=estilo)
    colar(q, idv.pilula(f"ACHADOS DO FAFITO #{n}", 44, fundo=LARANJA, cor=BRANCO), CX, 105)
    texto = idv.capa_texto(gancho, destaque, 104, W - 2 * MARGEM, 4, reduzir_ate=70)
    colar(q, texto, CX, 175 + texto.height / 2)
    topo = 175 + texto.height + 40
    mini = [idv.sombra(idv.foto_recortada(f, 290, 290, raio=28), raio=12) for f in validas[:4]]
    centro_y = topo + (H - 130 - topo) / 2
    pos = [(CX - 165, centro_y - 105, -6), (CX + 165, centro_y - 115, 5),
           (CX - 150, centro_y + 165, 4), (CX + 170, centro_y + 155, -5)]
    for m, (x, y, a) in zip(mini, pos):
        colar(q, m, x, y, angulo=a)
    colar(q, idv.pilula("ARRASTA PRO LADO ➜".replace("➜", ">>"), 42, fundo=idv.AZUL, cor=CREME), CX, H - 80)
    return q


def slide_produto(canal: str, p: dict, foto: Image.Image | None, pos: int, total: int,
                  estilo: str = "natural") -> Image.Image:
    q = idv.fundo_desfocado(foto, W, H, estilo=estilo)
    contador = idv.pilula(f"{pos}/{total}", 46, fundo=AMARELO, cor=idv.PRETO, pad_x=26, pad_y=12)
    colar(q, contador, MARGEM + contador.width / 2, 85)
    etq = idv.etiqueta(canal, 34)
    colar(q, etq, W - MARGEM - etq.width / 2, 85)
    frase = idv.capa_texto(frase_curta(p), None, 96, W - 2 * MARGEM, 2, reduzir_ate=64)
    colar(q, frase, CX, 150 + frase.height / 2)
    topo = 150 + frase.height + 30
    if foto is not None:
        alt = H - 150 - topo
        colar(q, idv.sombra(idv.foto_recortada(foto, 860, alt), raio=20, alfa=170), CX, topo + alt / 2)
    nome = idv.texto(_nome(p), 40, W - 2 * MARGEM, 2, cor=CREME, espessura=4)
    colar(q, nome, CX, H - 95)
    return q


def slide_final(fotos: list, estilo: str = "natural") -> Image.Image:
    q = idv.fundo_desfocado(next((f for f in fotos if f is not None), None), W, H, estilo=estilo)
    texto = idv.capa_texto('Comenta "QUERO" que te mando todos os links', "quero", 104, W - 2 * MARGEM, 4,
                           reduzir_ate=72)
    colar(q, texto, CX, 150 + texto.height / 2)
    y = 150 + texto.height + 70
    colar(q, idv.pilula("NO DIRECT · OU LINK NA BIO", 44, fundo=LARANJA, cor=BRANCO, pad_x=36, pad_y=16), CX, y)
    colar(q, idv.texto(idv.ARROBA, 40, W - 2 * MARGEM, 1, cor=CREME, espessura=3), CX, y + 80)
    m = idv.mascote(min(560, H - int(y) - 110))
    if m is not None:
        q.alpha_composite(m, (CX - m.width // 2, H - m.height + 20))
    return q


def gerar_slides(n: int, gancho: str, destaque: str, itens: list, fotos: list) -> list[bytes]:
    """JPGs: capa, 1 por produto e o final."""
    import estilos
    estilo = estilos.escolher("carrossel")   # o mesmo no carrossel todo
    imagens = [slide_capa(n, gancho, destaque, fotos, estilo)]
    for i, ((canal, p), foto) in enumerate(zip(itens, fotos), start=1):
        imagens.append(slide_produto(canal, p, foto, i, len(itens), estilo))
    imagens.append(slide_final(fotos, estilo))
    saida = []
    for img in imagens:
        b = io.BytesIO()
        img.convert("RGB").save(b, "JPEG", quality=90)
        saida.append(b.getvalue())
    return saida


def legenda(n: int, itens: list, rede: str = "meta", numero: int | None = None) -> str:
    import legendas
    nomes = " · ".join(f"{i}. {_nome(p, 4)}" for i, (_, p) in enumerate(itens, start=1))
    descricao = (f"Achados do Fafito #{n}: {len(itens)} coisas que valem cada centavo.\n{nomes}")
    nichos = []
    for c, _ in itens:
        if c not in nichos:
            nichos.append(c)
    import narracao
    lojas = []
    for _, p in itens:
        loja = narracao.LOJAS.get(str(p.get("fonte") or "").lower())
        if loja and loja not in lojas:
            lojas.append(loja)
    palavras = ["achadinhos", "achados"] + lojas[:2] + ["presente"] + nichos[:2]
    return legendas.montar(descricao, palavras, rede, numero, varios=True)


# ------------------------------------------------------------ main

def main():
    import legendas
    import meta_redes
    import top5
    from publisher import _enviar, link_oferta
    from rastreio import link_com_origem
    from stories import subir_imagem
    from video_oferta import baixar_foto

    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    publicar = os.getenv("PUBLICAR_REDES", "sim").lower() != "nao" and meta_redes.ativo()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    evitar = {i for e in log[-3:] for i in e.get("itens", [])}
    itens = escolher_produtos(top5.ofertas_recentes(), evitar)
    if len(itens) < 5:
        print(f"[Carrossel] Só {len(itens)} ofertas na semana: sem carrossel hoje")
        return
    n = numero_da_serie(log)
    ultimo = next((e.get("modelo") for e in reversed(log) if e.get("modelo")), None)
    modelo, gancho, destaque = gancho_serie(ultimo)
    fotos = [quadro_do_video(p) or baixar_foto(p) for _, p in itens]
    slides = gerar_slides(n, gancho, destaque, itens, fotos)
    agora = datetime.now(timezone.utc)
    chave = f"carrossel-{agora:%Y%m%d}-{n}"
    numero = None
    if publicar:
        pares = [(_nome(p, 6), link_com_origem(p, "carrossel", c))
                 for i, (c, p) in enumerate(itens, start=1)]
        numero = legendas.registrar_post("carrossel", f"Achados do Fafito #{n}", pares)
    texto = legenda(n, itens, "meta", numero)
    print(f"[Carrossel] Achados do Fafito #{n} ({modelo}): {len(slides)} slides\n{texto}")
    resultado, ids = "", {}
    if publicar:
        urls = [subir_imagem(f"{chave}-{i}.jpg", b) for i, b in enumerate(slides)]
        if all(urls):
            try:
                ids["instagram"] = meta_redes.publicar_carrossel(urls, meta_redes.cortar(texto))
                resultado = "✅ carrossel instagram: publicado"
                legendas.ligar_midia(numero, ids)
            except Exception as e:  # noqa: BLE001
                resultado = f"❌ carrossel instagram: {meta_redes._limpar(e)[:300]}"
        else:
            resultado = "❌ carrossel instagram: sem link público das imagens"
        print(f"[Carrossel] {resultado}")
    if chat and (not publicar or resultado.startswith("❌")):
        links = "\n".join(f"{i}. {link_oferta(p)}" for i, (_, p) in enumerate(itens, start=1))
        cap = (f"{resultado}\n\n" if resultado else "") + f"{texto}\n\n— links:\n{links}"
        midias = [{"type": "photo", "media": f"attach://s{i}"} for i in range(len(slides))]
        midias[0]["caption"] = cap[:1024]
        _enviar("sendMediaGroup", chat, {"chat_id": chat, "media": json.dumps(midias)},
                arquivos={f"s{i}": (f"s{i}.jpg", b, "image/jpeg") for i, b in enumerate(slides)})
    entrada = {"itemId": chave, "serie": n, "modelo": modelo, "gancho": gancho,
               "itens": [str(p["itemId"]) for _, p in itens], "gerado_em": agora.isoformat(timespec="seconds")}
    if numero:
        entrada["post"] = numero
    if ids:
        entrada["meta"] = ids
    log.append(entrada)
    LOG.write_text(json.dumps(log[-200:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
