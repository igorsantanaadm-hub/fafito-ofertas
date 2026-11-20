"""
testar_classificador.py — Mede o classificador de IA na bateria de casos
(tests/casos_nicho.py) sem postar nada. Roda pelo workflow "Testar classificador".

Mostra, por canal, quantos a IA acertou, quantos os filtros de palavras
acertam e quantos a combinação (palavras E IA) acerta.
"""

import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).parent.parent
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "tests"))

from classificador import classificar, MODELO  # noqa: E402
from curator import termo_recusado  # noqa: E402
from casos_nicho import CASOS  # noqa: E402


def passa_palavras(nome: str, cfg: dict) -> bool:
    if termo_recusado(nome, cfg.get("recusados") or []):
        return False
    exig = cfg.get("exigidos")
    return not exig or bool(termo_recusado(nome, exig))


tot = {"ia": 0, "palavras": 0, "juntos": 0, "n": 0}
falhou = 0
print(f"Modelo: {MODELO}\n")
for canal, casos in CASOS.items():
    cfg = yaml.safe_load(open(RAIZ / f"channels/{canal}/config.yml", encoding="utf-8"))
    nomes = [n for n, _ in casos]
    ia = classificar(cfg["channel_name"], cfg.get("termos") or [], nomes)
    if ia is None:
        print(f"❌ {canal}: classificador não respondeu")
        falhou += 1
        continue
    acertos = {"ia": 0, "palavras": 0, "juntos": 0}
    erros_ia = []
    for (nome, deve), voto in zip(casos, ia):
        pal = passa_palavras(nome, cfg)
        acertos["ia"] += voto == bool(deve)
        acertos["palavras"] += pal == bool(deve)
        acertos["juntos"] += (pal and voto) == bool(deve)
        if voto != bool(deve):
            erros_ia.append(f"      IA {'aprovou' if voto else 'barrou'}: {nome}")
    n = len(casos)
    for k in acertos:
        tot[k] += acertos[k]
    tot["n"] += n
    print(f"{canal:11} IA {acertos['ia']}/{n} | palavras {acertos['palavras']}/{n} | juntos {acertos['juntos']}/{n}")
    print("\n".join(erros_ia))

n = tot["n"] or 1
print(f"\nTOTAL ({tot['n']} casos): IA {tot['ia']} ({tot['ia'] * 100 // n}%) | "
      f"palavras {tot['palavras']} ({tot['palavras'] * 100 // n}%) | "
      f"juntos {tot['juntos']} ({tot['juntos'] * 100 // n}%)")
if falhou:
    sys.exit(1)
