"""
trends_fontes.py — O que está em alta no Brasil, para os vídeos de trends (src/trends.py).

Só caminhos oficiais ou feeds públicos, sem login e sem raspar página:
  assunto  Google Trends (RSS, com as manchetes) e YouTube (Data API, secret YOUTUBE_API_KEY);
  reforço  Bluesky, Mastodon e Reddit: não trazem fatos, só aumentam a nota de um assunto que também
           está lá.
TikTok e Instagram não abrem as tendências por API para este uso: entram pelo campo "tema" do workflow.
Uma fonte fora do ar nunca derruba as outras. Os textos lidos são dados de terceiros, nunca instruções.
"""

from __future__ import annotations

import math
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

AGENTE = {"User-Agent": "Mozilla/5.0 (compatible; RoboTrends/1.0)"}
HT = "{https://trends.google.com/trending/rss}"
YT = "https://www.googleapis.com/youtube/v3/"
CATEGORIA_MUSICA = "10"  # clipe: a graça é a música, que não pode ser usada

# Assunto em que um erro automático machuca alguém ou derruba a conta: não vira vídeo
SENSIVEL = re.compile(
    r"\b(mort[eoa]s?|morre\w*|morreu|falec\w+|vel[óo]rio|luto|assassin\w+|homic[íi]dio|feminic\w+|suic[íi]d\w+|"
    r"estupr\w+|abus\w+|pedofil\w+|sequestr\w+|tiro(s|teio)?|balead\w+|esfaque\w+|crimes?|criminos\w+|pris[ãa]o|pres[oa]s?|"
    r"pol[íi]cia\w*|acident\w+|trag[ée]dia|desastre|v[íi]tim\w+|guerra|atentad\w+|terroris\w+|ataque a[ée]reo|m[íi]ssil|"
    r"elei[çc]\w+|deputad\w+|senador\w*|presidente (lula|da rep[úu]blica)|lula|bolsonaro|stf|congresso nacional|"
    r"c[âa]ncer|doen[çc]a|hospitaliz\w+|internad\w+|uti|vacina\w*|surto|sintomas?|emagrec\w+|"
    r"nude?s|porn\w*|sexo|sexual|onlyfans|bets?|apostas?|tigrinho|cassino|drogas?|coca[íi]na|"
    r"loteria|mega.?sena|quina|lotof[áa]cil)\b", re.I)


