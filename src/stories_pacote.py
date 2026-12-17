"""
stories_pacote.py — Pacote diário de stories para postar À MÃO (com a figurinha de link).

Todo dia manda ao chat de alertas os 5 melhores stories prontos, um por mensagem:
  - o story: vídeo (trechos do vídeo oficial do anúncio, quando há) ou arte 1080x1920,
    com a frase do topo já escrita e o espaço de baixo livre para a figurinha;
  - o link de afiliado (com o sub-ID "stories", para medir a origem das vendas);
  - a frase do topo (para copiar, se quiser trocar);
  - o lembrete da figurinha "LINK DE COMPRA AQUI 👈".
Você abre o Instagram no celular, posta o story e cola o link na figurinha.

O story automático (stories.py, 1 por dia) continua; o pacote não repete o que ele postou
nem o que foi no pacote dos últimos 3 dias.

    python src/stories_pacote.py [quantidade]

Secrets: TELEGRAM_BOT_TOKEN e TELEGRAM_ALERT_CHAT_ID (como ALERT_CHAT_ID).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).parent.parent
LOG = RAIZ / "channels" / "stories_pacote_log.json"
LOG_AUTOMATICO = RAIZ / "channels" / "stories_log.json"
QUANTIDADE = 5
DIAS_SEM_REPETIR = 3
FIGURINHA = "LINK DE COMPRA AQUI 👈"


def _recentes(caminho: Path, dias: int) -> set:
    if not caminho.exists():
        return set()
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    saida = set()
    for x in json.loads(caminho.read_text(encoding="utf-8")):
        try:
            quando = datetime.fromisoformat(str(x.get("gerado_em")))
        except ValueError:
            continue
        if quando >= limite:
            saida.add(str(x.get("itemId")))
    return saida


def frase_topo(p: dict) -> str:
    """Frase curta do topo, sem preço: a chamada do redator (se curta) ou o 1º benefício."""
    import carrossel
    return carrossel.frase_curta(p)


def legenda_pacote(i: int, total: int, p: dict, frase: str, link: str, tipo: str) -> str:
    import narracao
    nome = narracao._nome_curto(p.get("_nome") or p.get("productName") or "", 8)
    return (f"📲 STORY {i}/{total} ({tipo})\n"
            f"🛍️ {nome}\n\n"
            f"✍️ Frase do topo: {frase}\n"
            f"🔗 Link: {link}\n\n"
            f"Figurinha: {FIGURINHA}")


def main():
    from publisher import _enviar
    from rastreio import link_com_origem
    from story_arte import gerar as arte_story
    from video_oferta import clipe_story
    from videos import candidatos, escolher

    n = int(sys.argv[1]) if len(sys.argv) > 1 else QUANTIDADE
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    evitar = _recentes(LOG, DIAS_SEM_REPETIR) | _recentes(LOG_AUTOMATICO, 1)
    escolhidos = escolher(candidatos(evitar), n)
    if not escolhidos:
        print("[Pacote] Nenhuma oferta nova para o pacote de stories")
        return
    pasta = Path(tempfile.mkdtemp(prefix="fafito-pacote-"))
    hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m")
    if chat:
        _enviar("sendMessage", chat, {"chat_id": chat, "text":
                f"📦 Pacote de stories de {hoje}: {len(escolhidos)} prontos pra postar à mão.\n"
                f"Em cada um: poste o story, adicione a figurinha de link \"{FIGURINHA}\" "
                "no espaço livre de baixo e cole o link da mensagem."})
    for i, (canal, p) in enumerate(escolhidos, start=1):
        frase = frase_topo(p)
        link = link_com_origem(p, "stories", canal)
        base = f"story-manual-{canal}-{str(p['itemId']).replace('/', '_')}"
        mp4 = pasta / f"{base}.mp4"
        tipo = "vídeo do anúncio" if p.get("video") and clipe_story(p, frase, str(mp4)) else "arte"
        texto = legenda_pacote(i, len(escolhidos), p, frase, link, tipo)
        print(f"[Pacote] {texto}\n")
        if chat:
            if tipo == "arte":
                jpg = arte_story(p, canal, frase=frase, manual=True)
                if not jpg:
                    continue
                _enviar("sendPhoto", chat, {"chat_id": chat, "caption": texto[:1024]},
                        arquivos={"photo": (f"{base}.jpg", jpg, "image/jpeg")})
            else:
                with open(mp4, "rb") as f:
                    _enviar("sendVideo", chat, {"chat_id": chat, "caption": texto[:1024], "supports_streaming": "true",
                                                "width": "1080", "height": "1920"},
                            arquivos={"video": (mp4.name, f.read(), "video/mp4")})
        log.append({"itemId": str(p["itemId"]), "canal": canal, "tipo": tipo, "frase": frase,
                    "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    LOG.write_text(json.dumps(log[-300:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
