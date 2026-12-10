"""
📊 Cotas grátis: o robô anota quanto usou de cada serviço em dados/cotas.json (vigia de riscos da Central, 10/12/2026).
A Central só LÊ esse arquivo e avisa ANTES de o Fafito parar: cota esgotada, cota perto do fim, rodadas seguidas falhando.
Formato combinado em central/docs/formatos.md → "Vigia de riscos" (não mude sem mudar lá também).

Como funciona (cada canal é um workflow separado e eles rodam quase juntos, por isso o arquivo não é gravado direto):
  1. durante a rodada, quem chama um serviço avisa aqui (contar / esgotou / producao); no fim do programa isso vai
     para .cotas-rodada.json (temporário, fora do git);
  2. o passo "Salvar cotas" do workflow roda `python src/cotas.py --gravar`: soma a rodada na versão mais nova de
     dados/cotas.json e faz um commit só desse arquivo. Se falhar, nada mais é afetado (o log de posts já foi salvo).
Nunca grave chave aqui: "conta" é só um apelido (nome do serviço + 6 letras tiradas da chave por um embaralhamento
que não dá para desfazer). Chave igual em robôs diferentes = mesmo apelido = a Central mostra que a cota é dividida.
Rodar os testes: python tests/teste_cotas.py
"""

import atexit
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# As cotas que este robô usa. zera: quando o serviço devolve a cota
#   "pacifico" = meia-noite na Califórnia (5h ou 6h de Brasília) — Google/Gemini
#   None       = o serviço não diz; aí o "usado" é contado por dia (UTC) e zera_em fica vazio
COTAS = {
    "gemini": {"nome": "Texto (Gemini)", "unidade": "pedidos", "limite": None, "zera": "pacifico"},
    "voz": {"nome": "Voz (Gemini TTS)", "unidade": "pedidos", "limite": None, "zera": "pacifico"},
    "groq": {"nome": "IA reserva (Groq)", "unidade": "pedidos", "limite": 1000, "zera": None},  # 1.000/dia por modelo
}

CONFIG = {
    "arquivo": RAIZ / "dados" / "cotas.json",
    "rodada": RAIZ / ".cotas-rodada.json",
    "ligado": True,  # os testes desligam
}
USO = {}           # o que ESTE programa usou: {"gemini": {"usado", "esgotada_em", "conta"}, ...}
PRODUCAO = {}      # resultado desta rodada: {"ok": True} ou {"ok": False, "erro": "..."}
_gancho = [False]


def apelido(servico: str, segredo: str | None) -> str:
    """'gemini-3fa9c1': mesma chave → mesmo apelido; o apelido não revela a chave."""
    if not segredo:
        return servico + "-sem-chave"
    return servico + "-" + hashlib.sha256(("vigia:" + str(segredo)).encode()).hexdigest()[:6]


def eh_cota_diaria_google(texto: str) -> bool:
    """429 do Google: só conta como esgotada a cota do DIA ("PerDay"/"per_day"); a por minuto passa sozinha."""
    return bool(re.search(r"per_?day|per day", str(texto), re.I))


def eh_cota_diaria_groq(texto: str) -> bool:
    """429 do Groq que fala do limite por dia (RPD = pedidos, TPD = tokens)."""
    return bool(re.search(r"per day|\(RPD\)|\(TPD\)", str(texto), re.I))


def _agora_iso(agora: datetime | None = None) -> str:
    agora = agora or datetime.now(timezone.utc)
    return agora.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _ligar_gancho():
    if not _gancho[0]:
        _gancho[0] = True
        atexit.register(guardar_rodada)  # roda no fim, até com sys.exit


def _registro(chave: str, conta: str | None) -> dict:
    if chave not in COTAS:
        raise ValueError("cota desconhecida: " + chave)
    u = USO.setdefault(chave, {"usado": 0, "esgotada_em": None, "conta": None})
    if conta:
        u["conta"] = conta
    _ligar_gancho()
    return u


def contar(chave: str, qtd: int = 1, conta: str | None = None):
    """Anota uso: contar("gemini", 1, apelido("gemini", chave))."""
    _registro(chave, conta)["usado"] += qtd


def esgotou(chave: str, conta: str | None = None, agora: datetime | None = None):
    """O serviço respondeu que a cota do dia acabou."""
    _registro(chave, conta)["esgotada_em"] = _agora_iso(agora)


def producao(ok: bool, erro: str = ""):
    """Resultado da rodada do canal: producao(True) quando terminou bem; producao(False, motivo) quando falhou."""
    PRODUCAO.clear()
    PRODUCAO.update({"ok": True} if ok else {"ok": False, "erro": str(erro)})
    _ligar_gancho()


# ------------------------------------------------------------------ juntar rodadas (vários programas no mesmo workflow)
def somar_rodada(a: dict | None, b: dict | None) -> dict:
    """Junta dois temporários {"uso": {...}, "producao": {...}}; a produção que vale é a mais recente (b)."""
    s = json.loads(json.dumps(a or {}))
    uso = s.setdefault("uso", {})
    for k, u in ((b or {}).get("uso") or {}).items():
        x = uso.setdefault(k, {"usado": 0, "esgotada_em": None, "conta": None})
        x["usado"] = (x.get("usado") or 0) + (u.get("usado") or 0)
        if u.get("esgotada_em") and (not x.get("esgotada_em") or u["esgotada_em"] > x["esgotada_em"]):
            x["esgotada_em"] = u["esgotada_em"]
        if u.get("conta"):
            x["conta"] = u["conta"]
    if (b or {}).get("producao"):
        s["producao"] = b["producao"]
    return s


