"""
verificar_canais.py — Para onde cada canal está postando de verdade (só leitura).

Para cada canal: o chat do config.yml (título, @, se o bot é admin) e o @ público
do link_publico (mesmas informações). Mostra quando os dois são canais diferentes.
"""

import os
import time
from pathlib import Path

import requests
import yaml

TG = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}"
RAIZ = Path(__file__).parent.parent
PUBLICOS = {"geral": "@fafitoofertas"}  # o geral não tem link_publico no config


def _get(metodo: str, **params) -> dict:
    for _ in range(3):  # a conexão com o Telegram às vezes cai no meio
        try:
            return requests.get(f"{TG}/{metodo}", params=params, timeout=20).json()
        except requests.RequestException as e:
            erro = e
            time.sleep(3)
    return {"ok": False, "description": f"falha de rede: {erro}"}


def info(chat: str, bot_id: int) -> str:
    r = _get("getChat", chat_id=chat)
    if not r.get("ok"):
        return f"ERRO: {r.get('description')}"
    c = r["result"]
    m = _get("getChatMember", chat_id=chat, user_id=bot_id)
    status = m.get("result", {}).get("status", m.get("description"))
    pode = m.get("result", {}).get("can_post_messages")
    return (f"id={c['id']} título='{c.get('title')}' @={c.get('username') or '(privado)'} "
            f"bot={status}{' (pode postar)' if pode else ''}")


def main():
    bot_id = _get("getMe")["result"]["id"]
    for cfg_path in sorted(RAIZ.glob("channels/*/config.yml")):
        canal = cfg_path.parent.name
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        print(f"\n[{canal}]")
        print(f"  config : {info(str(cfg['telegram_channel']), bot_id)}")
        publico = PUBLICOS.get(canal) or cfg.get("link_publico") or ""
        if publico.startswith("@"):
            print(f"  público: {info(publico, bot_id)}")


if __name__ == "__main__":
    main()
