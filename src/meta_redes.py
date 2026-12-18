"""
meta_redes.py — Publica o vídeo da oferta como Reel no Instagram e na Página do Facebook do Fafito,
direto pela API oficial da Meta (o mesmo caminho do Sabia, Giro 60, VARzeiro e E Você?).

Por que fora do Buffer: o plano grátis do Buffer tem só 3 canais (TikTok, X e YouTube). Instagram e
Facebook vão por aqui e não gastam vaga no Buffer.

- Secret META_TOKEN: o token da Página "Fafito Ofertas" (começa com EAA e não vence), o mesmo que a
  coleta de seguidores já usa. Também aceita token de usuário: aí acha sozinho a Página com "fafito" no nome.
- Para PUBLICAR, o token precisa das permissões instagram_content_publish (Instagram) e
  pages_manage_posts (Facebook). Sem elas a Meta recusa e o erro aparece no aviso do Telegram;
  TikTok/X/YouTube seguem normalmente.
- PUBLICAR_META=nao desliga só Instagram/Facebook (sem mexer no Buffer).
- Nunca levanta erro: devolve [(rede, ok, detalhe)] como o buffer_redes.py, e os ids em `ids`.
"""

import os
import time
from pathlib import Path

import requests

VERSAO = "v23.0"
HOST = f"https://graph.facebook.com/{VERSAO}"
FILTRO = "fafito"
LEGENDA_MAX = 2200  # limite do Instagram (o Facebook aceita mais; usamos o mesmo texto nos dois)


def _token() -> str:
    return os.getenv("META_TOKEN", "").strip()


def ativo() -> bool:
    return bool(_token()) and os.getenv("PUBLICAR_META", "sim").lower() != "nao"


def _limpar(texto) -> str:
    """Tira o token de qualquer mensagem antes de ir para log ou Telegram."""
    t = str(texto)
    tk = _token()
    return t.replace(tk, "***") if tk else t


def api(caminho: str, params: dict | None = None, metodo: str = "GET", token: str | None = None) -> dict:
    """Chamada à API Graph. Erro da Meta vira RuntimeError em português (190 = token vencido)."""
    dados = dict(params or {}, access_token=token or _token())
    if metodo == "POST":
        r = requests.post(HOST + caminho, data=dados, timeout=60)
    else:
        r = requests.get(HOST + caminho, params=dados, timeout=60)
    j = r.json() if r.content else {}
    if r.status_code >= 400 or j.get("error"):
        e = j.get("error") or {}
        msg = f"Meta: {e.get('message') or 'HTTP ' + str(r.status_code)}"
        if e.get("code"):
            msg += f" (código {e['code']})"
        if e.get("code") == 190:
            msg += " → o META_TOKEN venceu ou foi revogado"
        if e.get("code") in (10, 200):
            msg += " → falta permissão de publicar no token (instagram_content_publish / pages_manage_posts)"
        raise RuntimeError(_limpar(msg))
    return j


def escolher_pagina(eu: dict, paginas: list) -> dict | None:
    """Regra pura (testável): a Página do Fafito e o Instagram ligado a ela.
    eu = resposta de /me; paginas = /me/accounts (só existe com token de usuário)."""
    candidatas = [eu] if eu.get("instagram_business_account") else []
    candidatas += [p for p in paginas or [] if FILTRO in str(p.get("name", "")).lower()]
    for p in candidatas:
        ig = p.get("instagram_business_account") or {}
        if ig.get("id"):
            return {"pagina": str(p["id"]), "ig": str(ig["id"]), "usuario_ig": ig.get("username", ""),
                    "token": p.get("access_token") or ""}
    return None


_memoria: dict | None = None


