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


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2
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
        if chat:
            # legenda para copiar + o link da oferta (só para você conferir)
            cap = f"{texto}\n\n— oferta: {link_oferta(p)}"[:1024]
            with open(arquivo, "rb") as f:
                _enviar("sendVideo", chat,
                        {"chat_id": chat, "caption": cap, "supports_streaming": "true",
                         "width": "1080", "height": "1920"},
                        arquivos={"video": (arquivo.name, f.read(), "video/mp4")})
        log.append({"itemId": str(p["itemId"]), "canal": canal, "nome": p.get("productName", "")[:60],
                    "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    LOG.write_text(json.dumps(log[-300:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
