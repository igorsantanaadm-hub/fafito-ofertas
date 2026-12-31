"""
testar_classificador.py — Mede os classificadores na bateria de casos
(tests/casos_nicho.py) sem postar nada. Roda pelo workflow "Testar classificador".

Para cada método mostra, por canal, o acerto sozinho e o acerto junto com os
filtros de palavras (o produto só passa se os dois aprovarem).
"""

import sys
import time
from pathlib import Path

import yaml

RAIZ = Path(__file__).parent.parent
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "tests"))

from classificador import (classificar_gemini, classificar_gemini_reserva, classificar_groq,  # noqa: E402
                           GEMINI_MODELO, GEMINI_RESERVA, GROQ_MODELO)
from curator import termo_recusado  # noqa: E402
from casos_nicho import CASOS  # noqa: E402
from controle_nicho import CONTROLE  # noqa: E402


def passa_palavras(nome: str, cfg: dict) -> bool:
    if termo_recusado(nome, cfg.get("recusados") or []):
        return False
    exig = cfg.get("exigidos")
    return not exig or bool(termo_recusado(nome, exig))


def medir(titulo: str, fn, bateria=CASOS) -> None:
    print(f"\n==================== {titulo}")
    tot = {"so": 0, "palavras": 0, "juntos": 0, "n": 0}
    for canal, casos in bateria.items():
        caminho = RAIZ / f"channels/{canal}/config.yml"
        if not caminho.exists():
            print(f"{canal:11} canal removido, pulando")
            continue
        cfg = yaml.safe_load(caminho.read_text(encoding="utf-8"))
        nomes = [n for n, _ in casos]
        votos = fn(canal, nomes)
        time.sleep(7)  # respeita o limite por minuto do plano gratuito
        if votos is None:
            print(f"{canal:11} não respondeu (falta o secret GEMINI_API_KEY ou GROQ_API_KEY?)")
            sys.exit(1)
        a = {"so": 0, "palavras": 0, "juntos": 0}
        erros = []
        for (nome, deve), voto in zip(casos, votos):
            pal = passa_palavras(nome, cfg)
            a["so"] += voto == bool(deve)
            a["palavras"] += pal == bool(deve)
            a["juntos"] += (pal and voto) == bool(deve)
            if voto != bool(deve):
                erros.append(f"      {'aprovou' if voto else 'barrou'}: {nome}"
                             + ("   (palavras resolvem)" if pal == bool(deve) else ""))
        n = len(casos)
        for k in a:
            tot[k] += a[k]
        tot["n"] += n
        print(f"{canal:11} sozinho {a['so']}/{n} | palavras {a['palavras']}/{n} | juntos {a['juntos']}/{n}")
        print("\n".join(erros))
    n = tot["n"]
    print(f"\nTOTAL {titulo} ({n} casos): sozinho {tot['so']} ({tot['so'] * 100 // n}%) | "
          f"palavras {tot['palavras']} ({tot['palavras'] * 100 // n}%) | "
          f"juntos {tot['juntos']} ({tot['juntos'] * 100 // n}%)")


# Qual provedor medir: gemini (padrão), reserva (Gemini Flash) ou groq
METODOS = {
    "gemini": (f"GEMINI ({GEMINI_MODELO})", classificar_gemini),
    "reserva": (f"GEMINI RESERVA ({GEMINI_RESERVA})", classificar_gemini_reserva),
    "groq": (f"GROQ ({GROQ_MODELO})", classificar_groq),
}
titulo, fn = next((METODOS[a] for a in sys.argv[1:] if a in METODOS), METODOS["gemini"])

if "controle" not in sys.argv:
    medir(titulo, fn)
medir(f"{titulo} — CONTROLE (só produtos bons)", fn, CONTROLE)
