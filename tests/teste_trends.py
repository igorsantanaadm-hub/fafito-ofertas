"""
Testes dos vídeos de trends (assuntos, estilo, roteiro e desenho). Roda SEM internet (precisa do ffmpeg):
  python tests/teste_trends.py            # com uma pasta no fim, guarda um vídeo de exemplo por formato
"""

import copy
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from PIL import Image  # noqa: E402

import cotas  # noqa: E402
import trends  # noqa: E402
import trends_estilo as est  # noqa: E402
import trends_fontes as fon  # noqa: E402
import trends_video as vid  # noqa: E402

cotas.CONFIG["ligado"] = False
falhas = []


def confere(nome, obtido, esperado=True):
    if obtido != esperado:
        falhas.append(f"{nome}: esperado {esperado!r}, veio {obtido!r}")


# ------------------------------------------------ fontes
def _item(titulo, volume, *manchetes):
    n = "".join(f"<ht:news_item><ht:news_item_title>{m}</ht:news_item_title><ht:news_item_url>https://x.com/{i}"
                f"</ht:news_item_url><ht:news_item_source>Jornal</ht:news_item_source></ht:news_item>"
                for i, m in enumerate(manchetes))
    return f"<item><title>{titulo}</title><ht:approx_traffic>{volume}</ht:approx_traffic>{n}</item>"


XML = ('<rss xmlns:ht="https://trends.google.com/trending/rss"><channel>'
       + _item("xbox game pass", "2.000+", "Game Pass ganha 12 jogos em janeiro", "Veja os jogos que saem")
       + _item("sem manchete", "9000+") + _item("ator famoso", "5000+", "Morre ator famoso", "Velório será hoje")
       + "</channel></rss>").encode()
g = fon.ler_google(XML)
confere("volume", g[0]["volume"], 2000)
confere("manchetes", len(g[0]["fatos"]), 2)
confere("duração", [fon.segundos(x) for x in ("PT1M5S", "PT58S", "PT2H", "P0D", "")], [65, 58, 7200, 0, 0])


def yt(i, titulo, descricao="veja o que você não sabia sobre uma coisa do dia a dia " * 2, cat="24", dur="PT30S", views="1000000"):
    return {"id": i, "snippet": {"title": titulo, "description": descricao, "categoryId": cat, "channelTitle": "Canal"},
            "statistics": {"viewCount": views}, "contentDetails": {"duration": dur}}


y = fon.ler_youtube([yt("a", "Testei o Xbox Game Pass novo"), yt("b", "Clipe novo", cat="10"),
                     yt("c", "Receita viral de bolo"), yt("d", "Só título", "oi")])
juntos = fon.juntar(g, y, {"Reddit": ["alguém assina o xbox game pass?"]})
confere("assuntos", [a["titulo"] for a in juntos], ["xbox game pass", "Receita viral de bolo"])
confere("mesmo assunto em 3 redes", juntos[0]["redes"], ["Google Trends", "YouTube", "Reddit"])
confere("não repete", [a["titulo"] for a in fon.juntar(g, y, {}, {"xbox game pass"})][0], "Receita viral de bolo")
confere("português", [fon.em_portugues(x) for x in (
    {"title": "What's the tiny hole", "description": "It's a reset button, do it"}, {"title": "Você não vai crer que é bolo"},
    {"title": "Você não vai crer que é bolo", "defaultAudioLanguage": "es"}, {"title": "GOL", "defaultAudioLanguage": "pt-BR"})],
    [False, True, False, True])
confere("palavra solta não casa", fon.mesmo_assunto("bebê", "o bebê riu"), False)
confere("sensível", [fon.sensivel(x) for x in ("Morre cantor", "Lula fala hoje", "Resultado da Mega-Sena",
                                               "Receita de bolo", "Real Madrid vence", "Portugal")],
        [True, True, True, False, False, False])

# ------------------------------------------------ estilo
AGORA = datetime.now(timezone.utc).isoformat()