def contas() -> dict:
    """{ pagina, ig, usuario_ig, token } — token de Página (o que publica nas duas redes)."""
    global _memoria
    if _memoria:
        return _memoria
    campos = "id,name,instagram_business_account{id,username}"
    eu = api("/me", {"fields": campos})
    paginas = []
    if not eu.get("instagram_business_account"):
        # token de usuário: procura a Página "fafito" entre as que ele administra
        paginas = api("/me/accounts", {"fields": campos + ",access_token", "limit": 100}).get("data") or []
    achada = escolher_pagina(eu, paginas)
    if not achada:
        raise RuntimeError("o META_TOKEN não enxerga uma Página do Fafito com Instagram ligado")
    achada["token"] = achada["token"] or _token()
    _memoria = achada
    return achada


def _enviar_arquivo(url: str, arquivo: Path, token: str) -> None:
    """Manda o MP4 inteiro para o endereço de upload da Meta (rupload.facebook.com)."""
    dados = arquivo.read_bytes()
    r = requests.post(url, data=dados, timeout=300, headers={
        "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(dados)),
        "Content-Type": "application/octet-stream"})
    j = r.json() if r.content else {}
    if r.status_code >= 400 or j.get("error"):
        e = j.get("error") or (j.get("debug_info") or {})
        raise RuntimeError(_limpar(f"Meta (envio do vídeo): {e.get('message') or 'HTTP ' + str(r.status_code)}"))


def publicar_instagram(arquivo: Path, video_url: str, legenda: str, espera: float = 5.0) -> str:
    """Reel no Instagram. Devolve o id da mídia publicada."""
    c = contas()
    tk = c["token"]
    base = {"media_type": "REELS", "caption": legenda, "share_to_feed": "true"}
    cont = None
    if video_url:
        # o Instagram baixa o vídeo do link público (o mesmo que o Buffer usa)
        try:
            cont = api(f"/{c['ig']}/media", dict(base, video_url=video_url), "POST", tk)
        except RuntimeError as e:
            print(f"[Meta] Instagram pelo link falhou ({e}); tentando enviar o arquivo")
    if not cont:
        cont = api(f"/{c['ig']}/media", dict(base, upload_type="resumable"), "POST", tk)
        _enviar_arquivo(cont.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{VERSAO}/{cont['id']}",
                        arquivo, tk)
    # a Meta processa o vídeo: 1 a 3 minutos
    for i in range(60):
        s = api(f"/{cont['id']}", {"fields": "status_code,status"}, "GET", tk)
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"o Instagram recusou o vídeo: {s.get('status') or s.get('status_code')}")
        time.sleep(espera)
    else:
        raise RuntimeError("o Instagram não terminou de processar o vídeo em 5 minutos")
    return str(api(f"/{c['ig']}/media_publish", {"creation_id": cont["id"]}, "POST", tk)["id"])


def publicar_facebook(arquivo: Path, legenda: str) -> str:
    """Reel na Página do Facebook. Devolve o id do vídeo."""
    c = contas()
    tk = c["token"]
    inicio = api(f"/{c['pagina']}/video_reels", {"upload_phase": "start"}, "POST", tk)
    _enviar_arquivo(inicio.get("upload_url") or f"https://rupload.facebook.com/video-upload/{VERSAO}/{inicio['video_id']}",
                    arquivo, tk)
    api(f"/{c['pagina']}/video_reels", {"upload_phase": "finish", "video_id": inicio["video_id"],
                                       "video_state": "PUBLISHED", "description": legenda}, "POST", tk)
    return str(inicio["video_id"])


def publicar_story_instagram(imagem_url: str, espera: float = 3.0) -> str:
    """Story de imagem no Instagram (a Meta baixa o JPG do link público). Devolve o id."""
    c = contas()
    tk = c["token"]
    cont = api(f"/{c['ig']}/media", {"media_type": "STORIES", "image_url": imagem_url}, "POST", tk)
    for _ in range(20):
        s = api(f"/{cont['id']}", {"fields": "status_code"}, "GET", tk)
        if s.get("status_code") in (None, "FINISHED"):
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError("o Instagram recusou a imagem do story")
        time.sleep(espera)
    return str(api(f"/{c['ig']}/media_publish", {"creation_id": cont["id"]}, "POST", tk)["id"])


