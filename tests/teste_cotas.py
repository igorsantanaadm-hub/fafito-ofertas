"""
Testes do registro das cotas grátis (src/cotas.py, vigia de riscos da Central). Rodam SEM internet e SEM chaves:
  python tests/teste_cotas.py
"""

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import cotas as q  # noqa: E402

q.CONFIG["ligado"] = False  # os testes nunca mexem no dados/cotas.json de verdade
falhas = []


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperava {esperado!r}, veio {obtido!r}")


def em(texto):
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


# --- soma o uso do dia, zera na hora certa e guarda quando acabou
agora = em("2026-12-10T15:00:00Z")
a = q.mesclar({}, {"gemini": {"usado": 3, "esgotada_em": "2026-12-10T14:00:00.000Z", "conta": "gemini-def456"},
                   "groq": {"usado": 1, "conta": "groq-abc123"}}, None, agora)
confere("atualizado_em", a["atualizado_em"], "2026-12-10T15:00:00.000Z")
confere("cota do Gemini", next(x for x in a["cotas"] if x["nome"] == "Texto (Gemini)"),
        {"nome": "Texto (Gemini)", "usado": 3, "limite": None, "unidade": "pedidos", "zera_em": "2026-12-11T08:00:00.000Z",
         "esgotada_em": "2026-12-10T14:00:00.000Z", "conta": "gemini-def456"})
confere("cota nunca usada não aparece", [x["nome"] for x in a["cotas"]], ["Texto (Gemini)", "IA reserva (Groq)"])
confere("Groq sem hora de zerar", a["cotas"][1]["zera_em"], None)
confere("produção vazia", a["producao"], {"ultima_ok": None, "falhas_seguidas": 0, "ultimo_erro": ""})
b = q.mesclar(a, {"gemini": {"usado": 1}, "groq": {"usado": 1}}, None, em("2026-12-10T23:00:00Z"))
confere("mesmo dia: soma", [x["usado"] for x in b["cotas"]], [4, 2])
d = q.mesclar(b, {"gemini": {"usado": 1}}, None, em("2026-12-11T09:00:00Z"))
confere("depois da meia-noite da Califórnia e do dia UTC: zera", [x["usado"] for x in d["cotas"]], [1, 0])
confere("a hora em que acabou continua lá", d["cotas"][0]["esgotada_em"], "2026-12-10T14:00:00.000Z")
confere("zera no mês", q.zera_em("mes", em("2026-12-10T15:00:00Z")), "2027-01-01T00:00:00.000Z")
confere("Califórnia no verão de lá (UTC-7)", q.zera_em("pacifico", em("2026-07-10T15:00:00Z")), "2026-07-11T07:00:00.000Z")
confere("Califórnia: 23h de lá ainda é o mesmo dia", q.zera_em("pacifico", em("2026-12-11T07:00:00Z")), "2026-12-11T08:00:00.000Z")
confere("zera UTC", q.zera_em("utc", em("2026-12-10T15:00:00Z")), "2026-12-11T00:00:00.000Z")

# --- produção: falhas seguidas e zera quando uma rodada termina bem
e = q.mesclar({}, {}, {"ok": False, "erro": "livros: post recusado"}, em("2026-12-10T10:00:00Z"))
e = q.mesclar(e, {}, {"ok": False, "erro": "pet: Telegram 400"}, em("2026-12-10T11:00:00Z"))
confere("falhas seguidas", (e["producao"]["falhas_seguidas"], e["producao"]["ultimo_erro"]), (2, "pet: Telegram 400"))
e = q.mesclar(e, {}, None, em("2026-12-10T12:00:00Z"))
confere("rodada sem produção não mexe", e["producao"]["falhas_seguidas"], 2)
e = q.mesclar(e, {}, {"ok": True}, em("2026-12-10T13:00:00Z"))
confere("rodada boa zera", e["producao"], {"ultima_ok": "2026-12-10T13:00:00.000Z", "falhas_seguidas": 0, "ultimo_erro": ""})

# --- nunca grava chave
chave = "AIzaSyD-exemploDeChaveFalsa1234567890abc"
ap = q.apelido("gemini", chave)
confere("apelido curto", bool(__import__("re").fullmatch(r"gemini-[0-9a-f]{6}", ap)), True)
confere("mesma chave, mesmo apelido", q.apelido("gemini", chave), ap)
confere("sem chave", q.apelido("groq", ""), "groq-sem-chave")
sujo = q.limpar_erro(f"falhou https://x.com/api/?key=12345-abcdef&q=bode com {chave} e Bearer tok.en.123")
confere("erro sem segredo", any(s in sujo for s in (chave, "12345-abcdef", "tok.en.123")), False)
confere("erro curto", len(q.limpar_erro("x " * 300)) <= 120, True)

# --- "429" que é cota do dia
confere("Google por dia", q.eh_cota_diaria_google("GenerateRequestsPerDayPerProjectPerModel-FreeTier"), True)
confere("Google por minuto", q.eh_cota_diaria_google("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"), False)
confere("Groq por dia", q.eh_cota_diaria_groq("Rate limit reached on requests per day (RPD): Limit 1000"), True)
confere("Groq por minuto", q.eh_cota_diaria_groq("Rate limit reached on tokens per minute (TPM)"), False)

# --- a rodada guarda no temporário e o --gravar monta dados/cotas.json (pasta de teste)
antes = dict(q.CONFIG)
with tempfile.TemporaryDirectory() as pasta:
    try:
        q.CONFIG.update({"arquivo": Path(pasta) / "dados" / "cotas.json", "rodada": Path(pasta) / ".cotas-rodada.json", "ligado": True})
        confere("nada anotado: não grava", q.gravar(), None)
        q.contar("gemini", 2, "gemini-abc123")
        q.guardar_rodada()
        q.contar("gemini", 1, "gemini-abc123")
        q.esgotou("voz", "gemini-abc123", em("2026-12-10T12:00:00Z"))
        q.producao(False, "tech: post recusado")
        q.guardar_rodada()
        novo = q.gravar(em("2026-12-10T12:00:01Z"))
        confere("soma as duas partes da rodada", next(x for x in novo["cotas"] if x["nome"] == "Texto (Gemini)")["usado"], 3)
        confere("voz esgotada", next(x for x in novo["cotas"] if x["nome"] == "Voz (Gemini TTS)")["esgotada_em"], "2026-12-10T12:00:00.000Z")
        confere("falha contada", novo["producao"]["falhas_seguidas"], 1)
        confere("arquivo igual ao devolvido", json.loads(q.CONFIG["arquivo"].read_text(encoding="utf-8")), novo)
        confere("temporário apagado", q.CONFIG["rodada"].exists(), False)
        confere("de novo sem nada: não grava", q.gravar(), None)
    finally:
        q.CONFIG.update(antes)

if falhas:
    print("❌ " + str(len(falhas)) + " teste(s) falharam:\n- " + "\n- ".join(falhas))
    sys.exit(1)
print("✅ testes das cotas ok")