def an(formato, views=10 ** 6, em=AGORA, ritmo=2.0, texto="titulo"):
    return {"id": formato, "views": views, "formato": formato, "ritmo": ritmo, "texto": texto, "gancho": "g", "em": em}


confere("formato em alta vence", est.do_dia([an("quiz"), an("quiz"), an("lista")], [])["formato"], "quiz")
confere("não repete o formato", est.do_dia([an("quiz"), an("quiz")], ["quiz"])["formato"], "dilema")
confere("dança não vira formato", est.do_dia([an("outro")], [])["base"], "aprendido")
confere("análise velha não conta", est.do_dia([an("quiz", em="2020-01-01")] * 3, [])["formato"], "dilema")
feitos = []
for _ in range(8):
    feitos.append(est.do_dia([], feitos)["formato"])
confere("varia sem análise", len(set(feitos)) >= 3 and feitos.count("dilema") >= 2)
confere("vídeos para analisar", [v["id"] for v in est.escolher_videos(y, {"a"})], ["b", "c", "d"])
confere("resposta desalinhada", est.validar({"videos": [{"formato": "quiz"}]}, y[:2]), [])
confere("ritmo inválido", est.validar({"videos": [{"formato": "quiz", "ritmo": "x"}]}, y[:1])[0]["ritmo"], 2.5)

# ------------------------------------------------ roteiro
BASE = {"indice": 0, "gancho": "O Game Pass vai mudar em janeiro", "destaque": "janeiro",
        "cenas": [{"fala": "São 12 jogos novos chegando no catálogo, e tem coisa boa para todo mundo.", "tela": "12 jogos novos", "imagem": "game controller"},
                  {"fala": "Mas alguns títulos vão sair da lista, e pouca gente reparou nisso.", "tela": "Tem jogo saindo", "imagem": "living room"},
                  {"fala": "Então corre para terminar o que você começou antes que ele suma.", "tela": "Corre!", "imagem": "friends playing"}],
        "fechamento": "Qual você vai jogar primeiro?", "legenda": "Novidades no Game Pass.", "hashtags": ["#Xbox", "games"]}


def muda(**kw):
    d = copy.deepcopy(BASE)
    d.update(kw)
    return d


def motivo(d, formato="resumo"):
    return trends.validar_roteiro(d, juntos, formato)[1]


ok, _ = trends.validar_roteiro(BASE, juntos, "resumo")
confere("roteiro bom", bool(ok))
confere("hashtags", ok["hashtags"], ["xbox", "games"])
confere("número inventado", "99" in motivo(muda(gancho="São 99 jogos novos")))
confere("quantidade de itens pode", motivo(muda(gancho="3 novidades do Game Pass")), "")
confere("sensível no roteiro", motivo(muda(fechamento="Quem vai morrer? Assassinato!")), "tema sensível")
confere("índice", motivo(muda(indice=7)), "índice inválido")
confere("índice texto", motivo(muda(indice="0")), "índice inválido")
confere("desistiu", motivo({"indice": -1}), "nenhum assunto rende vídeo")
confere("sem resposta", motivo(None), "sem resposta da IA")
confere("cena torta", motivo(muda(cenas=["a", "b", "c"])), "cena vazia ou comprida demais")
DILEMA = muda(gancho="O sobrinho quebrou seu videogame: você cobra?", destaque="cobra", opcoes=["Cobro", "Deixo"],
              fechamento="E você, cobra ou deixa? Comenta!", legenda="Família e videogame não combinam.")
DILEMA["cenas"][0] = {"fala": "Você emprestou o videogame novo para o sobrinho, e ele voltou quebrado da festa.", "tela": "Você emprestou", "imagem": "x"}
curto = muda()
for c in curto["cenas"]:
    c["fala"] = "O ônibus passou."
