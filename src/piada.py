"""
piada.py — PILOTO: vídeo de piada com cenas feitas por IA ("Amor, para de comprar besteira" / "Eu:").
Este arquivo NÃO PUBLICA em rede nenhuma: grava o MP4 e, se houver ALERT_CHAT_ID, manda no chat de alertas.

    python src/piada.py                    # ensaio grátis: mesma montagem, com a foto no lugar das cenas
    python src/piada.py ensaio <itemId>    # ensaio com um produto escolhido
    python src/piada.py gerar [itemId]     # PAGO: pede as cenas ao Gemini Omni (cerca de US$ 0,70)

Passos:
  1. produto real do canal pet, dos últimos DIAS dias, que renda piada (roupa, cama, brinquedo...);
  2. o Gemini de texto (chave grátis) escolhe o produto e escreve a piada e as 4 cenas; sem ele, regras;
  3. o Gemini Omni faz as 4 cenas num pedido só de 10 s, com a foto do produto como referência;
  4. montagem: piada fixa na tela, selo "Vídeo feito com IA" e, no fim, a FOTO REAL do produto.

Dinheiro: 1 pedido por execução, sem nova tentativa automática (cada pedido pode ser cobrado).
O Omni não tem versão grátis: usa só o secret GEMINI_PAGO_KEY, separado da GEMINI_API_KEY, para a
cobrança não atingir o texto e a voz que o robô usa de graça.
O Veo não serve: foi desligado na API do Gemini em 22/10/2026 (https://ai.google.dev/gemini-api/docs/video).
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from PIL import Image

import identidade as idv
from identidade import A, AMARELO, AZUL, BRANCO, CENTRO_X, CREME, L, SEGURA_X0, colar
from video_oferta import _ffmpeg, baixar_foto, info_video

RAIZ = Path(__file__).resolve().parent.parent
CANAL = "pet"
DIAS = 14
API = "https://generativelanguage.googleapis.com/v1beta"
MODELO_VIDEO = os.getenv("GEMINI_VIDEO_MODELO", "gemini-omni-1.2-flash")
N_CENAS = 4
SEGUNDOS = 10          # as 4 cenas juntas (o Omni aceita de 3 a 15)
CARTAO = 2.5           # cartão final com a foto real
FPS = 30
RESOLUCAO = "720p"
US_POR_SEGUNDO = 0.07  # 720p, tabela oficial lida em 25/12/2026
FRASE_MAX = 60
SELO = "Vídeo feito com IA"

# Não rende piada, ou é assunto de saúde do animal: fica de fora
FORA = (r"antipulga|carrapat|parasit|medic|tratamento|rem[ée]dio|vermif|suplement|vitamin|shampoo|desinfet"
        r"|ra[çc][ãa]o|sach[êe]|petisco|bifinho|\bareia\b|filtro|refil|higi[êe]nic|aqu[áa]rio|peixe|term[ôo]metro")
# Quanto mais visual, mais graça (ordem de preferência das regras)
GRACA = [r"fantasia|halloween", r"\broupas?\b|colete estampado", r"[óo]culos|chap[ée]u|la[çc]o|bon[ée]",
         r"\bcama\b|casinha|sof[áa]", r"brinquedo|\bbola\b", r"arranhador|poleiro|carrinho|mochila"]
PROIBIDO_CENA = (r"\b(child|children|kids?|bab(y|ies)|toddlers?|teen\w*|boys?|girls?|celebrit\w*|famous|logos?|brands?"
                 r"|blood\w*|hurt\w*|injur\w*|scared|crying|drunk|middle finger)\b")

SISTEMA = """Você escreve vídeos de piada para o Fafito Ofertas, um perfil brasileiro de achadinhos.
Formato: no alto da tela fica uma frase de alguém da casa reclamando das compras; embaixo, "Eu:", e as
cenas mostram o bichinho usando o produto, todo orgulhoso, em lugares do dia a dia.

Da lista de produtos, escolha UM que renda a piada mais engraçada e visual. Devolva só JSON:
{"produto": <número da lista>, "frase": "...", "cenas": ["...", "...", "...", "..."]}

