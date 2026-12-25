"""
piada.py — PILOTO: vídeo de piada com cenas feitas por IA ("Amor, para de comprar besteira" / "Eu:").
CUSTO ZERO e NÃO PUBLICA: grava o MP4 e, se houver ALERT_CHAT_ID, manda no chat de alertas.

    python src/piada.py roteiro [itemId]                  # produto, piada, ensaio e o texto para o app de IA
    python src/piada.py montar <itemId> <link> [frase]    # vídeo final com as cenas que você fez

Passos:
  1. roteiro: escolhe um produto real do canal pet que renda piada; o Gemini de texto (chave grátis; sem
     ele, regras) escreve a piada e as 4 cenas; manda a foto e o texto prontos para colar;
  2. você faz as cenas num app grátis (Google Vids ou Flow) e põe o vídeo no Google Drive;
  3. montar: baixa pelo link do Drive e junta piada, selo "Vídeo feito com IA" e a FOTO REAL no fim.

Por que não é automático: nenhum gerador de vídeo ou imagem da API do Gemini tem versão grátis (tabela
oficial lida em 25/12/2026). Por isso este arquivo não chama nenhum deles.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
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
N_CENAS = 4
SEGUNDOS = 10          # as 4 cenas juntas, no texto e no ensaio
MIN_CENAS, MAX_CENAS = 3, 15   # duração aceita do vídeo que você fez
MAX_MB = 100
CARTAO = 2.5           # cartão final com a foto real
FPS = 30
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
    if not frase_ok(frase):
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


# ------------------------------------------------------------ cenas

class ErroVideo(RuntimeError):
    pass


def id_drive(link: str) -> str | None:
    """O id do arquivo num link de compartilhar do Google Drive; None se não for do Drive."""
    m = re.match(r"https://(?:drive|docs)\.google\.com/(?:file/d/|open\?(?:.*&)?id=|uc\?(?:.*&)?id=)([\w-]{10,})", link.strip())
    return m.group(1) if m else None


def baixar_cenas(link: str, destino: str) -> str:
    ident = id_drive(link)
    if not ident:
        raise ErroVideo("o link precisa ser de um arquivo do Google Drive (Compartilhar > Copiar link)")
    try:
        with requests.get("https://drive.usercontent.google.com/download",
                          params={"id": ident, "export": "download", "confirm": "t"}, stream=True, timeout=60) as resp:
            if resp.status_code >= 400 or "text/html" in resp.headers.get("Content-Type", ""):
                raise ErroVideo('o Drive não entregou o vídeo: em Compartilhar, escolha "Qualquer pessoa com o link"')
            total = 0
            with open(destino, "wb") as f:
                for bloco in resp.iter_content(1 << 16):
                    total += len(bloco)
                    if total > MAX_MB << 20:
                        raise ErroVideo(f"o vídeo passa de {MAX_MB} MB")
                    f.write(bloco)
    except requests.RequestException as e:
        raise ErroVideo(f"não consegui baixar do Drive ({type(e).__name__})") from e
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
    if info[0] < MIN_CENAS:
        raise ErroVideo(f"o vídeo das cenas tem só {info[0]:.1f} s (mínimo: {MIN_CENAS})")
    dur = min(info[0], MAX_CENAS)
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

def frase_ok(frase: str) -> bool:
    return 10 <= len(frase) <= FRASE_MAX and not re.search(r"\d|r\$|reais|desconto", frase, re.I)


def passo_a_passo(p: dict, rot: dict) -> str:
    return (f"🧪 PILOTO de piada, custo zero. Nada foi publicado.\n\n"
            f"Produto: {_nome(p)[:120]}\n\n"
            "1. Abra o Google Vids (vids.google.com) ou o Flow (labs.google/flow) e confirme que está no plano grátis.\n"
            "2. Peça um vídeo vertical (9:16) com a foto acima e o texto da próxima mensagem.\n"
            '3. Salve no Google Drive e compartilhe com "Qualquer pessoa com o link".\n'
            "4. GitHub > Actions > Piloto de piada > modo montar, com:\n"
            f"item: {p['itemId']}\nfrase: {rot['frase']}\nlink: o do Drive")


def _mandar_video(chat: str, arq: Path, legenda: str) -> None:
    from publisher import _enviar
    _enviar("sendVideo", chat, {"chat_id": chat, "caption": legenda[:1024], "supports_streaming": "true",
                                "width": str(L), "height": str(A)},
            arquivos={"video": (arq.name, arq.read_bytes(), "video/mp4")})


def main(args: list) -> int:
    modo, item, link, frase = ([a.strip() for a in args] + ["", "", "", ""])[:4]
    modo = modo or "roteiro"
    if modo not in ("roteiro", "montar") or (modo == "montar" and not (item and link)):
        print("Uso: python src/piada.py roteiro [itemId]  |  montar <itemId> <link do Drive> [frase]")
        return 2
    frase = " ".join(frase.split()).strip("\"“” ")
    if frase and not frase_ok(frase):
        print(f"[Piada] Frase fora das regras: de 10 a {FRASE_MAX} letras, sem número nem preço")
        return 1
    lista = candidatos(item or None)
    if not lista:
        print("[Piada] Nenhum produto serve para a piada" + (f" (itemId {item})" if item else ""))
        return 1
    p, rot = roteiro(lista) if modo == "roteiro" else (lista[0], roteiro_regras(lista[0]))
    if frase:
        rot["frase"] = frase
    foto = baixar_foto(p)
    if foto is None:
        print(f"[Piada] A foto real de {_nome(p)[:60]} não baixou")
        return 1
    pasta = Path(os.getenv("VIDEOS_DIR") or "piloto").resolve()
    pasta.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"[^\w-]", "_", p["itemId"])
    saida = pasta / f"{base}-{'ensaio' if modo == 'roteiro' else 'piada'}.mp4"
    try:
        with tempfile.TemporaryDirectory(prefix="cenas-") as tmp:
            arq = os.path.join(tmp, "cenas.mp4")
            montar(baixar_cenas(link, arq) if modo == "montar" else cenas_de_ensaio(foto, arq), p, rot, foto, str(saida))
    except (ErroVideo, subprocess.CalledProcessError) as e:
        print(f"[Piada] Não saiu: {e}")
        return 1
    print(f"[Piada] Pronto: {saida}")
    if modo == "roteiro":
        print(f"\n{passo_a_passo(p, rot)}\n\n--- texto para colar ---\n{prompt_video(p, rot)}")
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    if chat and modo == "roteiro":
        from publisher import _enviar, imagem_oferta
        _mandar_video(chat, saida, "🧪 Ensaio: a foto está no lugar das cenas. Nada foi publicado.")
        _enviar("sendPhoto", chat, {"chat_id": chat, "photo": imagem_oferta(p), "caption": passo_a_passo(p, rot)[:1024]})
        _enviar("sendMessage", chat, {"chat_id": chat, "text": prompt_video(p, rot)[:4000]})
    elif chat:
        from publisher import link_oferta
        _mandar_video(chat, saida, f"🧪 PILOTO de piada pronto. NÃO foi publicado em rede nenhuma.\n\n"
                                   f"Produto: {_nome(p)[:120]}\n{link_oferta(p)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