confere("falas curtas demais", "curtas demais" in motivo(curto))
confere("dilema bom", motivo(DILEMA, "dilema"), "")
confere("dilema com número", "sem número" in motivo(BASE | {"opcoes": ["Sim", "Não"]}, "dilema"))
confere("dilema sem opções", motivo(DILEMA | {"opcoes": ["Sim"]}, "dilema"), "dilema sem as 2 opções")
confere("quiz sem opções", motivo(BASE, "quiz"), "quiz sem 3 opções e a certa")
confere("comparação sem lados", motivo(BASE, "comparacao"), "comparação sem dois lados")
estilo = {"formato": "resumo", "ritmo": 2.0, "texto": "legenda", "ganchos": [], "base": "análise"}
longo = dict(ok, legenda="x" * 400, assunto=dict(ok["assunto"], links=["https://x.com/" + "a" * 600] * 3))
confere("legenda cabe no Telegram", len(trends.mensagem(longo, estilo)) <= 1024)

# recusado no formato do dia → tenta de novo como resumo
respostas = [BASE, BASE]
trends.pedir_gemini = lambda *a, **k: respostas.pop(0)
confere("cai para resumo", trends.roteiro(juntos, dict(estilo, formato="quiz"))["formato"], "resumo")

# ------------------------------------------------ vídeo
confere("pedaços", [(g[i], len(g)) for _, g, i in vid.pedacos("Um dois três quatro. Cinco")],
        [("Um", 3), ("dois", 3), ("três", 3), ("quatro.", 1), ("Cinco", 1)])
confere("legenda não pula", len({vid.legenda(["Um", "dois", "três"], i, (250, 204, 21)).size for i in range(3)}), 1)
confere("visual", [vid.escolher_visual("dilema", ["bonecos"]), vid.escolher_visual("lista", ["bonecos"])], ["bonecos", "palco"])
confere("sem voz", vid.planejar(["a", "b c"]), [0.0, 2.2, 4.4])
pasta = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="teste-trends-"))
pasta.mkdir(parents=True, exist_ok=True)
FOTOS = [Image.linear_gradient("L").resize((900, 1400)).convert("RGB"),
         Image.radial_gradient("L").resize((1600, 900)).convert("RGB"), None]
QUADROS = []
for i in range(6):
    QUADROS.append(str(Path(tempfile.gettempdir()) / f"teste-trends-{i}.jpg"))
    Image.new("RGB", (720, 1280), (40 * i, 90, 160)).save(QUADROS[-1])
for formato in est.FORMATOS:
    d = copy.deepcopy(DILEMA) if formato == "dilema" else muda(lados=["Xbox", "PlayStation"])
    d["cenas"][0].update(opcoes=["12 jogos", "5 jogos", "30 jogos"], certa=0)
    rot, porque = trends.validar_roteiro(d, juntos, formato)
    confere(f"{formato}: roteiro", porque, "")
    e = dict(estilo, texto="titulo" if formato == "lista" else "legenda")
    fotos = [None] * 3 if formato == "curiosidade" else FOTOS
    # cena desenhada de mentira: 6 quadros por cena, o final vai e volta
    desenhos = [{"quadros": QUADROS, "laco": 4}] * 4 if formato == "dilema" else None
    destino = pasta / f"{formato}.mp4"
    if len(sys.argv) > 1:
        confere(f"{formato}: vídeo", vid.gerar(rot, e, str(destino), "@pagina", narrar=False, fotos=fotos, musica=False, desenhos=desenhos))
    else:  # rápido: um quadro por cena; o vídeo inteiro só num formato
        lim = vid.planejar([rot["gancho"], *(c["fala"] for c in rot["cenas"]), rot["fechamento"]])
        cena = vid.Cena(rot, e, lim, fotos, "@pagina", desenhos)
        for t in (*lim[:-1], *(x + 1.2 for x in lim[:-1]), lim[-1]):
            confere(f"{formato}: quadro {t}", cena.quadro(t).size, (1080, 1920))
        if formato == "quiz":
            confere("vídeo inteiro", vid.gerar(rot, e, str(destino), narrar=False, fotos=fotos, musica=False))
            confere("tem conteúdo", destino.stat().st_size > 50_000)

if falhas:
    print("FALHOU:\n- " + "\n- ".join(falhas))
    sys.exit(1)
print("teste_trends: tudo certo")
