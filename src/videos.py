"""
videos.py — Escolhe as melhores ofertas postadas recentemente nos canais, gera o
vídeo vertical de cada uma (video_oferta.py) e manda no chat de alertas, com a
legenda pronta para TikTok / YouTube Shorts / Reels.

Enquanto a publicação automática (Buffer para o TikTok, API do YouTube) não
estiver ligada, é daqui que você baixa o vídeo e posta.

    python src/videos.py            # 2 vídeos
    python src/videos.py 3          # 3 vídeos

Secrets: TELEGRAM_BOT_TOKEN e TELEGRAM_ALERT_CHAT_ID (como ALERT_CHAT_ID).
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import re

import requests

import buffer_redes
import meta_redes
import vip
from rastreio import link_com_origem
from publisher import HASHTAGS, _enviar, link_oferta
from video_oferta import gerar_video, sem_emoji, _reais

RAIZ = Path(__file__).parent.parent
LOG = RAIZ / "channels" / "videos_log.json"
CANAIS = ["tech", "casa", "beleza", "moda", "pet", "fitness", "baby", "livros"]
JANELA_HORAS = 36


def _data(texto: str):
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def candidatos(feitos: set) -> list:
    """Ofertas das últimas JANELA_HORAS horas, ainda sem vídeo, da melhor nota para a pior."""
    limite = datetime.now(timezone.utc) - timedelta(hours=JANELA_HORAS)
    saida = []
    for canal in CANAIS:
        caminho = RAIZ / "channels" / canal / "posts_log.json"
        if not caminho.exists():
            continue
        for e in json.loads(caminho.read_text(encoding="utf-8")):
            p = e.get("produto_data")
            quando = _data(e.get("postado_em") or "")
            if not p or not quando or quando < limite or str(e.get("itemId")) in feitos:
                continue
            if not p.get("priceMin") or not (p.get("imagem") or p.get("imageUrl")):
                continue
            saida.append((e.get("score", 0), quando, canal, dict(p, _canal=canal)))
    saida.sort(key=lambda x: (-x[0], -x[1].timestamp()))
    return saida


def escolher(lista: list, n: int) -> list:
    """Os n melhores, no máximo 1 por canal (variedade)."""
    escolhidos, canais = [], set()
    for score, _, canal, p in lista:
        if canal in canais:
            continue
        escolhidos.append((canal, p))
        canais.add(canal)
        if len(escolhidos) == n:
            break
    return escolhidos


def legenda(p: dict, canal: str) -> str:
    """Texto para colar no TikTok / Shorts (sem link: lá o link fica na bio)."""
    preco = p["priceMin"] / 100_000
    desc = p.get("priceDiscountRate") or 0
    nome = sem_emoji(p.get("_nome") or p.get("productName") or "")[:90]
    linhas = [p.get("_chamada") or "ACHADO DO DIA", "", nome]
    if 0 < desc < 1:
        linhas.append(f"De {_reais(preco / (1 - desc))} por {_reais(preco)} (-{round(desc * 100)}%)")
    else:
        linhas.append(f"Por {_reais(preco)}")
    tags = ["achadinhos", "ofertas", "promocao", "fafitoofertas"] + [
        t for t in HASHTAGS.get(canal, []) if t != "oferta"]
    linhas += ["", "🔗 Link na bio: ofertas todo dia no Telegram", "", " ".join("#" + t for t in tags)]
    return "\n".join(linhas)


def textos_redes(p: dict, canal: str, link: str = "") -> dict:
    """legenda (TikTok/YouTube), curto com o link da oferta (X: link clicável) e título."""
    preco = p["priceMin"] / 100_000
    desc = p.get("priceDiscountRate") or 0
    nome = sem_emoji(p.get("_nome") or p.get("productName") or "")
    chamada = (p.get("_chamada") or "").strip()
    pct = f" (-{round(desc * 100)}%)" if 0 < desc < 1 else ""
    # X: encurta o nome se precisar, nunca o link (buffer_redes.texto_x)
    curto = buffer_redes.texto_x(f"{chamada}\n\n" if chamada else "", nome[:90],
                                 f"\nPor {_reais(preco)}{pct}\n\n👉 {link or link_oferta(p)}\n\n#ofertas #fafitoofertas")
    titulo = f"{nome[:60]} por {_reais(preco)}{pct}"
    return {"legenda": legenda(p, canal), "curto": curto.strip(), "titulo": titulo}


def encurtar(url: str) -> str:
    """Link curto do Worker (/ir/...) para o X, que corta o texto em 280; o original se falhar."""
    w = vip.worker() if url else None
    if not w:
        return url
    try:
        resp = requests.post(f"{w[0]}/curto", json={"url": url}, timeout=30, headers={"X-Fafito-Secret": w[1]})
        return (resp.json().get("url") or url) if resp.status_code < 400 else url
    except Exception:
        return url


def subir_video(arquivo: Path) -> str:
    """Guarda o MP4 no Worker (7 dias) e devolve o link público; "" se não der."""
    w = vip.worker()
    if not w:
        print("[Vídeos] Sem BUSCA_BOT_TOKEN/webhook: não dá para gerar o link público do vídeo")
        return ""
    nome = re.sub(r"[^a-z0-9._-]", "-", arquivo.name.lower())
    resp = requests.put(f"{w[0]}/midia/{nome}", data=arquivo.read_bytes(), timeout=120,
                        headers={"X-Fafito-Secret": w[1], "Content-Type": "video/mp4"})
    if resp.status_code >= 400:
        print(f"[Vídeos] Worker recusou o vídeo ({resp.status_code}): {resp.text[:200]}")
        return ""
    return resp.json().get("url", "")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    feitos = {str(x.get("itemId")) for x in log}
    escolhidos = escolher(candidatos(feitos), n)
    if not escolhidos:
        print("[Vídeos] Nenhuma oferta nova para virar vídeo")
        return
    pasta = Path(os.getenv("VIDEOS_DIR") or tempfile.mkdtemp())
    pasta.mkdir(parents=True, exist_ok=True)
    for canal, p in escolhidos:
        arquivo = pasta / f"{canal}-{str(p['itemId']).replace('/', '_')}.mp4"
        if not gerar_video(p, str(arquivo), canal):
            print(f"[Vídeos] ffmpeg falhou: {p.get('productName', '')[:50]}")
            continue
        texto = legenda(p, canal)
        print(f"[Vídeos] {arquivo.name} ({arquivo.stat().st_size // 1024} KB)\n{texto}\n")
        # link com o sub-ID dos vídeos (video-<canal>), quando a loja aceita: métrica por origem
        ids_meta = publicar_e_avisar(arquivo, lambda: textos_redes(p, canal, encurtar(link_com_origem(p, "video", canal))),
                                     f"{texto}\n\n— oferta: {link_oferta(p)}", chat)
        entrada = {"itemId": str(p["itemId"]), "canal": canal, "nome": p.get("productName", "")[:60],
                   "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if ids_meta:
            entrada["meta"] = ids_meta  # ids no Instagram/Facebook: a coleta de métricas lê daqui
        log.append(entrada)
    LOG.write_text(json.dumps(log[-300:], ensure_ascii=False, indent=2), encoding="utf-8")


def publicar_e_avisar(arquivo: Path, textos, texto_alerta: str, chat: str) -> dict:
    """TikTok / X / YouTube pelo Buffer (com BUFFER_API_KEY) e Instagram / Facebook direto pela Meta
    (com META_TOKEN, desde 07/12/2026), se PUBLICAR_REDES for diferente de "nao". Depois, o vídeo no
    chat de alertas com o resultado. textos: função que devolve os textos das redes.
    Devolve os ids do Instagram/Facebook ({ rede: id }), que a coleta de métricas usa."""
    resultado, ids_meta, res = "", {}, []
    publicar = os.getenv("PUBLICAR_REDES", "sim").lower() != "nao"
    usa_buffer = publicar and buffer_redes.ativo()
    usa_meta = publicar and meta_redes.ativo()
    if usa_buffer or usa_meta:
        url = subir_video(arquivo)
        if usa_buffer:
            res += buffer_redes.publicar(url, textos()) if url else [("buffer", False, "sem link público")]
        if usa_meta:
            # Instagram/Facebook não dependem do link: sem ele, o vídeo vai como arquivo
            r_meta, ids_meta = meta_redes.publicar(arquivo, url, textos())
            res += r_meta
        resultado = "\n".join(f"{'✅' if ok else '❌'} {rede}: {'publicado' if ok else det}" for rede, ok, det in res)
        print(f"[Vídeos] Redes:\n{resultado}")
    aviso = aviso_do_video(res, publicou=bool(usa_buffer or usa_meta))
    if chat and aviso == "video":
        # sem publicação automática (PUBLICAR_REDES=nao ou sem chaves): o vídeo vai ao chat para postar à mão
        cap = texto_alerta[:1024]
        with open(arquivo, "rb") as f:
            _enviar("sendVideo", chat,
                    {"chat_id": chat, "caption": cap, "supports_streaming": "true",
                     "width": "1080", "height": "1920"},
                    arquivos={"video": (arquivo.name, f.read(), "video/mp4")})
    elif chat and aviso:
        # 08/12/2026: post novo que saiu certo não avisa mais; só chega alerta quando alguma rede falhou
        _enviar("sendMessage", chat, {"chat_id": chat, "text": (aviso + "\n\n" + texto_alerta)[:4000],
                                      "link_preview_options": {"is_disabled": True}})
    return ids_meta


def aviso_do_video(res: list, publicou: bool) -> str:
    """O que mandar ao chat de alertas depois de um vídeo (08/12/2026: só falha avisa).
    "video" = mandar o próprio vídeo (não houve publicação automática); texto = alerta de falha; "" = nada."""
    if not publicou:
        return "video"
    falhas = [(rede, det) for rede, ok, det in res if not ok]
    if not falhas:
        return ""
    return "⚠️ Fafito — vídeo: " + ", ".join(rede for rede, _ in falhas) + " falhou:\n" + \
        "\n".join(f"❌ {rede}: {det}" for rede, det in falhas)


def textos_top5(itens: list) -> dict:
    """Legenda do Top 5 (TikTok/YouTube), texto curto (X, sem link: cada link é longo) e título."""
    linhas, curtas = [], []
    for i, (canal, p) in enumerate(itens):
        pos = len(itens) - i
        nome = sem_emoji(p.get("_nome") or p.get("productName") or "")
        preco = _reais(p["priceMin"] / 100_000)
        pct = round((p.get("priceDiscountRate") or 0) * 100)
        linhas.append(f"#{pos} {nome[:70]}: {preco} (-{pct}%)")
        import narracao
        curtas.append(f"{pos}. {narracao._nome_curto(nome, 4)[:30]}: {preco}")
    hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m")
    tags = "#achadinhos #ofertas #promocao #top5 #fafitoofertas"
    legenda_ = ("🔥 TOP 5 ACHADOS DA SEMANA\n\n" + "\n".join(linhas[::-1]) +
                f"\n\n🔗 Todos os links na bio: ofertas todo dia no Telegram\n"
                f"Preços de {hoje}, sujeitos a alteração.\n\n{tags}")
    curto = "🔥 TOP 5 da semana do Fafito\n\n" + "\n".join(curtas[::-1]) + "\n\nLinks no perfil 👆 #ofertas #fafitoofertas"
    return {"legenda": legenda_, "curto": curto, "titulo": "Top 5 achados da semana"}


def main_top5():
    import top5
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    ano, semana, _ = datetime.now(timezone.utc).isocalendar()
    chave = f"top5-{ano}-{semana:02d}"
    if chave in {str(x.get("itemId")) for x in log} and os.getenv("FORCAR_TOP5", "") != "sim":
        print(f"[Top 5] {chave} já saiu nesta semana")
        return
    pasta = Path(os.getenv("VIDEOS_DIR") or tempfile.mkdtemp())
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"{chave}.mp4"
    ok, itens = top5.gerar_top5(str(arquivo))
    if not ok:
        return
    textos = textos_top5(itens)
    links = "\n".join(f"#{len(itens) - i} {link_oferta(p)}" for i, (_, p) in enumerate(itens))
    print(f"[Vídeos] {arquivo.name} ({arquivo.stat().st_size // 1024} KB)\n{textos['legenda']}\n")
    ids_meta = publicar_e_avisar(arquivo, lambda: textos, f"{textos['legenda']}\n\n— links:\n{links}", chat)
    entrada = {"itemId": chave, "canal": "top5", "nome": "Top 5 da semana",
               "itens": [str(p["itemId"]) for _, p in itens],
               "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if ids_meta:
        entrada["meta"] = ids_meta  # ids no Instagram/Facebook: a coleta de métricas lê daqui
    log.append(entrada)
    LOG.write_text(json.dumps(log[-300:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "top5":
        main_top5()
    else:
        main()
