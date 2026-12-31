"""
ritmo.py — Quando o canal Geral pode postar.

O cron do GitHub atrasa horas (a rodada das 20h30 já saiu às 00h35 e à 01h46). Por isso o horário não
depende dele: o workflow tenta a cada 15 minutos e estas regras decidem, pela hora real, se sai um post.
Os valores ficam em channels/geral/config.yml.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from conferir import visto_em

BRT = timezone(timedelta(hours=-3))
PADRAO = {"hora_inicio": 8, "hora_fim": 22, "minutos_entre_posts": 15, "max_posts_por_dia": 24,
          "max_rodadas_sem_nicho_dia": 3, "horas_entre_rodadas_sem_nicho": 4}


def _valor(cfg: dict, chave: str) -> float:
    valor = cfg.get(chave)
    return float(PADRAO[chave] if valor is None else valor)


def _data(texto) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def saiu_em(e: dict, agora: datetime) -> datetime | None:
    """Hora do post no log. A oferta postada à mão não grava postado_em: vale a hora do preço, que é a do post."""
    return _data(e.get("postado_em") or "") or visto_em(e.get("produto_data") or {}, "", agora)


ESPERA_CURTA = 90  # segundos


def segundos_que_faltam(cfg: dict, log: list, agora: datetime) -> float:
    """Quanto falta para o intervalo mínimo, se for pouco (até ESPERA_CURTA); senão 0. A oferta sai alguns
    segundos depois do começo da rodada: sem esta espera, a tentativa seguinte veria 14 min e 50 s e
    perderia a vez."""
    horas = [h for h in (saiu_em(e, agora) for e in log) if h]
    if not horas:
        return 0
    falta = _valor(cfg, "minutos_entre_posts") * 60 - (agora - max(horas)).total_seconds()
    return falta if 0 < falta <= ESPERA_CURTA else 0


def motivo_para_esperar(cfg: dict, log: list, agora: datetime) -> str:
    """Por que não dá para postar agora; "" quando dá."""
    local = agora.astimezone(BRT)
    inicio, fim = _valor(cfg, "hora_inicio"), _valor(cfg, "hora_fim")
    if not inicio <= local.hour + local.minute / 60 < fim:
        return f"são {local:%Hh%M} em Brasília, fora da janela das {inicio:g}h às {fim:g}h"
    horas = [h for h in (saiu_em(e, agora) for e in log) if h]
    hoje = sum(h.astimezone(BRT).date() == local.date() for h in horas)
    if hoje >= _valor(cfg, "max_posts_por_dia"):
        return f"já saíram {hoje} ofertas hoje (limite de {_valor(cfg, 'max_posts_por_dia'):g})"
    if horas:
        minutos = (agora - max(horas)).total_seconds() / 60
        if minutos < _valor(cfg, "minutos_entre_posts"):
            return f"a última saiu há {max(minutos, 0):.0f} min (mínimo de {_valor(cfg, 'minutos_entre_posts'):g})"
    return ""


# ---------------------------------------------------------------- rodadas que chamam a IA (ofertas sem nicho)

def ler_estado(caminho: Path) -> dict:
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def _rodadas(estado: dict) -> list:
    return [h for h in (_data(x) for x in estado.get("rodadas_sem_nicho") or []) if h]


def vez_do_sem_nicho(cfg: dict, estado: dict, agora: datetime) -> bool:
    """Até 3 rodadas por dia, espalhadas: a IA tem cota grátis, dividida com os canais de nicho."""
    rodadas = _rodadas(estado)
    hoje = sum(h.astimezone(BRT).date() == agora.astimezone(BRT).date() for h in rodadas)
    if hoje >= _valor(cfg, "max_rodadas_sem_nicho_dia"):
        return False
    return not rodadas or agora - max(rodadas) >= timedelta(hours=_valor(cfg, "horas_entre_rodadas_sem_nicho"))


def anotar_sem_nicho(caminho: Path, agora: datetime) -> None:
    """Grava a rodada ANTES de chamar a IA: se o programa cair no meio, ela conta do mesmo jeito."""
    estado = ler_estado(caminho)
    recentes = [h for h in _rodadas(estado) if agora - h < timedelta(days=2)] + [agora]
    estado["rodadas_sem_nicho"] = [h.astimezone(timezone.utc).isoformat(timespec="seconds") for h in recentes]
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(estado, indent=2) + "\n", encoding="utf-8")
