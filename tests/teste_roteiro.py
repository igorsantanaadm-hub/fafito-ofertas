"""
Testes do roteiro do "achado único" (src/narracao.py), do tempo das cenas, das áreas seguras
e do loop do vídeo (src/video_oferta.py). Roda SEM internet e SEM chaves:
  python tests/teste_roteiro.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ.pop("GEMINI_API_KEY", None)

from PIL import Image, ImageChops, ImageDraw, ImageStat  # noqa: E402

import classificador  # noqa: E402
import identidade as idv  # noqa: E402
import narracao  # noqa: E402
import top5  # noqa: E402
import video_oferta as vo  # noqa: E402

falhas = []


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperado {esperado!r}, veio {obtido!r}")


def verdade(nome, cond, detalhe=""):
    if not cond:
        falhas.append(f"{nome} {detalhe}".strip())


VENTILADOR = {"itemId": "v1", "productName": "Ventilador de Mesa Mondial 40cm 6 Pás Turbo Silencioso",
              "priceMin": 18_990_000, "priceDiscountRate": 0.45}
FONE = {"itemId": "f1", "productName": "Fones de Ouvido Sem Fio Lenovo LP40 Pro Bluetooth 5.4 TWS",
        "priceMin": 4_019_000, "priceDiscountRate": 0.64, "_chamada": "PRA CORRER SEM O FONE CAIR 🎧"}

# --- preço no padrão brasileiro
confere("reais milhar", idv.reais(1197.14), "R$ 1.197,14")
confere("reais centavos", idv.reais(0.5), "R$ 0,50")
confere("reais milhão", idv.reais(1_000_000), "R$ 1.000.000,00")
confere("reais arredonda", idv.reais(19.999), "R$ 20,00")

# --- "Na loja"/"De" só com desconto crível (até 60%)
verdade("ref 45%", abs(idv.preco_referencia(VENTILADOR) - 189.9 / 0.55) < 0.01)
confere("ref 64% some", idv.preco_referencia(FONE), None)
confere("ref 60% fica", idv.preco_referencia(dict(VENTILADOR, priceDiscountRate=0.6)) is not None, True)
confere("ref sem desconto", idv.preco_referencia(dict(VENTILADOR, priceDiscountRate=0)), None)
confere("ref 100%", idv.preco_referencia(dict(VENTILADOR, priceDiscountRate=1.0)), None)

# --- roteiro por regras (sem chave do Gemini)
r = narracao.roteiro_video(VENTILADOR, "casa")
confere("fonte regras", r["fonte"], "regras")
confere("gancho = problema", r["gancho"], "Tá derretendo de calor?")
confere("benefícios do nome", r["beneficios"][:2], ["6 pás", "Silencioso"])
verdade("2 a 3 benefícios", 2 <= len(r["beneficios"]) <= 3, str(r["beneficios"]))
confere("falas = gancho + benefícios + preço + chamada", len(r["falas"]), 1 + len(r["beneficios"]) + 2)
confere("preço por último", r["falas"][-2], "Na loja, 345 reais. Aqui, só 189 e 90!")
confere("chamada final", r["falas"][-1], "Salva pra não perder. Link na bio!")
verdade("não lê o título", all("Mondial" not in f for f in r["falas"]), str(r["falas"]))

r = narracao.roteiro_video(FONE, "tech")
confere("gancho fone", r["gancho"], "Cansou de fone ruim?")
verdade("sem 'Na loja' acima de 60%", "loja" not in r["preco"].lower(), r["preco"])
confere("preço sem referência", r["preco"], "Aqui, sai por só 40 e 19!")
verdade("bluetooth do nome", "Bluetooth 5.4" in r["beneficios"], str(r["beneficios"]))

r = narracao.roteiro_video({"productName": "Coisa Genérica XPTO", "priceMin": 1_000_000, "priceDiscountRate": 0.2},
                           "pet")
confere("gancho do nicho", r["gancho"], "Seu pet merece um mimo?")
verdade("completa 2 benefícios", len(r["beneficios"]) >= 2, str(r["beneficios"]))
confere("centavos curtos", narracao.fala_preco({"priceMin": 3_703_000, "priceDiscountRate": 0.47}),
        "Na loja, 70 reais. Aqui, só 37 reais e 3 centavos!")

# --- resposta do Gemini: validação
ok = narracao.validar_roteiro_ia({"gancho": "Calor te derrubando", "beneficios": ["6 pás", "Turbo", "Silencioso"]},
                                 VENTILADOR)
confere("ia válida", ok, {"gancho": "Calor te derrubando?", "beneficios": ["6 pás", "Turbo", "Silencioso"]})
ok = narracao.validar_roteiro_ia({"gancho": "Calor?", "beneficios": ["1500 W", "6 pás", "Turbo"]}, VENTILADOR)
confere("número inventado sai", ok["beneficios"], ["6 pás", "Turbo"])
confere("preço no gancho recusa",
        narracao.validar_roteiro_ia({"gancho": "Só R$ 189?", "beneficios": ["6 pás", "Turbo"]}, VENTILADOR), None)
confere("1 benefício só recusa",
        narracao.validar_roteiro_ia({"gancho": "Calor?", "beneficios": ["6 pás"]}, VENTILADOR), None)
confere("lixo recusa", narracao.validar_roteiro_ia(["x"], VENTILADOR), None)


# --- roteiro com o Gemini (resposta simulada, sem internet)
class Resp:
    def __init__(self, texto):
        self.texto = texto

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self.texto}]}}]}


original = classificador._post
try:
    os.environ["GEMINI_API_KEY"] = "teste"
    classificador._post = lambda *a, **k: Resp('{"gancho": "Tá derretendo de calor?", '
                                               '"beneficios": ["6 pás", "Modo turbo", "Bem silencioso"]}')
    r = narracao.roteiro_video(VENTILADOR, "casa")
    confere("fonte ia", r["fonte"], "ia")
    confere("benefícios ia", r["beneficios"], ["6 pás", "Modo turbo", "Bem silencioso"])
    verdade("preço sempre do código", "189 e 90" in r["preco"], r["preco"])
    classificador._post = lambda *a, **k: Resp('{"gancho": "Por R$ 10?", "beneficios": []}')
    confere("ia fora das regras → regras", narracao.roteiro_video(VENTILADOR, "casa")["fonte"], "regras")
    classificador._post = lambda *a, **k: None  # Gemini fora do ar
    confere("ia fora do ar → regras", narracao.roteiro_video(VENTILADOR, "casa")["fonte"], "regras")
finally:
    classificador._post = original
    os.environ.pop("GEMINI_API_KEY", None)

# --- tempo das cenas
confere("sem voz, 3 benefícios", vo.planejar(3), [0.0, 1.5, 3.0, 4.5, 6.0, 9.0, 12.0])
confere("sem voz, 2 benefícios", vo.planejar(2), [0.0, 1.5, 3.75, 6.0, 9.0, 12.0])
lim = vo.planejar(2, cortes_voz=[1.2, 2.0, 2.6, 5.0], fim_voz=7.0)
verdade("com voz curta: mínimo 10 s", lim[-1] == 10.0, str(lim))
verdade("cenas em ordem", all(b > a for a, b in zip(lim, lim[1:])), str(lim))
verdade("benefício não fica curto demais", all(b - a >= 0.99 for a, b in zip(lim[1:3], lim[2:4])), str(lim))
lim = vo.planejar(3, cortes_voz=[2.5, 5, 7.5, 10, 13], fim_voz=17)
confere("voz longa: máximo 14 s", lim[-1], 14.0)
verdade("voz longa: ordem", all(b > a for a, b in zip(lim, lim[1:])), str(lim))
verdade("acelera voz longa", 1.0 < vo._acelerar(15.0) <= 1.25, str(vo._acelerar(15.0)))
confere("não acelera voz curta", vo._acelerar(9.0), 1.0)
lim5 = top5.planejar(5)
verdade("top 5 sem voz entre 20 e 30 s", 20 <= lim5[-1] <= 30, str(lim5))

# --- áreas seguras e loop (foto de cor lisa: o fundo fica liso e qualquer texto aparece)
foto = Image.new("RGB", (800, 800), (200, 60, 60))
ImageDraw.Draw(foto).ellipse([200, 200, 600, 600], fill=(255, 255, 255))
p = dict(VENTILADOR, _canal="casa")
rot = narracao.roteiro_video(p, "casa")
lim = vo.planejar(len(rot["beneficios"]))
cena = vo.Cena(p, foto.convert("RGBA"), "casa", rot, lim)
fundo = cena.fundo.convert("RGB")


def sobra(quadro, caixa):
    """Quanto o quadro difere do fundo dentro da caixa (0 = nada desenhado ali)."""
    dif = ImageChops.difference(quadro.convert("RGB").crop(caixa), fundo.crop(caixa)).convert("L")
    return max(dif.getextrema())


base = (0, int(idv.A * 0.80), idv.L, idv.A)        # 20% de baixo
direita = (int(idv.L * 0.87), 0, idv.L, idv.A)     # ~15% da direita (com folga para sombra)
for t in (0.0, 0.7, 2.0, 3.6, 5.0, 6.4, 7.5, 8.8):
    q = cena.quadro(t)
    verdade(f"nada nos 20% de baixo em {t}s", sobra(q, base) < 12, f"(diferença {sobra(q, base)})")
    verdade(f"nada na direita em {t}s", sobra(q, direita) < 12, f"(diferença {sobra(q, direita)})")

primeiro = cena.quadro(0.0).convert("RGB")
ultimo = cena.quadro(lim[-1] - 1 / vo.FPS).convert("RGB")
def media_dif(a, b):
    return ImageStat.Stat(ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L")).mean[0]


dif = media_dif(primeiro, ultimo)
verdade("último quadro emenda no primeiro", dif < 6, f"(diferença média {dif:.1f})")
meio = cena.quadro(10.0).convert("RGB")
dif_meio = media_dif(primeiro, meio)
verdade("chamada final é diferente do gancho", dif_meio > 10, f"({dif_meio:.1f})")

# algo muda na tela a cada 1 a 2 s (benefícios e preço)
for a, b in ((1.6, 3.1), (3.1, 4.6), (4.6, 6.1), (6.1, 7.6)):
    d = media_dif(cena.quadro(a), cena.quadro(b))
    verdade(f"tela muda entre {a}s e {b}s", d > 3, f"({d:.1f})")

ev = cena.eventos()
verdade("plim no preço", any(nome == "plim" and lim[-3] <= t <= lim[-2] for t, nome in ev), str(ev))
confere("pop em cada benefício", sum(1 for _, n in ev if n == "pop"), len(rot["beneficios"]))

if falhas:
    print("FALHOU:\n" + "\n".join(falhas))
    sys.exit(1)
print("✅ testes do roteiro e do vídeo ok")
