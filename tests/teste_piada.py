"""
Testes do piloto de piada com IA (src/piada.py). Sem internet, sem chaves e sem gasto:
  python tests/teste_piada.py
"""

import base64
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
for k in ("GEMINI_API_KEY", "GEMINI_PAGO_KEY", "ALERT_CHAT_ID"):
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
    def __init__(self, status=200, dados=None, conteudo=b""):
        self.status_code, self._d, self.content, self.text = status, dados, conteudo, str(dados)

    def json(self):
        return self._d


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
corpo = piada.corpo_pedido(piada.prompt_video(lista[0], rot), foto)
verdade("pedido: vertical, 10 s, 720p", corpo["response_format"] == {
    "type": "video", "aspect_ratio": "9:16", "resolution": "720p", "duration": "10s", "delivery": "uri"})
verdade("pedido: foto + texto com as 4 cenas marcadas", corpo["input"][0]["type"] == "image"
        and "[7.5-10s]" in corpo["input"][1]["text"])

with tempfile.TemporaryDirectory() as tmp:
    destino = os.path.join(tmp, "v.mp4")
    video = {"type": "video", "data": base64.b64encode(b"mp4").decode()}
    resposta = {"steps": [{"type": "thought", "content": [{"type": "thought"}]},
                          {"type": "model_output", "content": [video]}], "status": "completed"}
    with mock.patch.object(piada.requests, "post", return_value=Resp(200, resposta)) as post:
        piada.gerar_cenas(lista[0], rot, foto, "chave", destino)
    verdade("vídeo direto na resposta", Path(destino).read_bytes() == b"mp4" and post.call_count == 1)

    uri = {"steps": [{"type": "model_output", "content": [
        {"type": "video", "uri": "https://generativelanguage.googleapis.com/v1beta/files/abc-1:download?alt=media"}]}]}
    gets = [Resp(200, {"state": "PROCESSING"}), Resp(200, {"state": "ACTIVE"}), Resp(200, None, b"mp4-uri")]
    with mock.patch.object(piada.requests, "post", return_value=Resp(200, uri)), \
            mock.patch.object(piada.time, "sleep"), mock.patch.object(piada.requests, "get", side_effect=gets) as get:
        piada.gerar_cenas(lista[0], rot, foto, "chave", destino)
    verdade("vídeo por endereço: espera ficar pronto e baixa", Path(destino).read_bytes() == b"mp4-uri"
            and get.call_args.args[0].endswith("/files/abc-1:download"))

    for nome, efeito in [("429", {"return_value": Resp(429, {"error": {"message": "quota"}})}),
                         ("503", {"return_value": Resp(503, {"error": {"message": "busy"}})}),
                         ("conexão caiu", {"side_effect": piada.requests.ConnectionError()}),
                         ("sem vídeo (filtro)", {"return_value": Resp(200, {"steps": [], "status": "completed"})})]:
        with mock.patch.object(piada.requests, "post", **efeito) as post:
            try:
                piada.gerar_cenas(lista[0], rot, foto, "chave", destino)
                erro = False
            except piada.ErroVideo:
                erro = True
        verdade(f"{nome}: erro claro e nenhum 2º pedido pago", erro and post.call_count == 1)

    with mock.patch.object(piada.requests, "post") as post:
        verdade("gerar sem GEMINI_PAGO_KEY: para antes de gastar", piada.main(["gerar"]) == 1 and not post.called)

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
fluxo = (RAIZ / ".github" / "workflows" / "piloto-piada.yml").read_text(encoding="utf-8")
verdade("workflow: sem chaves das redes, sem agenda e só leitura", not any(
    x in fluxo for x in ("BUFFER", "META_TOKEN", "schedule:", "contents: write")))

print(f"\n{len(falhas)} falha(s)")
sys.exit(1 if falhas else 0)
