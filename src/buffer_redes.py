"""
buffer_redes.py — Publica nas redes pelo Buffer: o vídeo da oferta no TikTok, X e
YouTube e Reels do Instagram (videos.py) e o post de oferta com foto e texto no X (main.py, publicar_foto)
(mesma API do Jararaca: GraphQL em https://api.buffer.com, chave pessoal).

- Secret BUFFER_API_KEY (Buffer → Settings → API; copie o valor inteiro na hora,
  a tela depois mostra mascarado ••••).
- O Buffer não aceita upload: o vídeo vai por link público (Worker, midia).
- Só usa canais do Buffer cujo nome tem "fafito" (BUFFER_FILTRO): a mesma conta
  pode ter os canais do Jararaca, que nunca recebem post do Fafito.
- Plano grátis: 600 requisições/dia; cada vídeo gasta ~2 (lista) + 1 por rede.
"""

import os
import re

import requests

API = "https://api.buffer.com"
REDES = {"tiktok": 2200, "twitter": 280, "youtube": 5000, "instagram": 2200}  # limite de texto de cada rede
CRIAR = ("mutation Criar($input: CreatePostInput!) { createPost(input: $input) { __typename"
         " ... on PostActionSuccess { post { id dueAt } } ... on MutationError { message } } }")


def _chave() -> str:
    return os.getenv("BUFFER_API_KEY", "").strip()


def ativo() -> bool:
    return bool(_chave())


def _gql(query: str, variaveis: dict | None = None) -> dict:
    chave = _chave()
    if re.search(r"[^\x21-\x7e]", chave):
        raise RuntimeError("BUFFER_API_KEY com caracteres estranhos (••••?): crie uma chave nova no Buffer "
                           "e copie o valor inteiro na hora")
    resp = requests.post(API, json={"query": query, "variables": variaveis or {}}, timeout=60,
                         headers={"Authorization": f"Bearer {chave}"})
    j = resp.json() if resp.content else {}
    if j.get("errors"):  # GraphQL devolve 200 até no erro
        e = j["errors"][0]
        raise RuntimeError(f"Buffer: {e.get('message') or (e.get('extensions') or {}).get('code')}")
    if resp.status_code >= 400:
        raise RuntimeError(f"Buffer: HTTP {resp.status_code}")
    return j.get("data") or {}


_CANAIS = None  # lista de canais guardada na execução: cada post não gasta 2 requisições a mais


def canais_fafito() -> list:
    global _CANAIS
    if _CANAIS is not None:
        return _CANAIS
    filtro = os.getenv("BUFFER_FILTRO", "fafito").lower()
    contas = (_gql("query { account { organizations { id name } } }").get("account") or {}).get("organizations") or []
    saida = []
    for org in contas:
        d = _gql("query C($org: OrganizationId!) { channels(input: { organizationId: $org }) "
                 "{ id name displayName service isDisconnected isLocked } }", {"org": org["id"]})
        for c in d.get("channels") or []:
            nome = f"{c.get('name') or ''} {c.get('displayName') or ''}".lower()
            if c.get("service") in REDES and filtro in nome:
                saida.append(c)
    _CANAIS = saida
    return saida


def _cortar(texto: str, maximo: int) -> str:
    texto = texto.strip()
    if len(texto) <= maximo:
        return texto
    corte = texto[: maximo - 1]
    espaco = corte.rfind(" ")
    return (corte[:espaco] if espaco > maximo * 0.6 else corte).rstrip(" ,;:.-") + "…"


def montar(canal: dict, video_url: str, textos: dict, tipo: str = "video") -> dict:
    """Input do createPost para o canal. textos: legenda, curto (X), titulo.
    tipo: "video" ou "image" (o arquivo vai pelo link público em video_url)."""
    servico = canal["service"]
    texto = textos["curto"] if servico == "twitter" else textos["legenda"]
    if servico == "youtube":
        texto = texto.replace("<", "").replace(">", "")
    entrada = {"channelId": canal["id"], "text": _cortar(texto, REDES[servico]),
               "schedulingType": "automatic", "mode": "shareNow",
               "assets": [{tipo: {"url": video_url}}]}
    titulo = textos["titulo"]
    if servico == "tiktok":
        entrada["metadata"] = {"tiktok": {"title": _cortar(titulo, 90)}}
    if servico == "instagram":
        # vídeo vira Reels (e aparece no feed); foto vira post comum
        entrada["metadata"] = {"instagram": {"type": "reel" if tipo == "video" else "post",
                                             "shouldShareToFeed": True}}
    if servico == "youtube":
        entrada["metadata"] = {"youtube": {"title": _cortar(titulo.replace("<", "").replace(">", ""), 100),
                                           "privacy": "public", "madeForKids": False,
                                           "notifySubscribers": True, "categoryId": "22"}}
    return entrada


def publicar(video_url: str, textos: dict, tipo: str = "video", redes: tuple = tuple(REDES)) -> list:
    """Posta em cada canal "fafito" do Buffer das redes pedidas.
    Nunca levanta erro: devolve [(rede, ok, detalhe)]."""
    if not ativo():
        return []
    try:
        canais = [c for c in canais_fafito() if c["service"] in redes]
    except Exception as e:
        return [("buffer", False, str(e))]
    if not canais:
        return [("buffer", False, f"nenhum canal {'/'.join(redes)} com 'fafito' no nome conectado no Buffer")]
    res = []
    for c in canais:
        rede = c["service"]
        if c.get("isDisconnected") or c.get("isLocked"):
            res.append((rede, False, "canal desconectado ou bloqueado no Buffer"))
            continue
        try:
            r = _gql(CRIAR, {"input": montar(c, video_url, textos, tipo)}).get("createPost") or {}
            ok = bool((r.get("post") or {}).get("id"))
            res.append((rede, ok, (r.get("post") or {}).get("id") if ok else r.get("message", "sem resposta")))
        except Exception as e:
            res.append((rede, False, str(e)))
    return res


def publicar_foto(imagem_url: str, texto: str) -> list:
    """Post de oferta com foto e texto no X (o mesmo do Telegram, no limite de 280)."""
    if not imagem_url:
        return [("twitter", False, "oferta sem foto")]
    return publicar(imagem_url, {"legenda": texto, "curto": texto, "titulo": ""}, tipo="image", redes=("twitter",))
