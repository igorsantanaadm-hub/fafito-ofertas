"""
Testes do piloto de piada com IA (src/piada.py). Sem internet e sem chaves:
  python tests/teste_piada.py
"""

import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
for k in ("GEMINI_API_KEY", "ALERT_CHAT_ID"):
    os.environ.pop(k, None)

from PIL import Image, ImageDraw  # noqa: E402

import piada  # noqa: E402
from video_oferta import _ffmpeg, info_video  # noqa: E402

falhas = []


def verdade(nome, cond):
    print(("ok   " if cond else "ERRO ") + nome)
    if not cond:
        falhas.append(nome)


class Resp:
    def __init__(self, status=200, conteudo=b"", tipo="video/mp4"):
        self.status_code, self._c, self.headers = status, conteudo, {"Content-Type": tipo}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, _):
        yield self._c


def item(i, nome, quando="2026-12-20T10:00:00+00:00", **k):
    return {"itemId": i, "postado_em": quando, "produto_data": {"productName": nome, "imagem": "https://x/a.jpg", **k}}


AGORA = datetime(2026, 12, 25, tzinfo=timezone.utc)
log = [item("a", "Coleira Antipulgas para Cães"), item("b", "Cama Casinha para Gatos"),
       item("c", "Roupa de Halloween com Faca para Cães"), item("d", "Ração Úmida Gatos"),
       item("e", "Fantasia velha para Cães", "2026-11-01T10:00:00+00:00"), item("f", "Fantasia sem foto", imagem="")]
lista = piada.candidatos(log=log, agora=AGORA)
verdade("candidatos: só o que serve, do mais engraçado para o menos", [p["itemId"] for p in lista] == ["c", "b"])
verdade("candidatos: itemId escolhido vale mesmo antigo", [p["itemId"] for p in piada.candidatos("e", log, AGORA)] == ["e"])
verdade("candidatos: itemId de remédio não passa", piada.candidatos("a", log, AGORA) == [])

cenas = ["A dog walks proudly through a street market."] * 4
bom = {"produto": 2, "frase": "\"Amor, para de comprar besteira\"", "cenas": cenas}
ok = piada.validar(bom, lista)
verdade("validar: resposta boa", ok and ok[0]["itemId"] == "b" and ok[1]["frase"] == "Amor, para de comprar besteira")
for nome, muda in [("produto fora da lista", {"produto": 3}), ("produto zero", {"produto": 0}),
                   ("3 cenas", {"cenas": cenas[:3]}), ("preço na frase", {"frase": "Amor, isso custou R$ 50"}),
                   ("frase longa", {"frase": "a" * 61}), ("criança na cena", {"cenas": cenas[:3] + ["A child plays with the dog."]})]:
    verdade("validar recusa: " + nome, piada.validar({**bom, **muda}, lista) is None)
verdade("roteiro por regras passa nas próprias regras",
        all(piada.validar({"produto": 1, **{k: r[k] for k in ("frase", "cenas")}}, [p]) for p in lista
            for r in [piada.roteiro_regras(p)]))
verdade("regras: gato e cachorro", piada.roteiro_regras(lista[1])["frase"].endswith("gato")
        and piada.roteiro_regras(lista[0])["frase"].endswith("cachorro"))

foto = Image.new("RGBA", (800, 800), (255, 255, 255, 255))
ImageDraw.Draw(foto).ellipse([150, 150, 650, 650], fill=(200, 60, 40, 255))
rot = piada.roteiro_regras(lista[0])
verdade("texto para o app: 4 cenas marcadas e cabe numa mensagem", "[7.5-10s]" in piada.prompt_video(lista[0], rot)
        and len(piada.prompt_video(lista[0], rot)) < 4000)
passos = piada.passo_a_passo(lista[0], rot)
verdade("passo a passo: item e frase para copiar, cabe na legenda", "item: c\n" in passos and rot["frase"] in passos
        and len(passos) <= 1024)
ID = "1AbCdEfGhIjKlMnOp"
for link, certo in [(f"https://drive.google.com/file/d/{ID}/view?usp=sharing", ID), (f"https://drive.google.com/open?id={ID}", ID),
                    (f"https://exemplo.com/file/d/{ID}/view", None), (f"http://drive.google.com.x.com/file/d/{ID}", None)]:
    verdade("link do Drive: " + link[:45], piada.id_drive(link) == certo)
verdade("montar sem link ou sem item: mostra o uso", piada.main(["montar", "c"]) == 2 and piada.main(["montar"]) == 2)
verdade("frase digitada com preço é recusada", piada.main(["montar", "c", "x", "Amor, custou R$ 50"]) == 1)

with tempfile.TemporaryDirectory() as tmp:
    destino = os.path.join(tmp, "v.mp4")
    link = f"https://drive.google.com/file/d/{ID}/view"
    with mock.patch.object(piada.requests, "get", return_value=Resp(200, b"mp4")):
        piada.baixar_cenas(link, destino)
    verdade("baixa do Drive", Path(destino).read_bytes() == b"mp4")
    for nome, resp in [("arquivo não compartilhado", Resp(200, b"<html>", "text/html; charset=utf-8")),
                       ("404", Resp(404)), ("grande demais", Resp(200, b"0" * ((piada.MAX_MB << 20) + 1)))]:
        with mock.patch.object(piada.requests, "get", return_value=resp):
            try:
                piada.baixar_cenas(link, destino)
                erro = False
            except piada.ErroVideo:
                erro = True
        verdade("Drive, erro claro: " + nome, erro)

    # montagem de verdade: com e sem som nas cenas
    base = piada.cenas_de_ensaio(foto, os.path.join(tmp, "cenas.mp4"))
    com_som = os.path.join(tmp, "som.mp4")
    piada.subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-i", base, "-f", "lavfi", "-i", "sine=440",
                          "-c:v", "copy", "-c:a", "aac", "-shortest", com_som], check=True)
    for nome, arq in [("sem som", base), ("com som", com_som)]:
        saida = os.path.join(tmp, "final.mp4")
        piada.montar(arq, lista[0], rot, foto, saida)
        d, w, h = info_video(_ffmpeg(), saida)
        verdade(f"montagem {nome}: 1080x1920, 12,5 s, com trilha", (w, h) == (1080, 1920) and abs(d - 12.5) < 0.2
                and piada._tem_som(saida))

# trava do piloto: nem o código nem o workflow têm como publicar
codigo = (RAIZ / "src" / "piada.py").read_text(encoding="utf-8")
verdade("código não importa quem publica", not any(x in codigo for x in ("buffer_redes", "meta_redes", "publicar_e_avisar")))
verdade("custo zero: só o Gemini de texto, nenhum gerador de vídeo ou imagem", not any(
    x in codigo.lower() for x in ("omni", "veo-", "/interactions", "predictlongrunning", "-image", "pago_key")))
fluxo = (RAIZ / ".github" / "workflows" / "piloto-piada.yml").read_text(encoding="utf-8")
verdade("workflow: sem chaves das redes, sem agenda e só leitura", not any(
    x in fluxo for x in ("BUFFER", "META_TOKEN", "PAGO", "schedule:", "contents: write")))

print(f"\n{len(falhas)} falha(s)")
sys.exit(1 if falhas else 0)
