"""Testes da conferência do link da bio (src/meta_diagnostico.py). SEM internet: python tests/teste_perfis.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from meta_diagnostico import conferir_link, links_do_texto  # noqa: E402

BASE = "https://fafito-busca.exemplo.workers.dev"
falhas = []
for link, esperado in [
    (BASE + "/bio?o=instagram", True),
    ("fafito-busca.exemplo.workers.dev/bio/?o=instagram", True),
    (BASE + "/?o=instagram", True),
    (BASE + "/bio", False),
    (BASE + "/bio?o=tiktok", False),
    (BASE + "/privacidade?o=instagram", False),
    ("https://t.me/fafitoofertas", False),
    ("", False),
]:
    if conferir_link(link, BASE, "instagram")[0] != esperado:
        falhas.append(f"{link!r}: esperava {esperado}")
if links_do_texto(f"Ofertas aqui: {BASE}/bio?o=youtube todo dia") != [BASE + "/bio?o=youtube"]:
    falhas.append("link no texto")
if falhas:
    print("FALHOU:\n" + "\n".join(falhas))
    sys.exit(1)
print("✅ testes da conferência dos perfis ok")
