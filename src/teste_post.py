"""
teste_post.py — Teste real do formato dos posts, sem tocar nos canais.

Pega a última oferta já postada de alguns canais (dados salvos no histórico),
gera a chamada/sinopse com o Gemini (redator.py) e posta com foto e botão no
chat de TESTE (variável TESTE_CHAT_ID: o chat de alertas). Não salva histórico.

    python src/teste_post.py casa livros tech
"""

import json
import os
import sys
from pathlib import Path

import redator
from publisher import postar, postar_oferta, imagem_oferta

RAIZ = Path(__file__).parent.parent


def ultima_oferta(canal: str) -> dict | None:
    log = json.loads((RAIZ / f"channels/{canal}/posts_log.json").read_text(encoding="utf-8"))
    for entry in reversed(log):
        p = entry.get("produto_data")
        if p and p.get("productName") and (p.get("offerLink") or p.get("productLink")):
            if canal == "livros" and "livro" not in p["productName"].lower():
                continue  # o histórico antigo tem papelaria; o teste quer um livro (sinopse)
            return dict(p, _canal=canal)
    return None


def main():
    chat = os.getenv("TESTE_CHAT_ID", "").strip()
    if not chat:
        sys.exit("TESTE_CHAT_ID vazio (secret TELEGRAM_ALERT_CHAT_ID não configurado)")
    canais = sys.argv[1:] or ["casa", "livros"]
    postar(chat, "🧪 *Teste do novo formato de post* \\(não é oferta publicada nos canais\\)")
    falhas = 0
    for canal in canais:
        p = ultima_oferta(canal)
        if not p:
            print(f"[{canal}] sem oferta no histórico")
            continue
        for chave in ("_chamada", "_sinopse"):
            p.pop(chave, None)
        texto_ia = redator.escrever(p, canal)
        if texto_ia.get("chamada"):
            p["_chamada"] = texto_ia["chamada"]
        if texto_ia.get("sinopse"):
            p["_sinopse"] = texto_ia["sinopse"]
        print(f"[{canal}] {p['productName'][:60]}\n  foto: {imagem_oferta(p) or '(sem foto)'}"
              f"\n  chamada: {p.get('_chamada', '(nenhuma)')}\n  sinopse: {p.get('_sinopse', '(nenhuma)')}")
        try:
            r = postar_oferta(chat, p)
            tipo = "foto" if (r.get("result") or {}).get("photo") else "texto"
            print(f"  postado como {tipo}")
        except Exception as e:
            falhas += 1
            print(f"  ERRO: {e}")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