def _ler_json(arq: Path, padrao):
    try:
        return json.loads(Path(arq).read_text(encoding="utf-8"))
    except Exception:
        return padrao


def guardar_rodada():
    """Fim do programa: guarda uso e produção no temporário (o passo "Salvar cotas" lê depois)."""
    if not CONFIG["ligado"] or (not USO and not PRODUCAO):
        return
    try:
        junto = somar_rodada(_ler_json(CONFIG["rodada"], {}), {"uso": USO, "producao": dict(PRODUCAO) or None})
        Path(CONFIG["rodada"]).write_text(json.dumps(junto, ensure_ascii=False), encoding="utf-8")
        USO.clear()
        PRODUCAO.clear()
    except Exception as e:
        print(f"[Cotas] não consegui guardar o uso da rodada ({e})")


# ------------------------------------------------------------------ datas de "zera"
def _horas_atras_california(d: date) -> int:
    """Quantas horas a Califórnia está atrás do UTC: 7 no horário de verão de lá (2º domingo de março ao
    1º domingo de novembro), 8 no resto do ano. Feito à mão para não depender do pacote tzdata no Windows."""
    marco = date(d.year, 3, 8)
    inicio = marco + timedelta(days=(6 - marco.weekday()) % 7)
    novembro = date(d.year, 11, 1)
    fim = novembro + timedelta(days=(6 - novembro.weekday()) % 7)
    return 7 if inicio <= d < fim else 8


def zera_em(tipo: str | None, agora: datetime) -> str | None:
    if tipo == "utc":
        d = agora.astimezone(timezone.utc).date() + timedelta(days=1)
        return _agora_iso(datetime(d.year, d.month, d.day, tzinfo=timezone.utc))
    if tipo == "pacifico":
        utc = agora.astimezone(timezone.utc)
        local = utc - timedelta(hours=_horas_atras_california(utc.date()))
        d = local.date() + timedelta(days=1)  # meia-noite seguinte lá
        return _agora_iso(datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(hours=_horas_atras_california(d)))
    if tipo == "mes":
        a = agora.astimezone(timezone.utc)
        return _agora_iso(datetime(a.year + (a.month == 12), a.month % 12 + 1, 1, tzinfo=timezone.utc))
    return None


def limpar_erro(texto) -> str:
    """Erro curto e sem segredo: tira chave de endereço, qualquer sequência longa que pareça chave, e corta em 120."""
    t = str(texto or "")
    t = re.sub(r"([?&](key|token|api_key)=)[^&\s]+", r"\1…", t, flags=re.I)
    t = re.sub(r"(Bearer\s+)\S+", r"\1…", t, flags=re.I)
    t = re.sub(r"[A-Za-z0-9_\-]{24,}", "…", t)
    return " ".join(t.split())[:120]


def _ms(iso: str) -> float:
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()


def mesclar(anterior: dict | None, uso: dict | None, resultado: dict | None, agora: datetime, defs: dict = COTAS) -> dict:
    """Junta o arquivo antigo com a rodada (puro: é o que os testes conferem)."""
    anterior = anterior if isinstance(anterior, dict) else {}
    uso = uso or {}
    antigas = {q.get("nome"): q for q in anterior.get("cotas") or [] if isinstance(q, dict)}
    hoje = _agora_iso(agora)[:10]
    cotas = []
    for chave, d in defs.items():
        a, u = antigas.get(d["nome"]), uso.get(chave)
        if not a and not u:
            continue  # cota que este robô nunca usou não aparece
        usado = (a or {}).get("usado") or 0
        if a:
            if a.get("zera_em"):
                zerou = agora.timestamp() >= _ms(a["zera_em"])
            else:
                zerou = str(anterior.get("atualizado_em") or "")[:10] != hoje
            if zerou:
                usado = 0
        if u:
            usado += u.get("usado") or 0
        cotas.append({"nome": d["nome"], "usado": usado, "limite": d["limite"], "unidade": d["unidade"],
                      "zera_em": zera_em(d["zera"], agora),
                      "esgotada_em": (u or {}).get("esgotada_em") or (a or {}).get("esgotada_em"),
                      "conta": (u or {}).get("conta") or (a or {}).get("conta")})
    p = {"ultima_ok": None, "falhas_seguidas": 0, "ultimo_erro": ""}
    p.update(anterior.get("producao") or {})
    if resultado and resultado.get("ok"):
        p.update({"ultima_ok": _agora_iso(agora), "falhas_seguidas": 0, "ultimo_erro": ""})
    elif resultado:
        p.update({"falhas_seguidas": (p.get("falhas_seguidas") or 0) + 1,
                  "ultimo_erro": limpar_erro(resultado.get("erro")) or "erro sem mensagem"})
    return {"atualizado_em": _agora_iso(agora), "cotas": cotas, "producao": p}


def gravar(agora: datetime | None = None) -> dict | None:
    """`python src/cotas.py --gravar`: soma o temporário em dados/cotas.json. Devolve o novo conteúdo ou None."""
    rodada = _ler_json(CONFIG["rodada"], None)
    if not rodada or (not rodada.get("uso") and not rodada.get("producao")):
        return None
    novo = mesclar(_ler_json(CONFIG["arquivo"], {}), rodada.get("uso"), rodada.get("producao"),
                   agora or datetime.now(timezone.utc))
    arq = Path(CONFIG["arquivo"])
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(novo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    Path(CONFIG["rodada"]).unlink(missing_ok=True)
    return novo


if __name__ == "__main__" and "--gravar" in sys.argv:
    try:
        print("[Cotas] dados/cotas.json atualizado" if gravar() else "[Cotas] nada a gravar")
    except Exception as e:  # nunca derruba o workflow
        print(f"[Cotas] não consegui gravar ({e})")
