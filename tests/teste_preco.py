"""
Teste do preço no post do Telegram (src/publisher.py). Roda SEM internet e SEM chaves:
  python tests/teste_preco.py
Caso real (10/12/2026): a loja mandou desconto de 100% em quadrinhos e o post falhava
com "float division by zero" ao calcular o preço "De".
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from publisher import formatar_mensagem  # noqa: E402

base = {"productName": "Revista em Quadrinhos", "priceMin": 1990000,
        "offerLink": "https://exemplo", "productLink": "https://exemplo"}
falhas = []

# Desconto impossível (100% ou mais) ou ausente: posta só o preço, sem "De"
for taxa in (1.0, 1.5, 0, None, -0.2):
    texto = formatar_mensagem(dict(base, priceDiscountRate=taxa), botao=True)
    if "De:" in texto or "Por: *R$ 19\\.90*" not in texto:
        falhas.append(f"desconto {taxa}: {texto!r}")

# Desconto normal: mostra "De" e a porcentagem
texto = formatar_mensagem(dict(base, priceDiscountRate=0.3), botao=True)
if "De: ~R$ 28\\.43~" not in texto or "30% OFF" not in texto:
    falhas.append(f"desconto 0.3: {texto!r}")

if falhas:
    print("FALHOU:\n" + "\n".join(falhas))
    sys.exit(1)
print("ok: preço com desconto de 0%, 30% e 100% formatado sem erro")