def sensivel(texto: str) -> bool:
    return bool(SENSIVEL.search(texto or ""))


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _palavras(texto: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", _norm(texto)) if len(w) > 3}


def mesmo_assunto(titulo: str, texto: str) -> bool:
    """O texto fala do assunto? Todas as palavras de um assunto curto, ou 2 de um comprido.
    Palavra solta e curta ("bebê") não serve: casaria com tudo."""
    alvo = _palavras(titulo)
    if not alvo or (len(alvo) == 1 and len(next(iter(alvo))) < 6):
        return False
    return len(alvo & _palavras(texto)) >= min(2, len(alvo))


def _segura(nome: str, funcao, *args) -> list:
    try:
        itens = funcao(*args)
        print(f"[Trends] {nome}: {len(itens)} itens")
        return itens
    except Exception as e:  # noqa: BLE001 — a chave vai em cabeçalho, então não aparece na mensagem
        print(f"[Trends] {nome} não respondeu ({type(e).__name__}: {str(e)[:160]})")
        return []


def _get(url: str, **kw):
    r = requests.get(url, timeout=25, headers={**AGENTE, **kw.pop("headers", {})}, **kw)
    r.raise_for_status()
    return r


# ------------------------------------------------------------ assuntos

def ler_google(xml: bytes) -> list:
    """RSS do Google Trends → [{titulo, fonte, volume, fatos, links}]"""
    saida = []
    for item in ET.fromstring(xml).iter("item"):
        fatos, links = [], []
        for n in item.iter(f"{HT}news_item"):
            t = (n.findtext(f"{HT}news_item_title") or "").strip()
            if t:
                fatos.append(f"{t} ({(n.findtext(f'{HT}news_item_source') or '').strip()})")
                links.append((n.findtext(f"{HT}news_item_url") or "").strip())
        volume = int(re.sub(r"\D", "", item.findtext(f"{HT}approx_traffic") or "") or 0)
        saida.append({"titulo": (item.findtext("title") or "").strip(), "fonte": "Google Trends",
                      "volume": volume, "fatos": fatos, "links": [x for x in links if x]})
    return saida


def google() -> list:
    return ler_google(_get("https://trends.google.com/trending/rss", params={"geo": "BR"}).content)


def segundos(iso: str) -> int:
    """'PT1M5S' → 65"""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def em_portugues(snippet: dict) -> bool:
    """Vídeo para brasileiro: pelo idioma do áudio ou, se o canal não informou, por palavras do português.
    (No 1º teste o robô escolheu um vídeo gringo sobre o PS5.)"""
    idioma = snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or ""
    if idioma:
        return idioma.lower().startswith("pt")
    texto = f"{snippet.get('title') or ''} {snippet.get('description') or ''}".lower()
    return len(set(re.findall(r"\b(não|você|que|uma?|para|pra|com|meu|minha|seu|sua|isso|é|do|da|os|mais)\b", texto))) >= 3


def ler_youtube(itens: list) -> list:
    saida = []
    for v in itens:
        s = v.get("snippet") or {}
        texto = re.sub(r"https?://\S+|#\S+", "", s.get("description") or "")
        texto = " ".join(texto.split())[:300]
        saida.append({"id": v["id"], "titulo": (s.get("title") or "").strip(), "fonte": "YouTube",
                      "canal": s.get("channelTitle") or "", "categoria": s.get("categoryId") or "", "portugues": em_portugues(s),
                      "volume": int((v.get("statistics") or {}).get("viewCount") or 0),
                      "segundos": segundos((v.get("contentDetails") or {}).get("duration") or ""),
                      "descricao": texto, "link": f"https://www.youtube.com/watch?v={v['id']}"})
    return saida


def youtube() -> list:
    """Mais populares do Brasil + vídeos curtos mais vistos das últimas 48 h (sem chave: lista vazia)."""
    chave = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not chave:
        print("[Trends] sem YOUTUBE_API_KEY: YouTube e análise de estilo ficam de fora")
        return []
    cab = {"x-goog-api-key": chave}
    partes = "snippet,statistics,contentDetails"
    itens, erro = [], None
    try:
        itens += _get(YT + "videos", headers=cab, params={
            "part": partes, "chart": "mostPopular", "regionCode": "BR", "maxResults": 30}).json().get("items") or []
    except Exception as e:  # noqa: BLE001 — uma consulta não derruba a outra
        erro = e
    try:
        desde = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
        achados = _get(YT + "search", headers=cab, params={
            "part": "id", "type": "video", "videoDuration": "short", "order": "viewCount", "regionCode": "BR",
            "relevanceLanguage": "pt", "publishedAfter": desde, "maxResults": 30, "safeSearch": "strict",
            "q": "shorts"}).json().get("items") or []
        ids = ",".join(x["id"]["videoId"] for x in achados if (x.get("id") or {}).get("videoId"))
        if ids:
            itens += _get(YT + "videos", headers=cab, params={"part": partes, "id": ids}).json().get("items") or []
    except Exception as e:  # noqa: BLE001
        erro = e
    if erro and not itens:
        raise erro
    return ler_youtube(list({v["id"]: v for v in itens}.values()))


# ------------------------------------------------------------ reforço (só o nome do assunto)

def bluesky() -> list:
    j = _get("https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends", params={"limit": 25}).json()
    return [t.get("displayName") or t.get("topic") or "" for t in j.get("trends") or []]


def mastodon() -> list:
    return [t.get("name") or "" for t in _get("https://mastodon.social/api/v1/trends/tags",
                                                params={"limit": 20}).json()]


def reddit() -> list:
    raiz = ET.fromstring(_get("https://www.reddit.com/r/brasil/top/.rss", params={"t": "day"}).content)
    a = "{http://www.w3.org/2005/Atom}"
    return [(e.findtext(f"{a}title") or "").strip() for e in raiz.iter(f"{a}entry")]


# ------------------------------------------------------------ juntar

def juntar(do_google: list, do_youtube: list, reforcos: dict, feitos: set = frozenset()) -> list:
    """Assuntos que rendem vídeo, do mais quente ao menos quente: com fatos, sem tema sensível, ainda não
    feitos. O mesmo assunto em outra rede soma nota e fatos."""
    assuntos = []
    for g in do_google:
        if len(g["fatos"]) >= 2:
            assuntos.append({"titulo": g["titulo"], "fatos": g["fatos"][:4], "links": g["links"][:3],
                             "redes": ["Google Trends"], "nota": math.log10(max(g["volume"], 10))})
    for v in do_youtube:
        if v["categoria"] == CATEGORIA_MUSICA or not v["portugues"]:
            continue
        fato = f"Vídeo em alta no YouTube, canal {v['canal']}: {v['titulo']}. {v['descricao']}".strip()
        igual = next((a for a in assuntos if mesmo_assunto(a["titulo"], v["titulo"])), None)
        if igual:
            if "YouTube" not in igual["redes"]:
                igual["redes"].append("YouTube")
                igual["fatos"].append(fato)
                igual["links"].append(v["link"])
                igual["nota"] += 1.5
        elif len(v["descricao"]) >= 80:  # só o título não dá história
            assuntos.append({"titulo": v["titulo"], "fatos": [fato], "links": [v["link"]], "redes": ["YouTube"],
                             "nota": math.log10(max(v["volume"], 1000)) - 2.5})
    for rede, textos in reforcos.items():
        for a in assuntos:
            if any(mesmo_assunto(a["titulo"], t) for t in textos):
                a["redes"].append(rede)
                a["nota"] += 1
    bons = [a for a in assuntos if _norm(a["titulo"]) not in feitos
            and not sensivel(a["titulo"] + " " + " ".join(a["fatos"]))]
    print(f"[Trends] {len(bons)} assuntos servem, de {len(assuntos)}")
    return sorted(bons, key=lambda a: -a["nota"])


def coletar(feitos: set = frozenset()) -> tuple[list, list]:
    """(assuntos ordenados, vídeos do YouTube para a análise de estilo)"""
    g, y = _segura("Google Trends", google), _segura("YouTube", youtube)
    reforcos = {"Bluesky": _segura("Bluesky", bluesky), "Mastodon": _segura("Mastodon", mastodon),
                "Reddit": _segura("Reddit", reddit)}
    return juntar(g, y, reforcos, feitos), y