def publicar_story_facebook(imagem_url: str) -> str:
    """Story de foto na Página: sobe a foto sem publicar e publica como story. Devolve o id."""
    c = contas()
    tk = c["token"]
    foto = api(f"/{c['pagina']}/photos", {"url": imagem_url, "published": "false"}, "POST", tk)
    r = api(f"/{c['pagina']}/photo_stories", {"photo_id": foto["id"]}, "POST", tk)
    return str(r.get("post_id") or foto["id"])


def publicar_story(imagem_url: str) -> tuple[list, dict]:
    """Story no Instagram e no Facebook. Nunca levanta erro: ([(rede, ok, detalhe)], { rede: id })."""
    if not ativo() or not imagem_url:
        return [], {}
    res, ids = [], {}
    for rede, fazer in (("instagram", lambda: publicar_story_instagram(imagem_url)),
                        ("facebook", lambda: publicar_story_facebook(imagem_url))):
        try:
            ids[rede] = fazer()
            res.append((rede, True, ids[rede]))
        except Exception as e:  # noqa: BLE001
            res.append((rede, False, _limpar(e)[:300]))
    return res, ids


def _esperar_container(id_: str, tk: str, espera: float, vezes: int = 30) -> None:
    for _ in range(vezes):
        s = api(f"/{id_}", {"fields": "status_code"}, "GET", tk)
        if s.get("status_code") in (None, "FINISHED"):
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError("o Instagram recusou uma imagem do carrossel")
        time.sleep(espera)
    raise RuntimeError("o Instagram não terminou de processar o carrossel")


def publicar_carrossel(imagens_url: list, legenda: str, espera: float = 3.0) -> str:
    """Carrossel de imagens (2 a 10, 4:5) no Instagram: um container por imagem
    (is_carousel_item), o container CAROUSEL com os filhos e a legenda, e o publish. Devolve o id."""
    if not 2 <= len(imagens_url) <= 10:
        raise RuntimeError(f"carrossel precisa de 2 a 10 imagens (veio {len(imagens_url)})")
    c = contas()
    tk = c["token"]
    filhos = []
    for url in imagens_url:
        f = api(f"/{c['ig']}/media", {"image_url": url, "is_carousel_item": "true"}, "POST", tk)
        _esperar_container(f["id"], tk, espera)
        filhos.append(f["id"])
    cont = api(f"/{c['ig']}/media", {"media_type": "CAROUSEL", "children": ",".join(filhos),
                                     "caption": cortar(legenda)}, "POST", tk)
    _esperar_container(cont["id"], tk, espera)
    return str(api(f"/{c['ig']}/media_publish", {"creation_id": cont["id"]}, "POST", tk)["id"])


def cortar(texto: str, maximo: int = LEGENDA_MAX) -> str:
    texto = str(texto or "").strip()
    return texto if len(texto) <= maximo else texto[: maximo - 1].rstrip() + "…"


def publicar(arquivo: Path, video_url: str, textos: dict) -> tuple[list, dict]:
    """Instagram e Facebook. Nunca levanta erro: ([(rede, ok, detalhe)], { rede: id })."""
    if not ativo():
        return [], {}
    # legenda_meta: a do "Comenta QUERO" (legendas.py); legenda: a das outras redes
    legenda = cortar(textos.get("legenda_meta") or textos.get("legenda", ""))
    res, ids = [], {}
    for rede, fazer in (("instagram", lambda: publicar_instagram(arquivo, video_url, legenda)),
                        ("facebook", lambda: publicar_facebook(arquivo, legenda))):
        try:
            ids[rede] = fazer()
            res.append((rede, True, ids[rede]))
        except Exception as e:  # noqa: BLE001
            res.append((rede, False, _limpar(e)[:300]))
    return res, ids
