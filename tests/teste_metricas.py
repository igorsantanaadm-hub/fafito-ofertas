"""
Testes da coleta de métricas (src/metricas.py). Rodam SEM internet e SEM chaves:
  python tests/teste_metricas.py
Se algum falhar, o workflow "Métricas" para antes de coletar.
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import requests  # noqa: E402

import metricas as m  # noqa: E402

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
falhas = []


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperava {esperado!r}, veio {obtido!r}")


# --- segredos nunca aparecem no erro
confere("apaga chave", m._limpar("erro com abc123segredo no meio", ["abc123segredo"]), "erro com ••• no meio")
confere("apaga token do Telegram na URL",
        m._limpar("HTTPSConnectionPool: /bot123:XYZ/getChatMemberCount falhou", []),
        "HTTPSConnectionPool: /bot•••/getChatMemberCount falhou")
confere("corta erro longo", len(m._limpar("x" * 1000, [])), 300)

# --- métricas do Buffer viram nomes em português
bruto = m.ler_metricas_buffer([{"type": "views", "name": "Views", "value": 120.0, "unit": "count"},
                               {"type": "likes", "value": 7}, {"type": "comments", "value": 2},
                               {"type": "shares", "value": 1}, {"type": "reach", "value": 90},
                               {"type": "engagementRate", "value": 4.5, "unit": "percentage"},
                               {"type": "lixo", "value": None}, "não é dict"])
confere("lê métricas", bruto, {"views": 120, "likes": 7, "comments": 2, "shares": 1, "reach": 90, "engagementRate": 4.5})
confere("normaliza", m.normalizar(bruto),
        {"visualizacoes": 120, "curtidas": 7, "comentarios": 2, "compartilhamentos": 1, "alcance": 90})
confere("X: impressões e reposts", m.normalizar({"impressions": 50, "reposts": 3, "reactions": 4}),
        {"visualizacoes": 50, "compartilhamentos": 3, "curtidas": 4})
confere("views vence impressions", m.normalizar({"impressions": 50, "views": 30})["visualizacoes"], 30)

# --- linha do metricas.jsonl no formato do Giro 60
post = {"id": "p1", "text": "🔥🔥 Fone Bluetooth JBL\nsó hoje", "sentAt": "2026-12-03T12:00:00Z",
        "channelId": "c1", "metrics": [{"type": "views", "value": 10}]}
linha = m.linha_video(post, {"service": "twitter"}, AGORA)
confere("linha: rede x", linha["rede"], "x")
confere("linha: título", linha["titulo"], "Fone Bluetooth JBL")
confere("linha: horas no ar", linha["horas_no_ar"], 24)
confere("linha: números", linha["numeros"], {"visualizacoes": 10})
confere("linha: sem erro", "erro" in linha, False)
sem = m.linha_video(dict(post, metrics=[]), {"service": "tiktok"}, AGORA)
confere("post sem números vira erro", "ainda não tem números" in sem.get("erro", ""), True)
confere("post sem números não tem 'numeros'", "numeros" in sem, False)
json.dumps(linha)  # precisa virar JSON

# --- janela de dias
confere("recente", m.recente("2026-11-20T00:00:00Z", AGORA, 30), True)
confere("velho", m.recente("2026-10-01T00:00:00Z", AGORA, 30), False)
confere("agendado (futuro) não conta", m.recente("2026-12-05T00:00:00Z", AGORA, 30), False)
confere("data inválida", m.recente("ontem", AGORA, 30), False)

# --- consulta do Buffer: valores entre aspas, com e sem ordem/cursor
q = m.consulta_posts("org1", ["c1", "c2"], None, True)
confere("consulta tem canais", '["c1", "c2"]' in q, True)
confere("consulta tem ordem", "sort:" in q, True)
confere("consulta sem cursor", "after" in q, False)
q2 = m.consulta_posts("org1", ["c1"], "abc", False)
confere("consulta com cursor", 'after: "abc"' in q2, True)
confere("consulta sem ordem", "sort:" in q2, False)

# --- afiliados
lom = m.pedidos_lomadee([{"orderId": "1", "commissionStatus": "approved", "value": 100, "commission": 5.5},
                         {"orderId": "2", "status": "pending", "value": "50", "commission": "2,5"}])
res = m.resumo_pedidos(lom, "lomadee", "2026-11-04", "2026-12-04", AGORA)
confere("lomadee pedidos", res["pedidos"], 2)
confere("lomadee comissão", res["comissao"], 8.0)
confere("lomadee vendas", res["vendas"], 150.0)
confere("lomadee status", res["por_status"], {"approved": 1, "pending": 1})

sho = m.pedidos_shopee([{"conversionId": "c9", "totalCommission": "3.20", "orders": [
    {"orderId": "A", "orderStatus": "PENDING", "items": [{"actualAmount": "40"}, {"actualAmount": "10"}]},
    {"orderId": "B", "orderStatus": "COMPLETED", "items": [{"actualAmount": "20"}]}]}])
rs = m.resumo_pedidos(sho, "shopee", "a", "b", AGORA)
confere("shopee pedidos", rs["pedidos"], 2)
confere("shopee comissão contada 1 vez por conversão", rs["comissao"], 3.2)
confere("shopee vendas", rs["vendas"], 70.0)

ali = m.pedidos_aliexpress({"orders": {"order": {"order_id": 7, "order_status": "Payment Completed",
                                                 "paid_amount": "22.5", "estimated_paid_commission": "1.1"}}})
ra = m.resumo_pedidos(ali + ali, "aliexpress", "a", "b", AGORA)  # repetido = 1 pedido com 2 itens
confere("aliexpress pedido único", ra["pedidos"], 1)
confere("aliexpress comissão", ra["comissao"], 2.2)

# --- comissão por origem do clique (rastreio.py): sub-ID da Lomadee (mdasc) e tracking ID do AliExpress
lom2 = m.pedidos_lomadee([{"orderId": "1", "value": 100, "commission": 5, "mdasc": "tg-pet"},
                          {"orderId": "2", "value": 50, "commission": 2, "mdasc": "bio-pet"},
                          {"orderId": "3", "value": 80, "commission": 4, "mdasc": "tg-pet"},
                          {"orderId": "4", "value": 10, "commission": 1}])
confere("por origem", m.resumo_pedidos(lom2, "lomadee", "a", "b", AGORA)["por_origem"],
        {"tg-pet": {"pedidos": 2, "comissao": 9.0}, "bio-pet": {"pedidos": 1, "comissao": 2.0},
         "sem-origem": {"pedidos": 1, "comissao": 1.0}})
confere("sem pedido, sem por_origem", "por_origem" in m.resumo_pedidos([], "lomadee", "a", "b", AGORA), False)
ali2 = m.pedidos_aliexpress({"orders": {"order": [{"order_id": 8, "estimated_paid_commission": "2", "tracking_id": "fafito_pet"}]}})
confere("aliexpress por tracking ID", m.resumo_pedidos(ali2, "aliexpress", "a", "b", AGORA)["por_origem"],
        {"fafito_pet": {"pedidos": 1, "comissao": 2.0}})


class _AliFalso:
    """AliExpress que recusa o campo tracking_id: a coleta segue sem ele, na mesma página."""
    APP_KEY = APP_SECRET = "x"

    def __init__(self):
        self.pedidos_campos = []

    def _chamar(self, metodo, **kw):
        self.pedidos_campos.append((kw["status"], kw["page_no"], "tracking_id" in kw["fields"]))
        if "tracking_id" in kw["fields"]:
            return {"erro": "InvalidParameter fields"}
        if kw["status"] != "Payment Completed":
            return {"erro": "405 The result is empty"}
        return {"ok": {"orders": {"order": {"order_id": 9, "estimated_paid_commission": "3"}}, "total_page_no": 1}}

    def _resultado(self, corpo, chave):
        if "erro" in corpo:
            raise RuntimeError(corpo["erro"])
        return corpo["ok"]


_falso = _AliFalso()
sys.modules["aliexpress_fetch"], _antigo = _falso, sys.modules.get("aliexpress_fetch")
try:
    _ped = m._aliexpress(AGORA, AGORA)
finally:
    if _antigo:
        sys.modules["aliexpress_fetch"] = _antigo
    else:
        sys.modules.pop("aliexpress_fetch")
confere("aliexpress sem tracking_id: mesmo pedido, sem pular página", [p["id"] for p in _ped], [9])
confere("aliexpress tenta tracking_id uma vez só", [c[2] for c in _falso.pedidos_campos].count(True), 1)

confere("aliexpress vazio não é erro", m.sem_pedidos_aliexpress(RuntimeError("405 The result is empty")), True)
confere("aliexpress erro de verdade", m.sem_pedidos_aliexpress(RuntimeError("IncompleteSignature")), False)

# --- os 10 canais do Telegram são encontrados
canais = m.canais_telegram()
confere("10 canais", len(canais), 10)
confere("ids começam com -100", all(c[1].startswith("-100") for c in canais), True)

# --- seguidores no formato de todos os robôs (a Central guarda 1 número por rede e por dia)
confere("dia de Brasília", m.dia_br(datetime(2026, 12, 5, 2, 37, tzinfo=timezone.utc)), "2026-12-04")
tot = m.total_telegram(AGORA, {"tech": 10, "pet": 5}, {})
confere("telegram soma", (tot["rede"], tot["n"], tot["dia"], tot["canais"]), ("telegram", 15, "2026-12-04", {"tech": 10, "pet": 5}))
meio = m.total_telegram(AGORA, {"tech": 10}, {"pet": "chat not found"})
confere("telegram pela metade não grava total", ("n" in meio, "pet" in meio["erro"]), (False, True))
confere("meta: só contas fafito", m.contas_meta([
    {"name": "Jararaca", "followers_count": 900, "instagram_business_account": {"username": "jararacacorp", "followers_count": 5000}},
    {"name": "Fafito Ofertas", "fan_count": 12, "instagram_business_account": {"username": "fafito.ofertas", "followers_count": 340}}]),
    {"instagram": 340, "facebook": 12})

# --- execução completa sem chaves e sem internet: não chama a rede, grava erros e não vaza nada
def sem_internet(*a, **k):
    raise AssertionError("o teste tentou usar a internet")


requests.get = requests.post = sem_internet
for nome in m.SEGREDOS:
    os.environ.pop(nome, None)
with tempfile.TemporaryDirectory() as tmp:
    m.ARQ_METRICAS, m.ARQ_SEGUIDORES, m.ARQ_AFILIADOS = (Path(tmp) / "metricas.jsonl", Path(tmp) / "seguidores.jsonl",
                                                       Path(tmp) / "afiliados.jsonl")
    codigo = m.principal(pasta_falhas=Path(tmp))
    seg = [json.loads(l) for l in m.ARQ_SEGUIDORES.read_text(encoding="utf-8").splitlines()]
    afi = [json.loads(l) for l in m.ARQ_AFILIADOS.read_text(encoding="utf-8").splitlines()]
    confere("sem token: avisa (código 1)", codigo, 1)
    confere("sem token: 1 linha telegram com erro", [(l["rede"], "sem TELEGRAM_BOT_TOKEN" in l.get("erro", "")) for l in seg],
            [("telegram", True)])
    confere("sem chaves: 3 lojas com erro", sorted(l["loja"] for l in afi if l.get("erro")),
            ["aliexpress", "lomadee", "shopee"])
    confere("falhas.txt escrito", (Path(tmp) / "falhas.txt").exists(), True)
    confere("sem Buffer: nada de vídeo", m.ARQ_METRICAS.exists(), False)

# --- YouTube sem Buffer (05/12): variável YOUTUBE_CANAL com id, @nome ou link
confere("youtube: id do canal", m.params_canal_youtube("UCabcdefghijklmnopqrstuv"), {"id": "UCabcdefghijklmnopqrstuv"})
confere("youtube: @nome", m.params_canal_youtube(" @fafitoofertas "), {"forHandle": "@fafitoofertas"})
confere("youtube: nome sem @", m.params_canal_youtube("fafitoofertas"), {"forHandle": "@fafitoofertas"})
confere("youtube: link", m.params_canal_youtube("https://www.youtube.com/@fafitoofertas"), {"forHandle": "@fafitoofertas"})
confere("youtube: vazio", m.params_canal_youtube(""), {})

# --- Instagram e Facebook (07/12): ids no videos_log.json e leitura dos insights da Meta
log_teste = [
    {"itemId": "ali-1", "nome": "Vaso", "gerado_em": "2026-12-03T12:00:00+00:00",
     "meta": {"instagram": "180", "facebook": "990"}},
    {"itemId": "ali-2", "nome": "Velho", "gerado_em": "2026-11-01T12:00:00+00:00", "meta": {"instagram": "170"}},
    {"itemId": "ali-3", "nome": "Sem meta", "gerado_em": "2026-12-03T12:00:00+00:00"},
]
confere("meta: só os recentes com id", [(p["id"], p["rede"], p["post"]) for p in m.posts_meta(log_teste, AGORA)],
        [("ali-1", "instagram", "180"), ("ali-1", "facebook", "990")])
ig = m.ler_insights({"data": [{"name": "views", "values": [{"value": 40}]}, {"name": "reach", "values": [{"value": 30}]},
                              {"name": "likes", "values": [{"value": 3}]}, {"name": "saved", "values": [{"value": 1}]}]})
confere("meta: insights do Instagram", m.normalizar(ig),
        {"visualizacoes": 40, "alcance": 30, "curtidas": 3, "salvamentos": 1})
fb = m.ler_insights({"data": [
    {"name": "fb_reels_total_plays", "values": [{"value": 12}]},
    {"name": "post_video_likes_by_reaction_type", "values": [{"value": {"REACTION_LIKE": 2, "REACTION_LOVE": 1}}]},
    {"name": "post_video_social_actions", "values": [{"value": {"COMMENT": 4, "SHARE": 1}}]}]})
confere("meta: insights do Facebook", m.normalizar(fb),
        {"visualizacoes": 12, "curtidas": 3, "comentarios": 4, "compartilhamentos": 1})

import meta_redes as mr  # noqa: E402
pagina_ig = {"id": "1495", "name": "Fafito Ofertas", "instagram_business_account": {"id": "1784", "username": "fafitoofertas"}}
confere("meta: token de Página", mr.escolher_pagina(pagina_ig, []),
        {"pagina": "1495", "ig": "1784", "usuario_ig": "fafitoofertas", "token": ""})
confere("meta: token de usuário acha a Página fafito",
        (mr.escolher_pagina({"id": "u1"}, [{"id": "9", "name": "Jararaca"}, dict(pagina_ig, access_token="PG")]) or {}).get("token"),
        "PG")
confere("meta: sem Instagram ligado", mr.escolher_pagina({"id": "u1"}, [{"id": "9", "name": "Fafito"}]), None)
confere("meta: legenda cortada em 2200", len(mr.cortar("a" * 3000)), 2200)
os.environ.pop("META_TOKEN", None)
confere("meta: sem token não publica", mr.publicar(Path("x.mp4"), "", {"legenda": "oi"}), ([], {}))

if falhas:
    print("❌ " + str(len(falhas)) + " teste(s) falharam:\n- " + "\n- ".join(falhas))
    sys.exit(1)
print("✅ testes de métricas ok")