frase: em português do Brasil, até 60 caracteres, sem aspas, sem número, sem preço, sem palavrão.
Exemplo do tom: Amor, para de comprar besteira pro cachorro
cenas: exatamente 4, EM INGLÊS, uma frase curta cada (até 220 caracteres), cada uma num lugar comum
no Brasil (feira, padaria, elevador, calçada, praça, ponto de ônibus). Na 1ª, uma mão mostra o produto
com o bichinho olhando. O produto só faz o que o nome diz: não invente função. Bichinho sempre
tranquilo e bem tratado. Sem crianças, sem gente famosa, sem marca, sem violência, sem gesto ofensivo."""


# ------------------------------------------------------------ produto

def _nome(p: dict) -> str:
    return str(p.get("_nome") or p.get("productName") or "")


def serve(p: dict) -> bool:
    texto = f"{p.get('productName') or ''} {p.get('_nome') or ''}"
    return bool(p.get("imagem") or p.get("imageUrl")) and not re.search(FORA, texto, re.I)


def graca(p: dict) -> int:
    """0 = mais engraçado."""
    return next((i for i, r in enumerate(GRACA) if re.search(r, _nome(p), re.I)), len(GRACA))


def candidatos(item: str | None = None, log: list | None = None, agora: datetime | None = None) -> list:
    """Produtos que servem, do mais visual para o menos (empate: o mais novo). Com item, só ele."""
    if log is None:
        log = json.loads((RAIZ / "channels" / CANAL / "posts_log.json").read_text(encoding="utf-8"))
    limite = ((agora or datetime.now(timezone.utc)) - timedelta(days=DIAS)).isoformat()
    vistos, saida = set(), []
    for e in reversed(log):
        p, ident = e.get("produto_data") or {}, str(e.get("itemId"))
        if ident in vistos or not serve(p):
            continue
        if ident != item if item else str(e.get("postado_em") or "") < limite:
            continue
        vistos.add(ident)
        saida.append(dict(p, itemId=ident, _canal=CANAL))
    return sorted(saida, key=graca)


# ------------------------------------------------------------ roteiro

def roteiro_regras(p: dict) -> dict:
    gato = bool(re.search(r"\bgat[oa]s?\b", _nome(p), re.I)) and not re.search(r"c[ãa]es|cachorr|\bc[ãa]o\b", _nome(p), re.I)
    bicho, animal = ("gato", "tabby cat") if gato else ("cachorro", "golden retriever puppy")
    return {"frase": f"Amor, para de comprar besteira pro {bicho}", "fonte": "regras", "cenas": [
        f"A hand holds up the product in a sunny Brazilian backyard while a curious {animal} sits and stares at it.",
        f"The same {animal} proudly shows off the product inside a small apartment building elevator, neighbours glancing down.",
        f"The same {animal} with the product at a busy open-air street market, shoppers turning their heads and smiling.",
        f"The same {animal} with the product on a neighbourhood bakery sidewalk, looking straight at the camera, unbothered."]}


def validar(dados, lista: list) -> tuple[dict, dict] | None:
    """(produto, roteiro) da resposta da IA, ou None se sair das regras."""
    if not isinstance(dados, dict):
        return None
    n, cenas = dados.get("produto"), dados.get("cenas")
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= len(lista):
        return None
    frase = " ".join(str(dados.get("frase") or "").split()).strip("\"“”' ")
    if not 10 <= len(frase) <= FRASE_MAX or re.search(r"\d|r\$|reais|desconto", frase, re.I):
        return None
    if not isinstance(cenas, list) or len(cenas) != N_CENAS:
        return None
    cenas = [" ".join(str(c).split()) for c in cenas]
    if any(not 15 <= len(c) <= 300 or re.search(PROIBIDO_CENA, c, re.I) for c in cenas):
        return None
    return lista[n - 1], {"frase": frase, "cenas": cenas, "fonte": "ia"}


def roteiro(lista: list) -> tuple[dict, dict]:
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if chave:
        from classificador import GEMINI_MODELO, GEMINI_RESERVA, _post
        opcoes = lista[:15]
        pedido = SISTEMA + "\n\nProdutos:\n" + "\n".join(f"{i}. {_nome(p)[:120]}" for i, p in enumerate(opcoes, 1))
        for m in (GEMINI_MODELO, GEMINI_RESERVA):
            resp = _post(f"Piada Gemini ({m})", f"{API}/models/{m}:generateContent",
                         {"x-goog-api-key": chave, "Content-Type": "application/json"},
                         {"contents": [{"parts": [{"text": pedido}]}],
                          "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"}},
                         espera_429=False)
            if resp is None:
                continue
            try:
                texto = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                ok = validar(json.loads(re.search(r"\{.*\}", texto, re.S).group(0)), opcoes)
            except Exception as e:  # noqa: BLE001
                print(f"[Piada] Resposta inesperada ({e})")
                continue
            if ok:
                return ok
            print("[Piada] Roteiro da IA fora das regras")
    print("[Piada] Usando o roteiro por regras")
    return lista[0], roteiro_regras(lista[0])


def prompt_video(p: dict, rot: dict) -> str:
    passo = SEGUNDOS / N_CENAS
    cenas = "\n".join(f"[{i * passo:g}-{(i + 1) * passo:g}s] {c}" for i, c in enumerate(rot["cenas"]))
    return (
        "Realistic vertical smartphone footage, handheld, natural light, funny deadpan mood. "
        f"The reference image shows a real product ({_nome(p)[:120]}). Keep its shape, colours, material and "
        "proportions exactly as in the image in every scene and do not add features to it. Use the image only as "
        "reference for the product: do not copy its background, text or any person in it. "
        "It is the same animal in all scenes, always calm, comfortable and safe.\n"
        f"{cenas}\n"
        "Hard cut between scenes. Keep the animal and the product in the middle and lower half of the frame. "
        "Light playful background music and natural ambient sound. No dialogue. No on-screen text, captions, "
        "logos or watermarks. No children.")


# ------------------------------------------------------------ Gemini Omni (pago)

class ErroVideo(RuntimeError):
    pass


def custo() -> float:
    return SEGUNDOS * US_POR_SEGUNDO


def corpo_pedido(prompt: str, foto: Image.Image) -> dict:
    base = Image.new("RGB", foto.size, BRANCO)
    base.paste(foto, mask=foto.getchannel("A") if foto.mode == "RGBA" else None)
    base.thumbnail((1280, 1280))
    buf = io.BytesIO()
    base.save(buf, "JPEG", quality=92)
    return {"model": MODELO_VIDEO,
            "input": [{"type": "image", "mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()},
                      {"type": "text", "text": prompt}],
            # uri: o vídeo pode passar de 4 MB, limite da resposta direta
            "response_format": {"type": "video", "aspect_ratio": "9:16", "resolution": RESOLUCAO,
                                "duration": f"{SEGUNDOS}s", "delivery": "uri"}}


def video_da_resposta(dados: dict) -> dict:
    """O item de vídeo da resposta ({"data"} ou {"uri"})."""
    partes = [c for s in dados.get("steps") or [] if s.get("type") == "model_output" for c in s.get("content") or []]
    partes.append(dict(dados.get("output_video") or {}, type="video"))
    for c in partes:
        if c.get("type") == "video" and (c.get("data") or c.get("uri")):
            return c
    raise ErroVideo(f"o Gemini respondeu sem vídeo (status: {dados.get('status')}); pode ter sido o filtro de segurança")


def _erro_http(resp) -> str:
    try:
        motivo = resp.json()["error"]["message"]
    except Exception:  # noqa: BLE001
        motivo = resp.text
    dica = {403: " (confira se a chave GEMINI_PAGO_KEY é de um projeto com pagamento ativo)",
            429: " (sem cota: o Omni não tem versão grátis; confira o pagamento e o limite de gasto)"}
    return f"HTTP {resp.status_code}: {str(motivo)[:300]}{dica.get(resp.status_code, '')}"


def baixar_gerado(uri: str, chave: str, espera: int = 5, prazo: int = 600) -> bytes:
    m = re.search(r"files/([\w-]+)", uri)
    if not m:
        raise ErroVideo("endereço do vídeo em formato inesperado")
    url, cab = f"{API}/files/{m.group(1)}", {"x-goog-api-key": chave}  # a chave só vai para a API do Google
    fim = time.monotonic() + prazo
    while True:
        try:
            resp = requests.get(url, headers=cab, timeout=30)
            estado = resp.json().get("state") if resp.status_code < 400 else None
            if 400 <= resp.status_code < 500 and resp.status_code != 429:
                raise ErroVideo("não consegui ver o vídeo pronto: " + _erro_http(resp))
        except (requests.RequestException, ValueError) as e:  # rede: a consulta é grátis, tenta de novo
            print(f"[Piada] Consulta falhou ({type(e).__name__}), tentando de novo")
            estado = None
        if estado == "ACTIVE":
            break
        if estado == "FAILED":
            raise ErroVideo("o Gemini não conseguiu processar o vídeo")
        if time.monotonic() > fim:
            raise ErroVideo("o vídeo não ficou pronto a tempo")
        time.sleep(espera)
    for tentativa in range(3):  # baixar de novo não custa nada
        try:
            resp = requests.get(url + ":download", params={"alt": "media"}, headers=cab, timeout=180)
            if resp.status_code < 400:
                return resp.content
            erro = _erro_http(resp)
        except requests.RequestException as e:
            erro = type(e).__name__
        time.sleep(espera * (tentativa + 1))
    raise ErroVideo("não consegui baixar o vídeo: " + erro)


def gerar_cenas(p: dict, rot: dict, foto: Image.Image, chave: str, destino: str) -> str:
    """UM pedido pago. Sem nova tentativa: um pedido que caiu no meio pode ter sido cobrado."""
    print(f"[Piada] Pedindo {SEGUNDOS} s de vídeo ao {MODELO_VIDEO} (cerca de US$ {custo():.2f})")
    try:
        resp = requests.post(f"{API}/interactions", json=corpo_pedido(prompt_video(p, rot), foto),
                             headers={"x-goog-api-key": chave}, timeout=(20, 900))
    except requests.RequestException as e:
        raise ErroVideo(f"a conexão caiu ({type(e).__name__}); o pedido pode ter sido cobrado") from e
    if resp.status_code >= 400:
        raise ErroVideo(_erro_http(resp))
    v = video_da_resposta(resp.json())
    Path(destino).write_bytes(base64.b64decode(v["data"]) if v.get("data") else baixar_gerado(v["uri"], chave))
    return destino


def cenas_de_ensaio(foto: Image.Image | None, destino: str) -> str:
    """Grátis: a foto do produto no lugar das 4 cenas, com aviso na tela."""
    pasta = os.path.dirname(destino)
    entradas = []
    for i in range(N_CENAS):
        q = idv.fundo_desfocado(foto)
        if foto is not None:
            colar(q, idv.foto_recortada(foto, 860, 860, 1 + 0.25 * i), L / 2, 1130)
        colar(q, idv.pilula(f"ENSAIO: aqui entra a cena {i + 1}", 44), L / 2, 1640)
        arq = os.path.join(pasta, f"ensaio-{i}.png")
        q.convert("RGB").save(arq)
        entradas += ["-loop", "1", "-t", str(SEGUNDOS / N_CENAS), "-i", arq]
    subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", *entradas, "-filter_complex",
                    "".join(f"[{i}:v]" for i in range(N_CENAS)) + f"concat=n={N_CENAS}:v=1:a=0,fps={FPS}",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", destino], check=True)
    return destino


# ------------------------------------------------------------ montagem

def camada_piada(frase: str) -> Image.Image:
    img = Image.new("RGBA", (L, A), (0, 0, 0, 0))
    larg = 820
    topo = idv.texto(f'"{frase}"', 66, larg, 3, reduzir_ate=54)
    y = 220
    img.alpha_composite(topo, (int(CENTRO_X - topo.width / 2), y))
    img.alpha_composite(idv.texto("Eu:", 66, larg, 1, alinhar="esquerda"), (SEGURA_X0 + 20, y + topo.height + 50))
    selo = idv.pilula(SELO, 32, fundo=AZUL, cor=CREME, pad_x=20, pad_y=10)
    img.alpha_composite(selo, (SEGURA_X0, 150))
    return img


def cartao_final(p: dict, foto: Image.Image | None) -> Image.Image:
    """A foto da loja, para ninguém confundir a cena de IA com o produto."""
    import narracao
    q = idv.fundo_desfocado(foto)
    colar(q, idv.texto("O achado de verdade:", 76, 858, 1, cor=AMARELO, reduzir_ate=60), CENTRO_X, 250)
    if foto is not None:
        colar(q, idv.sombra(idv.foto_recortada(foto, 760, 760)), CENTRO_X, 720)
    colar(q, idv.texto(narracao._nome_curto(idv.sem_emoji(_nome(p)), 8), 54, 858, 2, reduzir_ate=46), CENTRO_X, 1190)
    colar(q, idv.pilula("Comenta QUERO", 64), CENTRO_X, 1370)
    colar(q, idv.mascote(330), 830, 1580)
    return q


def _tem_som(arq: str) -> bool:
    saida = subprocess.run([_ffmpeg(), "-hide_banner", "-i", arq], capture_output=True, text=True).stderr
    return bool(re.search(r"Stream #.*Audio:", saida))


def montar(cenas: str, p: dict, rot: dict, foto: Image.Image | None, saida: str) -> None:
    info = info_video(_ffmpeg(), cenas)
    if not info:
        raise ErroVideo("o arquivo das cenas não é um vídeo legível")
    dur = min(info[0], SEGUNDOS)
    total = dur + CARTAO
    with tempfile.TemporaryDirectory(prefix="piada-") as pasta:
        camada, cartao = os.path.join(pasta, "camada.png"), os.path.join(pasta, "cartao.png")
        camada_piada(rot["frase"]).save(camada)
        cartao_final(p, foto).convert("RGB").save(cartao)
        som = "[0:a]aresample=44100,aformat=channel_layouts=stereo" if _tem_som(cenas) else "[3:a]anull"
        grafo = (
            f"[0:v]scale={L}:{A}:force_original_aspect_ratio=increase,crop={L}:{A},setsar=1,fps={FPS},"
            f"trim=duration={dur:.3f},setpts=PTS-STARTPTS[c];"
            f"[c][1:v]overlay=0:0,format=yuv420p[v0];[2:v]setsar=1,fps={FPS},format=yuv420p[v1];"
            f"[v0][v1]concat=n=2:v=1:a=0[v];"
            f"{som},atrim=duration={dur:.3f},afade=t=out:st={max(0.0, dur - 0.4):.3f}:d=0.4,apad[a]")
        subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-i", cenas, "-i", camada,
                        "-loop", "1", "-t", str(CARTAO), "-i", cartao,
                        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                        "-filter_complex", grafo, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", saida], check=True)


# ------------------------------------------------------------ programa

def aviso(p: dict, rot: dict, pago: bool) -> str:
    from publisher import link_oferta
    tipo = f"cenas de IA, cerca de US$ {custo():.2f}" if pago else "ensaio grátis, sem cenas de IA"
    return (f"🧪 PILOTO de piada ({tipo}). NÃO foi publicado em rede nenhuma.\n\n"
            f"\"{rot['frase']}\" / Eu:\n\nProduto: {_nome(p)[:120]}\n{link_oferta(p)}")[:1024]


def main(args: list) -> int:
    modo = args[0] if args else "ensaio"
    item = (args[1].strip() if len(args) > 1 else "") or None
    if modo not in ("ensaio", "gerar"):
        print("Uso: python src/piada.py [ensaio|gerar] [itemId]")
        return 2
    chave = os.getenv("GEMINI_PAGO_KEY", "").strip()
    if modo == "gerar" and not chave:
        print("[Piada] Falta o secret GEMINI_PAGO_KEY (chave de um projeto com pagamento ativo). Nada foi gasto.")
        return 1
    lista = candidatos(item)
    if not lista:
        print("[Piada] Nenhum produto serve para a piada" + (f" (itemId {item})" if item else ""))
        return 1
    p, rot = roteiro(lista)
    foto = baixar_foto(p)
    if foto is None:
        print(f"[Piada] Sem a foto real de {_nome(p)[:60]} não dá para gerar. Nada foi gasto.")
        return 1
    print(f"[Piada] Produto: {_nome(p)} ({p['itemId']})\n[Piada] Roteiro ({rot['fonte']}): {rot['frase']}\n  - "
          + "\n  - ".join(rot["cenas"]))
    pasta = Path(os.getenv("VIDEOS_DIR") or "piloto").resolve()
    pasta.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[^\w-]", "_", p["itemId"])
    # as cenas ficam guardadas: se a montagem falhar, o que foi pago não se perde
    cenas = str(pasta / f"{base}-cenas.mp4")
    saida = pasta / f"{base}-piada-{modo}.mp4"
    try:
        if modo == "gerar":
            gerar_cenas(p, rot, foto, chave, cenas)
            montar(cenas, p, rot, foto, str(saida))
        else:
            with tempfile.TemporaryDirectory(prefix="ensaio-") as tmp:
                montar(cenas_de_ensaio(foto, os.path.join(tmp, "cenas.mp4")), p, rot, foto, str(saida))
    except (ErroVideo, subprocess.CalledProcessError) as e:
        print(f"[Piada] Não saiu: {e}")
        return 1
    print(f"[Piada] Pronto: {saida}")
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    if chat:
        from publisher import _enviar
        _enviar("sendVideo", chat, {"chat_id": chat, "caption": aviso(p, rot, modo == "gerar"),
                                    "supports_streaming": "true", "width": str(L), "height": str(A)},
                arquivos={"video": (saida.name, saida.read_bytes(), "video/mp4")})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
