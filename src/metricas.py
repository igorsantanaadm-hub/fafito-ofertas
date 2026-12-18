"""
metricas.py — Coleta diária de números do Fafito Ofertas. SÓ LÊ: não posta nada.

Uso (no GitHub Actions, onde as chaves existem):
  python src/metricas.py          → coleta tudo e acrescenta linhas nos arquivos abaixo

Grava três arquivos (uma linha JSON por leitura; o arquivo só cresce):
  dados/metricas.jsonl    vídeos publicados pelo Buffer (TikTok, X, YouTube), mesmo formato do Giro 60:
                          { data, id, rede, titulo, horas_no_ar, numeros: { visualizacoes, curtidas,
                            comentarios, compartilhamentos, alcance }, bruto }   ou  { ..., erro }
  dados/seguidores.jsonl  seguidores por rede e por dia, no formato de todos os robôs: { data, dia, rede, n }
                          (telegram = soma dos 10 canais, com o número de cada um em "canais")  ou  { ..., erro }
  dados/afiliados.jsonl   pedidos e comissão dos últimos 30 dias, por loja:
                          { data, loja, de, ate, pedidos, vendas, comissao, por_status }   ou  { ..., erro }

Fontes (cada uma é independente: se uma falha, as outras seguem e a falha vira linha com "erro"):
  - Telegram (TELEGRAM_BOT_TOKEN): membros de cada canal (getChatMemberCount). A Bot API NÃO dá
    visualizações por mensagem.
  - Buffer (BUFFER_API_KEY): números de cada post enviado nos canais com "fafito" no nome.
    O Buffer atualiza os números por 30 dias (X: 20, YouTube: 90) e leva ~24 h para mostrar o 1º número.
  - YouTube (YOUTUBE_API_KEY, opcional): inscritos do canal. Sem a chave, pula sem erro.
  - Instagram (opcional): seguidores pela API da Meta, com IG_TOKEN + IG_USER_ID (como no Jararaca) ou com
    META_TOKEN (acha a conta "fafito" sozinho). Sem nenhum dos dois, pula sem erro.
  - Lomadee (LOMADEE_SOURCE_ID ou LOMADEE_API_KEY): GET /affiliate/orders (precisa da permissão orders:read).
  - Shopee (SHOPEE_APP_ID/SECRET): consulta conversionReport da API de afiliados.
  - AliExpress (ALIEXPRESS_APP_KEY/SECRET): método aliexpress.affiliate.order.list.
  Amazon e Mercado Livre não têm relatório de vendas por API para afiliado: só no painel de cada um.

Segurança: nenhuma chave é impressa. Toda mensagem de erro passa por _limpar(), que apaga as chaves
(o requests põe a URL inteira no erro, e a URL do Telegram leva o token).
"""

import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
ARQ_METRICAS = DADOS / "metricas.jsonl"
ARQ_SEGUIDORES = DADOS / "seguidores.jsonl"
ARQ_AFILIADOS = DADOS / "afiliados.jsonl"

BUFFER_API = "https://api.buffer.com"
DIAS_VIDEOS = 30          # o Buffer só atualiza os números por ~30 dias; depois disso não vale perguntar
DIAS_AFILIADOS = 30       # janela do relatório de pedidos
MAX_PAGINAS_BUFFER = 20   # trava de segurança: 20 páginas × 50 posts (o plano grátis permite 600 consultas/dia)
REDE = {"tiktok": "tiktok", "twitter": "x", "youtube": "youtube"}  # nome do Buffer → nome no arquivo

# Nomes de segredos que nunca podem aparecer em log ou arquivo
SEGREDOS = ["TELEGRAM_BOT_TOKEN", "BUFFER_API_KEY", "YOUTUBE_API_KEY", "LOMADEE_SOURCE_ID", "LOMADEE_API_KEY",
            "SHOPEE_APP_ID", "SHOPEE_APP_SECRET", "ALIEXPRESS_APP_KEY", "ALIEXPRESS_APP_SECRET",
            "ALIEXPRESS_TRACKING_ID", "TELEGRAM_ALERT_CHAT_ID", "META_TOKEN", "IG_TOKEN"]


# ================================================================== regras puras (testáveis sem internet)

def _limpar(texto, segredos=None) -> str:
    """Apaga qualquer chave que tenha vazado para a mensagem de erro e corta o tamanho."""
    texto = str(texto)
    valores = segredos if segredos is not None else [os.getenv(n, "") for n in SEGREDOS]
    for v in valores:
        v = (v or "").strip()
        if len(v) >= 4:
            texto = texto.replace(v, "•••")
    texto = re.sub(r"/bot[^/\s]+/", "/bot•••/", texto)  # token do Telegram dentro de URL
    return texto[:300]


