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
r = narracao.roteiro_video(VENTILADOR, "casa", modelo="troque")
confere("fonte regras", r["fonte"], "regras")
confere("gancho no modelo 'troque'", r["gancho"], "Troque o calorão... por isso")
confere("fala do gancho", r["falas"][0], "Troque o calorão, por isso!")
confere("destaque do gancho", r["destaque"], "isso")
confere("modelo guardado", r["modelo"], "troque")
confere("benefícios do nome", r["beneficios"][:2], ["6 pás", "Silencioso"])
verdade("2 a 3 benefícios", 2 <= len(r["beneficios"]) <= 3, str(r["beneficios"]))
confere("falas = gancho + benefícios + preço + chamada", len(r["falas"]), 1 + len(r["beneficios"]) + 2)
confere("preço por último", r["falas"][-2], "Na loja, 345 reais. Aqui, só 189 e 90!")
confere("chamada final", r["falas"][-1], "Comenta quero que eu te mando o link!")
verdade("não lê o título", all("Mondial" not in f for f in r["falas"]), str(r["falas"]))

r = narracao.roteiro_video(FONE, "tech", modelo="presente")
confere("gancho fone (presente)", r["gancho"], "POV: você encontrou o presente que seu namorado vai amar")
confere("POV não é falado", r["falas"][0], "Você encontrou o presente que seu namorado vai amar!")
verdade("sem 'Na loja' acima de 60%", "loja" not in r["preco"].lower(), r["preco"])
confere("preço sem referência", r["preco"], "Aqui, sai por só 40 e 19!")
verdade("bluetooth do nome", "Bluetooth 5.4" in r["beneficios"], str(r["beneficios"]))

GENERICO = {"productName": "Coisa Genérica XPTO", "priceMin": 1_000_000, "priceDiscountRate": 0.2}
r = narracao.roteiro_video(GENERICO, "pet", modelo="nao_vejam")
confere("gancho do nicho", r["gancho"], "Que seu cachorro não veja isso 😱")
confere("infantil: as crianças", narracao.gancho_regras({"productName": "Boneca infantil"}, "casa", "nao_vejam"),
        "Que as crianças não vejam isso 😱")
verdade("'troque' só quando sabe o que troca", "troque" not in narracao.modelos_possiveis(GENERICO))
verdade("'troque' para air fryer", "troque" in narracao.modelos_possiveis({"productName": "Air Fryer 4L"}))
verdade("completa 2 benefícios", len(r["beneficios"]) >= 2, str(r["beneficios"]))
confere("centavos curtos", narracao.fala_preco({"priceMin": 3_703_000, "priceDiscountRate": 0.47}),
        "Na loja, 70 reais. Aqui, só 37 reais e 3 centavos!")

# --- modelos de gancho: os 6 do pedido, rodízio sem repetir o anterior
confere("6 modelos", [m["id"] for m in narracao.MODELOS_GANCHO],
        ["porcaria", "doido", "presente", "troque", "nao_vejam", "julguei"])
import random  # noqa: E402
rng = random.Random(7)
anterior = None
for _ in range(60):
    m = narracao.escolher_modelo(VENTILADOR, anterior, rng)
    verdade("nunca repete o modelo anterior", m != anterior, f"{m} depois de {anterior}")
    anterior = m
usados = {narracao.escolher_modelo(VENTILADOR, None, random.Random(i)) for i in range(80)}
confere("rodízio usa todos os modelos", usados, {m["id"] for m in narracao.MODELOS_GANCHO})
for m in narracao.MODELOS_GANCHO:
    g = narracao.gancho_regras(VENTILADOR, "casa", m["id"])
    verdade(f"modelo {m['id']} sem número/preço", not any(c.isdigit() for c in g) and "R$" not in g, g)
    verdade(f"modelo {m['id']} cabe", len(g) <= narracao.GANCHO_MAX, g)
    verdade(f"modelo {m['id']} tem a palavra destacada",
            narracao.destaque_do_gancho(g, m["id"]) == m["destaque"], g)
confere("descrição por regras", narracao.descricao_regras(VENTILADOR, ["6 pás", "Silencioso"]),
        "Ventilador de Mesa Mondial: 6 pás e silencioso.\nAchei e precisava te mostrar.")
verdade("palavras-chave", narracao.palavras_regras(dict(VENTILADOR, fonte="shopee"), "casa")[:3] ==
        ["achadinhos", "shopee", "ventilador"], str(narracao.palavras_regras(dict(VENTILADOR, fonte="shopee"), "casa")))

# --- resposta do Gemini: validação
ok = narracao.validar_roteiro_ia({"gancho": "Troque o calor... por isso", "beneficios": ["6 pás", "Turbo", "Silencioso"],
                                  "descricao": "Ventilador forte e silencioso.", "palavras": ["achadinhos", "casa", "ventilador"]},
                                 VENTILADOR, "troque")
confere("ia válida", ok, {"gancho": "Troque o calor... por isso", "beneficios": ["6 pás", "Turbo", "Silencioso"],
                          "descricao": "Ventilador forte e silencioso.", "palavras": ["achadinhos", "casa", "ventilador"]})
confere("fugiu do modelo recusa",
        narracao.validar_roteiro_ia({"gancho": "Calor te derrubando?", "beneficios": ["6 pás", "Turbo"]},
                                    VENTILADOR, "doido"), None)
confere("lacuna sem preencher recusa",
        narracao.validar_roteiro_ia({"gancho": "POV: você encontrou o presente que {pessoa} vai amar",
                                     "beneficios": ["6 pás", "Turbo"]}, VENTILADOR, "presente"), None)
ok = narracao.validar_roteiro_ia({"gancho": "Julguei antes, mas agora não vivo sem", "beneficios": ["6 pás", "Turbo"],
                                  "descricao": "Só R$ 10!", "palavras": "x"}, VENTILADOR, "julguei")
verdade("descrição com preço e palavras ruins ficam de fora", "descricao" not in ok and "palavras" not in ok, str(ok))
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
    pedidos = []

    def falso(*a, **k):
        pedidos.append(a[3]["contents"][0]["parts"][0]["text"])
        return Resp('{"gancho": "Me chamaram de doido por comprar, agora todo mundo pede o link", '
                    '"beneficios": ["6 pás", "Modo turbo", "Bem silencioso"], '
                    '"descricao": "Ventilador de mesa que gela e não faz barulho.", '
                    '"palavras": ["achadinhos", "ventilador", "casa", "calor"]}')
    classificador._post = falso
    r = narracao.roteiro_video(VENTILADOR, "casa", modelo="doido")
    confere("fonte ia", r["fonte"], "ia")
    verdade("pedido leva o modelo", "MODELO DE GANCHO: Me chamaram de doido" in pedidos[-1], pedidos[-1][-300:])
    confere("descrição ia", r["descricao"], "Ventilador de mesa que gela e não faz barulho.")
    confere("destaque ia", r["destaque"], "doido")
    confere("benefícios ia", r["beneficios"], ["6 pás", "Modo turbo", "Bem silencioso"])
    verdade("preço sempre do código", "189 e 90" in r["preco"], r["preco"])
    classificador._post = lambda *a, **k: Resp('{"gancho": "Por R$ 10?", "beneficios": []}')
    r = narracao.roteiro_video(VENTILADOR, "casa", modelo="julguei")
    confere("ia fora das regras → regras", r["fonte"], "regras")
    confere("regras no mesmo modelo", r["gancho"], "Julguei antes, mas depois que testei não vivo mais sem")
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
