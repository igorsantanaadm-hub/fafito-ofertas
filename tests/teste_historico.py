"""
Testes do histórico de preço (src/historico.py). Rodam SEM internet e SEM chaves:
  python tests/teste_historico.py
"""

import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import historico as h  # noqa: E402
from curator import calcular_score  # noqa: E402
from publisher import formatar_mensagem  # noqa: E402

falhas = []
HOJE = date(2026, 12, 27)


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperava {esperado!r}, veio {obtido!r}")


def prod(preco, item="a", desconto=0.5, **extra):
    return {"itemId": item, "productName": "Fone", "priceMin": round(preco * 100_000),
            "priceDiscountRate": desconto, "ratingStar": 4.9, "sales": 50, "freeShipping": False,
            "fonte": "aliexpress", "offerLink": "https://exemplo", "productLink": "https://exemplo", **extra}


def leituras(*pares):
    return [[(HOJE - timedelta(days=d)).isoformat(), round(v * 100)] for d, v in pares]


firme = leituras((10, 100), (6, 100), (2, 90))
confere("resumo", h.resumir(firme, HOJE), {"dias": 10, "menor": 9000, "comum": 10000})
confere("poucas leituras", h.resumir(leituras((10, 100), (2, 90)), HOJE), None)
confere("poucos dias", h.resumir(leituras((6, 100), (4, 90), (2, 90)), HOJE), None)
confere("a leitura de hoje não conta", h.resumir(leituras((10, 100), (2, 90), (0, 50)), HOJE), None)

r = h.resumir(firme, HOJE)
confere("preço de sempre com 50% OFF", h.julgar(prod(100), r), "enfeite")
confere("preço de sempre sem desconto anunciado", h.julgar(prod(100, desconto=0), r), "")
confere("um pouco abaixo do comum", h.julgar(prod(93), r), "")
confere("menor preço", h.julgar(prod(80), r), "menor")
confere("sem histórico", h.julgar(prod(100), None), "")
confere("sem preço", h.julgar(prod(0), r), "")
sempre90 = h.resumir(leituras((10, 90), (6, 90), (2, 90)), HOJE)
confere("empate com o preço de sempre não é menor preço", h.julgar(prod(90), sempre90), "enfeite")
confere("Amazon de post do Telegram nunca é enfeite",
        h.julgar(prod(90, fonte="amazon", _origem_tg="canal/1"), sempre90), "")

bom = prod(80)
antes = calcular_score(bom)
confere("post sem histórico não fala de menor preço", "Menor preço" in formatar_mensagem(bom), False)
h.marcar([bom], {"dia": "", "produtos": {"a": firme}}, HOJE)
confere("menor preço sobe a nota", calcular_score(bom) > antes, True)
confere("menor preço aparece no post", "📉 *Menor preço que vimos em 10 dias*" in formatar_mensagem(bom), True)

with tempfile.TemporaryDirectory() as tmp:
    arq = Path(tmp) / "precos.json"
    # 8 dias seguidos a R$ 100: nos primeiros nada muda, depois o "50% OFF" é enfeite
    saiu = [len(h.aplicar([prod(100)], arq, 25, hoje=HOJE + timedelta(days=d))) for d in range(9)]
    confere("enfeite só depois de 7 dias", saiu, [1] * 7 + [0, 0])
    fim = HOJE + timedelta(days=8)
    confere("uma leitura por dia", len(h.carregar(arq)["produtos"]["a"]), 9)
    texto = arq.read_text(encoding="utf-8")
    h.aplicar([prod(10), prod(5, "b")], arq, 25, hoje=fim)
    confere("segunda rodada do dia não grava", arq.read_text(encoding="utf-8"), texto)
    # sem desconto: o conhecido é anotado, o novo não entra
    h.aplicar([prod(200, desconto=0), prod(50, "c", desconto=0)], arq, 25, hoje=fim + timedelta(days=1))
    d = h.carregar(arq)["produtos"]
    confere("conhecido sem desconto também é anotado", (d["a"][-1][1], "c" in d), (20000, False))
    arq.write_text("{quebrado", encoding="utf-8")
    confere("arquivo ilegível não para o canal", len(h.aplicar([prod(100)], arq, 25, hoje=HOJE)), 1)

dados = {"dia": "", "produtos": {"velho": leituras((11, 10)), "firme": leituras((44, 9), (43, 9), (42, 9)),
                                 "sumiu": leituras((50, 9), (49, 9), (46, 9))}}
h.anotar([prod(30, "n"), prod(20, "n")], dados, HOJE)
confere("limpeza", sorted(dados["produtos"]), ["firme", "n"])
confere("repetido na mesma rodada: vale o menor", dados["produtos"]["n"][0][1], 2000)
h.MAX_PRODUTOS = 3
h.anotar([prod(1, "x"), prod(1, "y"), prod(1, "n")], dados, HOJE + timedelta(days=1))
confere("limite de produtos", sorted(dados["produtos"]), ["firme", "n", "x"])

if falhas:
    print("FALHOU:\n" + "\n".join(falhas))
    sys.exit(1)
print("✅ testes do histórico de preço ok")