def _num(valor):
    """Número ou None (texto "12,5" vira 12.5)."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return float(str(valor).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _inteiro_se_der(x):
    return int(x) if x is not None and float(x).is_integer() else x


# Cada rede chama o mesmo número de um jeito. Aqui vira o nome em português (o primeiro que existir).
SINONIMOS = {
    "visualizacoes": ["views", "videoViews", "video views", "plays", "impressions"],
    "alcance": ["reach", "viewers", "uniqueViewers"],
    "curtidas": ["likes", "reactions", "favorites"],
    "comentarios": ["comments", "replies"],
    "compartilhamentos": ["shares", "reposts", "retweets"],
    "salvamentos": ["saves", "saved"],
    "seguidores_ganhos": ["follows"],
}


def ler_metricas_buffer(lista) -> dict:
    """Lista de métricas do Buffer ([{type, name, value}]) → { tipo: valor }."""
    bruto = {}
    for m in lista or []:
        if not isinstance(m, dict):
            continue
        nome = m.get("type") or m.get("name")
        valor = _num(m.get("value"))
        if nome and valor is not None:
            bruto[str(nome)] = _inteiro_se_der(valor)
    return bruto


def normalizar(bruto: dict) -> dict:
    """{ views: 10, likes: 2 } → { visualizacoes: 10, curtidas: 2 }."""
    minusculas = {str(k).lower(): v for k, v in (bruto or {}).items()}
    numeros = {}
    for nosso, nomes in SINONIMOS.items():
        for nome in nomes:
            v = _num(minusculas.get(nome.lower()))
            if v is not None:
                numeros[nosso] = _inteiro_se_der(v)
                break
    return numeros


def _reais_br(v) -> str:
    """12.5 → 'R$ 12,50' (padrão brasileiro)."""
    try:
        from identidade import reais
        return reais(float(v or 0))
    except Exception:  # noqa: BLE001 — sem Pillow (identidade usa), cai no formato simples
        return f"R$ {float(v or 0):.2f}".replace(".", ",")


def titulo_do_texto(texto: str) -> str:
    """Primeira linha com letras do texto do post, sem emoji no começo, até 90 caracteres."""
    for linha in str(texto or "").splitlines():
        limpa = re.sub(r"^[^\wÀ-ÿ]+", "", linha).strip()
        if limpa:
            return limpa[:90]
    return ""


def horas_no_ar(quando: str, agora: datetime) -> int | None:
    try:
        t = datetime.fromisoformat(str(quando).replace("Z", "+00:00"))
    except ValueError:
        return None
    return round((agora - t).total_seconds() / 3600)


def linha_video(post: dict, canal: dict, agora: datetime) -> dict:
    """Post do Buffer (com métricas) → linha do metricas.jsonl."""
    quando = post.get("sentAt") or post.get("dueAt")
    linha = {"data": agora.isoformat(), "id": str(post.get("id")),
             "rede": REDE.get(canal.get("service"), canal.get("service")),
             "titulo": titulo_do_texto(post.get("text")), "horas_no_ar": horas_no_ar(quando, agora)}
    bruto = ler_metricas_buffer(post.get("metrics"))
    if not bruto:
        linha["erro"] = "o Buffer ainda não tem números deste post (leva ~24 h depois de publicar)"
    else:
        linha["numeros"] = normalizar(bruto)
        linha["bruto"] = bruto
    return linha


def recente(quando: str, agora: datetime, dias: int) -> bool:
    h = horas_no_ar(quando, agora)
    return h is not None and 0 <= h <= dias * 24


def resumo_pedidos(pedidos: list, loja: str, de: str, ate: str, agora: datetime) -> dict:
    """Pedidos já normalizados [{id, status, valor, comissao, origem}] → uma linha do afiliados.jsonl.
    Um pedido com vários itens pode vir repetido: conta o id uma vez e soma os valores.
    "por_origem": pedidos e comissão por sub-ID do clique (rastreio.py: tg-pet, bio-casa...);
    sem sub-ID conta como "sem-origem" (link antigo ou pedido de antes do rastreio)."""
    ids, por_status, vendas, comissao, por_origem = set(), {}, 0.0, 0.0, {}
    for p in pedidos:
        origem = str(p.get("origem") or "").strip() or "sem-origem"
        o = por_origem.setdefault(origem, {"pedidos": 0, "comissao": 0.0})
        if p.get("id") not in ids:
            ids.add(p.get("id"))
            st = str(p.get("status") or "?").lower()
            por_status[st] = por_status.get(st, 0) + 1
            o["pedidos"] += 1
        vendas += _num(p.get("valor")) or 0
        comissao += _num(p.get("comissao")) or 0
        o["comissao"] = round(o["comissao"] + (_num(p.get("comissao")) or 0), 2)
    linha = {"data": agora.isoformat(), "loja": loja, "de": de, "ate": ate, "pedidos": len(ids),
             "vendas": round(vendas, 2), "comissao": round(comissao, 2), "por_status": por_status}
    if por_origem:
        linha["por_origem"] = dict(sorted(por_origem.items(), key=lambda x: -x[1]["comissao"]))
    return linha


def pedidos_lomadee(itens: list) -> list:
    return [{"id": i.get("orderId") or i.get("id"), "status": i.get("commissionStatus") or i.get("status"),
             "valor": i.get("value"), "comissao": i.get("commission"), "origem": i.get("mdasc")}
            for i in itens or []]


def pedidos_shopee(nodes: list) -> list:
    """Cada conversão da Shopee tem uma comissão total e um ou mais pedidos."""
    saida = []
    for n in nodes or []:
        pedidos = n.get("orders") or [{}]
        for k, o in enumerate(pedidos):
            valor = sum(_num(it.get("actualAmount")) or 0 for it in (o.get("items") or []))
            saida.append({"id": o.get("orderId") or f"{n.get('conversionId')}-{k}", "status": o.get("orderStatus"),
                          "valor": valor, "comissao": n.get("totalCommission") if k == 0 else 0})
    return saida


def pedidos_aliexpress(resultado: dict) -> list:
    lista = ((resultado or {}).get("orders") or {}).get("order") or []
    lista = lista if isinstance(lista, list) else [lista]
    return [{"id": o.get("order_id") or o.get("sub_order_id"), "status": o.get("order_status"),
             "valor": o.get("paid_amount"),
             "comissao": o.get("estimated_paid_commission") or o.get("estimated_finished_commission"),
             "origem": o.get("tracking_id")}
            for o in lista]


def canais_telegram(raiz: Path = RAIZ) -> list:
    """[(pasta do canal, id do canal no Telegram)] a partir de channels/*/config.yml."""
    saida = []
    for arq in sorted(glob.glob(str(raiz / "channels" / "*" / "config.yml"))):
        with open(arq, encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        if cfg.get("telegram_channel"):
            saida.append((Path(arq).parent.name, str(cfg["telegram_channel"])))
    return saida


def acrescentar(arquivo: Path, linhas: list):
    if not linhas:
        return
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with open(arquivo, "a", encoding="utf-8") as f:
        for l in linhas:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")


# ================================================================== coleta (internet)

def _buffer(query: str, variaveis: dict | None = None) -> dict:
    chave = os.getenv("BUFFER_API_KEY", "").strip()
    r = requests.post(BUFFER_API, json={"query": query, "variables": variaveis or {}}, timeout=60,
                      headers={"Authorization": f"Bearer {chave}", "User-Agent": "FafitoOfertas-metricas"})
    if r.status_code in (401, 403):
        raise RuntimeError(f"Buffer recusou a chave (HTTP {r.status_code}): confira o segredo BUFFER_API_KEY")
    if r.status_code == 429:
        raise RuntimeError("Buffer: limite de consultas do plano grátis atingido (tenta de novo amanhã)")
    j = r.json() if r.content else {}
    if j.get("errors"):
        raise RuntimeError("Buffer: " + " · ".join(str(e.get("message")) for e in j["errors"]))
    if r.status_code >= 400:
        raise RuntimeError(f"Buffer: HTTP {r.status_code}")
    return j.get("data") or {}


def canais_buffer() -> list:
    """Canais do Buffer com "fafito" no nome (TikTok, X, YouTube), com a organização de cada um."""
    filtro = os.getenv("BUFFER_FILTRO", "fafito").lower()
    orgs = ((_buffer("query { account { organizations { id } } }").get("account") or {}).get("organizations")) or []
    saida = []
    for org in orgs:
        d = _buffer("query C($org: OrganizationId!) { channels(input: { organizationId: $org }) "
                    "{ id name displayName service serviceId } }", {"org": org["id"]})
        for c in d.get("channels") or []:
            nome = f"{c.get('name') or ''} {c.get('displayName') or ''}".lower()
            if c.get("service") in REDE and filtro in nome:
                saida.append(dict(c, organizationId=org["id"]))
    return saida


# Os valores vão escritos direto na consulta (json.dumps) para não depender do nome exato dos tipos do Buffer.
POSTS = """query { posts(first: 50%s, input: { organizationId: %s, filter: { status: [sent], channelIds: %s }%s }) {
    edges { node { id text dueAt sentAt channelId metrics { type name value unit } } }
    pageInfo { hasNextPage endCursor } } }"""
ORDEM = ", sort: [{ field: dueAt, direction: desc }]"


def consulta_posts(org: str, canais: list, depois: str | None, com_ordem: bool) -> str:
    return POSTS % (f", after: {json.dumps(depois)}" if depois else "", json.dumps(org), json.dumps(canais),
                    ORDEM if com_ordem else "")


def posts_enviados(org: str, canais: list, agora: datetime) -> list:
    """Posts enviados nos últimos DIAS_VIDEOS dias. Pede do mais novo ao mais velho e para quando passa
    da janela; se o Buffer não aceitar a ordenação, lê sem ordem até a trava de páginas."""
    try:
        return _paginar(org, canais, agora, com_ordem=True)
    except RuntimeError as e:
        print("Buffer não aceitou a ordenação (" + _limpar(e)[:120] + "); lendo sem ordem")
        return _paginar(org, canais, agora, com_ordem=False)


def _paginar(org: str, canais: list, agora: datetime, com_ordem: bool) -> list:
    todos, depois = [], None
    for _ in range(MAX_PAGINAS_BUFFER):
        pagina = _buffer(consulta_posts(org, canais, depois, com_ordem)).get("posts") or {}
        nos = [e["node"] for e in pagina.get("edges") or [] if e.get("node")]
        todos += nos
        info = pagina.get("pageInfo") or {}
        velho = bool(nos) and not recente(nos[-1].get("sentAt") or nos[-1].get("dueAt"), agora, DIAS_VIDEOS)
        if not info.get("hasNextPage") or (com_ordem and velho):
            break
        depois = info.get("endCursor")
    return [p for p in todos if recente(p.get("sentAt") or p.get("dueAt"), agora, DIAS_VIDEOS)]


def coletar_videos(agora: datetime, canais: list) -> list:
    if not os.getenv("BUFFER_API_KEY"):
        print("Buffer: sem BUFFER_API_KEY, pulando os vídeos")
        return []
    por_id = {c["id"]: c for c in canais}
    linhas = []
    for org in sorted({c["organizationId"] for c in canais}):
        ids = [c["id"] for c in canais if c["organizationId"] == org]
        for p in posts_enviados(org, ids, agora):
            linhas.append(linha_video(p, por_id.get(p.get("channelId"), {}), agora))
    print(f"Buffer: {len(linhas)} post(s) dos últimos {DIAS_VIDEOS} dias")
    return linhas


# ------------------------------------------------------------------ Instagram e Facebook (desde 07/12/2026)
# Os vídeos que saíram pela Meta guardam os ids em channels/videos_log.json → "meta": { instagram, facebook }.
METRICAS_IG = ["views", "reach", "likes", "comments", "shares", "saved"]


def ler_insights(resposta: dict) -> dict:
    """Resposta de /insights ou /video_insights da Meta → { nome: valor } (valor em dict é somado,
    ex.: reações por tipo; post_video_social_actions fica separado em comments/shares)."""
    bruto = {}
    for m in (resposta or {}).get("data") or []:
        nome = m.get("name")
        valores = m.get("values") or []
        v = valores[0].get("value") if valores else (m.get("total_value") or {}).get("value")
        if not nome or v is None:
            continue
        if nome == "post_video_social_actions" and isinstance(v, dict):
            for chave, nosso in (("COMMENT", "comments"), ("SHARE", "shares")):
                if _num(v.get(chave)) is not None:
                    bruto[nosso] = _inteiro_se_der(_num(v[chave]))
            continue
        if isinstance(v, dict):
            if nome == "post_video_likes_by_reaction_type":
                bruto["reactions"] = _inteiro_se_der(sum(_num(x) or 0 for x in v.values()))
            continue
        if _num(v) is not None:
            bruto[nome] = _inteiro_se_der(_num(v))
    # Facebook Reels: as "visualizações" vêm como plays
    for nome in ("fb_reels_total_plays", "blue_reels_play_count"):
        if nome in bruto and "views" not in bruto:
            bruto["views"] = bruto[nome]
    return bruto


def posts_meta(log: list, agora: datetime, dias: int = 14) -> list:
    """Regra pura: dos vídeos do videos_log.json, os que saíram no Instagram/Facebook nos últimos `dias`."""
    saida = []
    for e in log or []:
        if not isinstance(e.get("meta"), dict) or not recente(e.get("gerado_em", ""), agora, dias):
            continue
        for rede, post in e["meta"].items():
            if rede in ("instagram", "facebook") and post:
                saida.append({"id": str(e.get("itemId")), "rede": rede, "post": str(post),
                              "titulo": str(e.get("nome") or "")[:90], "quando": e.get("gerado_em", "")})
    return saida


def coletar_posts_meta(agora: datetime) -> list:
    """Números de cada Reel do Fafito no Instagram e no Facebook (precisa do META_TOKEN)."""
    log_videos = RAIZ / "channels" / "videos_log.json"
    lista = posts_meta(json.loads(log_videos.read_text(encoding="utf-8")) if log_videos.exists() else [], agora)
    if not lista:
        print("Meta (posts): nenhum vídeo publicado no Instagram/Facebook nos últimos 14 dias")
        return []
    if not os.getenv("META_TOKEN", "").strip():
        print("Meta (posts): sem META_TOKEN, pulando")
        return []
    import meta_redes  # mesmo token e mesma API da publicação
    linhas = []
    for p in lista:
        linha = {"data": agora.isoformat(), "id": p["id"], "rede": p["rede"], "post": p["post"],
                 "titulo": p["titulo"], "horas_no_ar": horas_no_ar(p["quando"], agora)}
        try:
            tk = meta_redes.contas()["token"]
            if p["rede"] == "instagram":
                try:
                    bruto = ler_insights(meta_redes.api(f"/{p['post']}/insights",
                                                        {"metric": ",".join(METRICAS_IG)}, "GET", tk))
                except RuntimeError:
                    # nem toda métrica vale para todo post: pede uma a uma
                    bruto = {}
                    for nome in METRICAS_IG:
                        try:
                            bruto.update(ler_insights(meta_redes.api(f"/{p['post']}/insights",
                                                                     {"metric": nome}, "GET", tk)))
                        except RuntimeError:
                            pass
            else:
                bruto = ler_insights(meta_redes.api(f"/{p['post']}/video_insights", {}, "GET", tk))
            if not bruto:
                raise RuntimeError("a Meta ainda não tem números deste post")
            linha["numeros"] = normalizar(bruto)
            linha["bruto"] = bruto
        except Exception as e:  # noqa: BLE001
            linha["erro"] = _limpar(e)[:300]
        linhas.append(linha)
    print(f"Meta (posts): {len(linhas)} leitura(s)")
    return linhas


def dia_br(agora: datetime) -> str:
    """Data de Brasília (AAAA-MM-DD). Brasília não tem horário de verão desde 2019: UTC-3 fixo."""
    return (agora - timedelta(hours=3)).date().isoformat()


def linha_seguidores(agora: datetime, rede: str, n=None, erro: str = "", **extra) -> dict:
    """Uma linha do seguidores.jsonl, no formato de todos os robôs: { data, dia, rede, n } (ou erro)."""
    linha = {"data": agora.isoformat(), "dia": dia_br(agora), "rede": rede}
    if n is not None and not erro:
        linha["n"] = int(n)
    if erro:
        linha["erro"] = erro
    linha.update(extra)
    return linha


def total_telegram(agora: datetime, por_canal: dict, erros: dict) -> dict:
    """A Central guarda 1 número por rede e por dia: aqui vai a SOMA dos canais, e o número de cada
    canal fica em "canais". Se algum canal falhou, não grava total (um total pela metade parece queda)."""
    if erros:
        return linha_seguidores(agora, "telegram", erro="sem número de " + ", ".join(
            f"{c} ({e[:80]})" for c, e in sorted(erros.items())), canais=por_canal)
    return linha_seguidores(agora, "telegram", sum(por_canal.values()), canais=por_canal)


def coletar_telegram(agora: datetime) -> list:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    por_canal, erros = {}, {}
    for canal, chat in canais_telegram():
        try:
            if not token:
                raise RuntimeError("sem TELEGRAM_BOT_TOKEN")
            r = requests.get(f"https://api.telegram.org/bot{token}/getChatMemberCount",
                             params={"chat_id": chat}, timeout=30)
            j = r.json() if r.content else {}
            if not j.get("ok"):
                raise RuntimeError(j.get("description") or f"HTTP {r.status_code}")
            por_canal[canal] = int(j["result"])
        except Exception as e:  # noqa: BLE001 — um canal com problema não para os outros
            erros[canal] = _limpar(e)
        print(f"Telegram {canal}: {por_canal.get(canal, erros.get(canal))}")
    return [total_telegram(agora, por_canal, erros)]


def params_canal_youtube(texto: str) -> dict:
    """Variável YOUTUBE_CANAL → parâmetro da YouTube Data API: id do canal (UC…) ou @nome (forHandle)."""
    t = (texto or "").strip()
    if t.startswith("https://") or t.startswith("http://"):
        t = t.rstrip("/").split("/")[-1]
    if re.fullmatch(r"UC[\w-]{22}", t):
        return {"id": t}
    if re.fullmatch(r"@?[\w.-]{3,30}", t):
        return {"forHandle": t if t.startswith("@") else "@" + t}
    return {}


def coletar_youtube(agora: datetime, canais: list) -> list:
    """Inscritos do canal do YouTube (YouTube Data API, chave grátis do Google). Opcional."""
    chave = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not chave:
        print("YouTube: sem YOUTUBE_API_KEY, pulando os inscritos")
        return []
    linhas = []
    alvos = [{"id": c["serviceId"]} for c in canais if c.get("service") == "youtube" and c.get("serviceId")]
    if not alvos:
        # 05/12: o YouTube do Fafito ainda não está no Buffer → usa a variável YOUTUBE_CANAL do repositório
        # (Settings → Secrets and variables → Actions → aba Variables): id do canal (UC…) ou @nome
        alvos = [p for p in [params_canal_youtube(os.getenv("YOUTUBE_CANAL", ""))] if p]
    if not alvos:
        print("YouTube: canal não está no Buffer nem na variável YOUTUBE_CANAL, pulando os inscritos")
    for alvo in alvos:
        try:
            r = requests.get("https://www.googleapis.com/youtube/v3/channels", timeout=30,
                             params=dict(alvo, part="statistics", key=chave))
            itens = (r.json() if r.content else {}).get("items") or []
            if r.status_code >= 400 or not itens:
                raise RuntimeError(f"YouTube não devolveu o canal (HTTP {r.status_code})")
            linha = linha_seguidores(agora, "youtube", itens[0]["statistics"].get("subscriberCount", 0))
        except Exception as e:  # noqa: BLE001
            linha = linha_seguidores(agora, "youtube", erro=_limpar(e))
        print(f"YouTube: {linha.get('n', linha.get('erro'))}")
        linhas.append(linha)
    return linhas


META = "https://graph.facebook.com/v21.0"


def contas_meta(paginas: list, filtro: str = "fafito") -> dict:
    """Resposta de /me/accounts → { instagram: n, facebook: n } só das contas com "fafito" no nome."""
    out = {}
    for pg in paginas or []:
        ig = pg.get("instagram_business_account") or {}
        if filtro in str(ig.get("username", "")).lower() and ig.get("followers_count") is not None:
            out["instagram"] = int(ig["followers_count"])
        if filtro in str(pg.get("name", "")).lower():
            n = pg.get("followers_count") if pg.get("followers_count") is not None else pg.get("fan_count")
            if n is not None:
                out["facebook"] = int(n)
    return out


def instagram_direto(agora: datetime, token: str, ig_id: str) -> dict:
    """Seguidores pelo par IG_TOKEN + IG_USER_ID (o mesmo jeito do Jararaca). Token de Página (EAA...) responde
    em graph.facebook.com; token do "Login do Instagram" (IGAA...) responde em graph.instagram.com."""
    ultimo = "sem resposta"
    for base in (META, "https://graph.instagram.com/v21.0"):
        try:
            r = requests.get(f"{base}/{ig_id}", timeout=30,
                             params={"fields": "username,followers_count", "access_token": token})
            j = r.json() if r.content else {}
            if j.get("followers_count") is not None:
                linha = linha_seguidores(agora, "instagram", j["followers_count"])
                print(f"Instagram (@{j.get('username', '?')}): {linha['n']}")
                return linha
            ultimo = "Meta: " + str((j.get("error") or {}).get("message") or f"HTTP {r.status_code}")
        except Exception as e:  # noqa: BLE001
            ultimo = str(e)
    linha = linha_seguidores(agora, "instagram", erro=_limpar(ultimo))
    print("Instagram: " + linha["erro"])
    return linha


def coletar_meta(agora: datetime) -> list:
    """Seguidores do Instagram (e da Página do Facebook, se houver) do Fafito, pela API da Meta.
    Opcional: só com o secret META_TOKEN (token da Página do Fafito, que não vence, ou token de usuário)."""
    ig_token, ig_id = os.getenv("IG_TOKEN", "").strip(), os.getenv("IG_USER_ID", "").strip()
    if ig_token and ig_id:
        return [instagram_direto(agora, ig_token, ig_id)]
    token = os.getenv("META_TOKEN", "").strip()
    if not token:
        print("Instagram: sem IG_TOKEN/IG_USER_ID nem META_TOKEN, pulando os seguidores")
        return []
    try:
        r = requests.get(META + "/me/accounts", timeout=30, params={
            "access_token": token, "limit": 100,
            "fields": "name,followers_count,fan_count,instagram_business_account{username,followers_count}"})
        j = r.json() if r.content else {}
        paginas = j.get("data") or []
        if j.get("error"):
            # token de PÁGINA (não vence, igual ao dos outros robôs) não responde a /me/accounts:
            # aí o próprio /me é a Página do Fafito
            r = requests.get(META + "/me", timeout=30, params={
                "access_token": token,
                "fields": "name,followers_count,fan_count,instagram_business_account{username,followers_count}"})
            eu = r.json() if r.content else {}
            if eu.get("error") or not eu.get("name"):
                raise RuntimeError("Meta: " + str(j["error"].get("message")))
            paginas = [eu]
        achadas = contas_meta(paginas)
        if "instagram" not in achadas:
            raise RuntimeError("o token não vê nenhum Instagram com 'fafito' no nome (a Página ligada a ele "
                               "precisa estar no token)")
        linhas = [linha_seguidores(agora, rede, n) for rede, n in sorted(achadas.items())]
    except Exception as e:  # noqa: BLE001
        linhas = [linha_seguidores(agora, "instagram", erro=_limpar(e))]
    for l in linhas:
        print(f"Meta {l['rede']}: {l.get('n', l.get('erro'))}")
    return linhas


def _lomadee(de: str, ate: str) -> list:
    chave = (os.getenv("LOMADEE_API_KEY") or os.getenv("LOMADEE_SOURCE_ID", "")).strip()
    if not chave:
        raise RuntimeError("sem LOMADEE_SOURCE_ID")
    itens, pagina = [], 1
    while pagina <= 20:
        r = requests.get("https://api.lomadee.com.br/affiliate/orders", timeout=30,
                         headers={"x-api-key": chave, "User-Agent": "FafitoOfertas/1.0"},
                         params={"from": de, "to": ate, "page": pagina, "limit": 100})
        if r.status_code == 403:
            raise RuntimeError("a chave da Lomadee não tem a permissão orders:read (ative no painel da Lomadee)")
        if r.status_code >= 400:
            raise RuntimeError(f"Lomadee: HTTP {r.status_code} {r.text[:150]}")
        j = r.json()
        itens += j.get("data") or []
        if pagina >= int((j.get("meta") or {}).get("totalPages") or 1):
            break
        pagina += 1
    return pedidos_lomadee(itens)


SHOPEE = """query {
  conversionReport(purchaseTimeStart: INICIO, purchaseTimeEnd: FIM, limit: 500SCROLL) {
    nodes { conversionId purchaseTime totalCommission orders { orderId orderStatus items { actualAmount } } }
    pageInfo { hasNextPage scrollId } } }"""


def _shopee(inicio: datetime, fim: datetime) -> list:
    from utils import sign_request
    app_id, segredo = os.getenv("SHOPEE_APP_ID", ""), os.getenv("SHOPEE_APP_SECRET", "")
    if not (app_id and segredo):
        raise RuntimeError("sem SHOPEE_APP_ID/SHOPEE_APP_SECRET")
    nodes, scroll = [], None
    for _ in range(20):
        # Números direto na consulta: a API recusa variável com tipo diferente do que ela espera
        consulta = (SHOPEE.replace("INICIO", str(int(inicio.timestamp()))).replace("FIM", str(int(fim.timestamp())))
                    .replace("SCROLL", f", scrollId: {json.dumps(scroll)}" if scroll else ""))
        corpo = json.dumps({"query": consulta})
        r = requests.post("https://open-api.affiliate.shopee.com.br/graphql", data=corpo, timeout=30,
                          headers=sign_request(app_id, segredo, "/graphql", corpo))
        j = r.json() if r.content else {}
        if j.get("errors"):
            raise RuntimeError("Shopee: " + str(j["errors"][0].get("message")))
        rel = (j.get("data") or {}).get("conversionReport") or {}
        nodes += rel.get("nodes") or []
        info = rel.get("pageInfo") or {}
        if not info.get("hasNextPage") or not info.get("scrollId"):
            break
        scroll = info["scrollId"]  # o scrollId da Shopee expira em ~30 s: segue logo para a próxima página
    return pedidos_shopee(nodes)


def sem_pedidos_aliexpress(erro) -> bool:
    """O AliExpress responde "405 The result is empty" quando não há pedido no período."""
    return "result is empty" in str(erro).lower()


ALI_STATUS = ["Payment Completed", "Buyer Confirmed Receipt", "Completed Settlement"]
ALI_CAMPOS = ("order_id,order_status,paid_amount,estimated_paid_commission,"
              "estimated_finished_commission,paid_time")


def _aliexpress(inicio: datetime, fim: datetime) -> list:
    import aliexpress_fetch as ali
    if not (ali.APP_KEY and ali.APP_SECRET):
        raise RuntimeError("sem ALIEXPRESS_APP_KEY/ALIEXPRESS_APP_SECRET")
    fmt = "%Y-%m-%d %H:%M:%S"
    campos = ALI_CAMPOS + ",tracking_id"  # tracking ID de cada canal (rastreio.py)
    pedidos = []
    for status in ALI_STATUS:
        for pagina in range(1, 21):
            res = None
            for _ in range(2):
                try:
                    corpo = ali._chamar("aliexpress.affiliate.order.list", start_time=inicio.strftime(fmt),
                                        end_time=fim.strftime(fmt), status=status, page_no=pagina,
                                        page_size=50, fields=campos)
                    res = ali._resultado(corpo, "aliexpress_affiliate_order_list_response")
                    break
                except RuntimeError as e:
                    if sem_pedidos_aliexpress(e):
                        break  # nenhum pedido neste status: não é erro
                    if campos == ALI_CAMPOS:
                        raise
                    # a documentação não deu para conferir o campo tracking_id: se ele for
                    # recusado, segue sem a comissão por canal em vez de perder a métrica
                    print(f"[AliExpress] Pedidos sem tracking_id ({e}); seguindo sem ele")
                    campos = ALI_CAMPOS
            if res is None:
                break
            lote = pedidos_aliexpress(res)
            pedidos += lote
            if not lote or pagina >= int(res.get("total_page_no") or 1):
                break
            time.sleep(0.5)
    return pedidos


def coletar_afiliados(agora: datetime) -> list:
    inicio = agora - timedelta(days=DIAS_AFILIADOS)
    de, ate = inicio.date().isoformat(), agora.date().isoformat()
    fontes = {"lomadee": lambda: _lomadee(de, ate), "shopee": lambda: _shopee(inicio, agora),
              "aliexpress": lambda: _aliexpress(inicio, agora)}
    linhas = []
    for loja, buscar in fontes.items():
        try:
            linha = resumo_pedidos(buscar(), loja, de, ate, agora)
        except Exception as e:  # noqa: BLE001 — uma loja fora do ar não para as outras
            linha = {"data": agora.isoformat(), "loja": loja, "de": de, "ate": ate, "erro": _limpar(e)}
        print(f"{loja}: " + (linha.get("erro") or f"{linha['pedidos']} pedido(s), comissão {_reais_br(linha['comissao'])}"))
        linhas.append(linha)
    return linhas


def principal(pasta_falhas: Path = RAIZ) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # para importar utils e aliexpress_fetch
    agora = datetime.now(timezone.utc).replace(microsecond=0)
    falhas = []

    canais = []
    if os.getenv("BUFFER_API_KEY"):
        try:
            canais = canais_buffer()
            print(f"Buffer: {len(canais)} canal(is) fafito: " + ", ".join(REDE[c['service']] for c in canais))
        except Exception as e:  # noqa: BLE001
            falhas.append("Buffer (canais): " + _limpar(e))

    # O último campo diz se a falha deve avisar no Telegram. Afiliados não avisam: a Shopee e o AliExpress
    # podem recusar o relatório até a conta ter permissão, e um alerta todo dia viraria ruído. O motivo fica
    # gravado no dados/afiliados.jsonl e aparece no log.
    etapas = [
        (ARQ_SEGUIDORES, "Telegram", lambda: coletar_telegram(agora), True),
        (ARQ_SEGUIDORES, "YouTube", lambda: coletar_youtube(agora, canais), True),
        (ARQ_SEGUIDORES, "Instagram", lambda: coletar_meta(agora), True),
        (ARQ_METRICAS, "Buffer (vídeos)", lambda: coletar_videos(agora, canais) if canais else [], True),
        (ARQ_METRICAS, "Instagram/Facebook (vídeos)", lambda: coletar_posts_meta(agora), True),
        (ARQ_AFILIADOS, "Afiliados", lambda: coletar_afiliados(agora), False),
    ]
    for arquivo, nome, coletar, avisa in etapas:
        try:
            linhas = coletar()
            acrescentar(arquivo, linhas)
            erros = [l for l in linhas if l.get("erro") and "ainda não tem números" not in l["erro"]]
            if avisa and linhas and len(erros) == len(linhas):
                falhas.append(f"{nome}: " + erros[0]["erro"])
        except Exception as e:  # noqa: BLE001
            if avisa:
                falhas.append(f"{nome}: " + _limpar(e))
            else:
                print(f"{nome}: " + _limpar(e))

    if falhas:
        # vai junto no alerta do Telegram (passo "Avisar erro" do workflow)
        (pasta_falhas / "falhas.txt").write_text("\n".join(falhas), encoding="utf-8")
        print("Falhas:\n" + "\n".join(falhas))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
