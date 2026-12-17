"""
stories.py — Story "OFERTA DO DIA" (imagem 1080x1920) no Instagram e no Facebook: 1 por dia.

Escolhe como o videos.py (melhor nota das últimas horas, 1 por canal), mas pula o que já
virou story. Gera a arte (story_arte.py), guarda o JPG no Worker (link público de 7 dias,
que a Meta baixa) e publica pela Meta. A arte e o resultado vão para o chat de alertas.
O link fica na bio (página do Worker, bio.py): a API não põe figurinha de link no story.

    python src/stories.py        # 1 story (oferta do dia)
    python src/stories.py 2

Secrets: META_TOKEN (publicar), BUSCA_BOT_TOKEN (link público), TELEGRAM_BOT_TOKEN e
TELEGRAM_ALERT_CHAT_ID (como ALERT_CHAT_ID). PUBLICAR_REDES=nao só gera e manda no alerta.
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

import meta_redes
import story_arte
import vip
from publisher import _enviar, link_oferta
from videos import candidatos, escolher

RAIZ = Path(__file__).parent.parent
LOG = RAIZ / "channels" / "stories_log.json"


def subir_imagem(nome: str, dados: bytes) -> str:
    """Guarda o JPG no Worker (7 dias) e devolve o link público; "" se não der."""
    w = vip.worker()
    if not w:
        print("[Stories] Sem BUSCA_BOT_TOKEN/webhook: sem link público para a Meta")
        return ""
    nome = re.sub(r"[^a-z0-9._-]", "-", nome.lower())
    resp = requests.put(f"{w[0]}/midia/{nome}", data=dados, timeout=60,
                        headers={"X-Fafito-Secret": w[1], "Content-Type": "image/jpeg"})
    if resp.status_code >= 400:
        print(f"[Stories] Worker recusou a imagem ({resp.status_code}): {resp.text[:200]}")
        return ""
    return resp.json().get("url", "")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    publicar = os.getenv("PUBLICAR_REDES", "sim").lower() != "nao" and meta_redes.ativo()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    feitos = {str(x.get("itemId")) for x in log}
    escolhidos = escolher(candidatos(feitos), n)
    if not escolhidos:
        print("[Stories] Nenhuma oferta nova para virar story")
        return
    for canal, p in escolhidos:
        jpg = story_arte.gerar(p, canal)
        if not jpg:
            continue
        nome = f"story-{canal}-{str(p['itemId']).replace('/', '_')}.jpg"
        resultado, ids = "", {}
        if publicar:
            url = subir_imagem(nome, jpg)
            res, ids = meta_redes.publicar_story(url) if url else ([("meta", False, "sem link público")], {})
            resultado = "\n".join(f"{'✅' if ok else '❌'} story {rede}: {'publicado' if ok else det}"
                                  for rede, ok, det in res)
            print(f"[Stories] {nome}\n{resultado}")
        if chat:
            cap = (f"{resultado}\n\n" if resultado else "") + f"{p.get('_chamada') or ''}\n{p.get('productName', '')[:200]}\n— oferta: {link_oferta(p)}"
            _enviar("sendPhoto", chat, {"chat_id": chat, "caption": cap[:1024]},
                    arquivos={"photo": (nome, jpg, "image/jpeg")})
        entrada = {"itemId": str(p["itemId"]), "canal": canal, "nome": p.get("productName", "")[:60],
                   "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if ids:
            entrada["meta"] = ids
        log.append(entrada)
    LOG.write_text(json.dumps(log[-300:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
