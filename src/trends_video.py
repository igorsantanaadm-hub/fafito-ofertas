"""
trends_video.py — Desenha o vídeo de trends (1080x1920, narrado). Visual neutro, sem a marca do Fafito.

O que muda com o estilo do dia: o formato (dilema, contagem, quiz...), o ritmo (a cada `ritmo` segundos a imagem
troca de enquadramento) e o texto ("legenda" = a fala em pedaços, com a palavra falada marcada; "titulo" = só o destaque).
Imagens, nesta ordem: cenas desenhadas a partir da fala (src/cenas/filmar.js: "bonecos" ou "palco"), fotos do Pexels ou
Pixabay, fundo colorido. Nunca as fotos das notícias.

Regras que vieram dos outros robôs do dono (checklist da fábrica e diário do E Você?): nada parado por mais de 4 s, texto
só entre 15% e 65% da altura, 1º quadro já com o gancho, fim que emenda no começo, som em -14 LUFS, a pergunta e as duas
escolhas na tela o vídeo todo.
"""

from __future__ import annotations

import io
import json
import math
import os
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path

import requests
from PIL import Image, ImageDraw

import audio
import identidade as idv
import narracao
from identidade import A, BRANCO, CENTRO_X, L, PRETO, SEGURA_X0, SEGURA_X1, colar
from video_oferta import FPS, _entrada, _ffmpeg, _suave

LARG = SEGURA_X1 - SEGURA_X0
ATRASO = 0.15
DUR_MAX = 58.0
VERDE = (34, 197, 94)
AZUL, LARANJA = (58, 134, 255), (247, 127, 0)  # os dois lados, como no E Você?
RAIZ = Path(__file__).resolve().parent.parent
MUSICAS = RAIZ / "assets" / "musica-trends"
FPS_CENA = 12      # as cenas desenhadas são filmadas a 12 quadros por segundo
LOOP = 0.3
Y_LEGENDA = 1215
FOCO = {"x0": 60, "x1": 930, "y0": 540, "y1": 1090}  # faixa sem texto, onde a ação acontece
# (fundo de cima, fundo de baixo, destaque)
PALETAS = [((91, 33, 182), (24, 10, 56), (250, 204, 21)), ((13, 110, 110), (6, 30, 38), (251, 146, 60)),
           ((190, 24, 93), (50, 8, 34), (253, 224, 71)), ((30, 64, 175), (10, 16, 48), (163, 230, 53))]
VOZ = ("Narre em português do Brasil, com voz animada, curiosa e natural, como quem conta uma novidade para um "
       "amigo. Ritmo ágil, sem pausas longas.")


# ------------------------------------------------------------ imagens

def _pexels(busca: str) -> str | None:
    chave = os.getenv("PEXELS_API_KEY", "").strip()
    if not chave:
        return None
    r = requests.get("https://api.pexels.com/v1/search", timeout=20, headers={"Authorization": chave},
                     params={"query": busca, "orientation": "portrait", "per_page": 1})
    r.raise_for_status()
    fotos = r.json().get("photos") or []
    return fotos[0]["src"]["large2x"] if fotos else None


def _pixabay(busca: str) -> str | None:
    chave = os.getenv("PIXABAY_API_KEY", "").strip()
    if not chave:
        return None
    r = requests.get("https://pixabay.com/api/", timeout=20,
                     params={"key": chave, "q": busca, "orientation": "vertical", "image_type": "photo",
                             "safesearch": "true", "per_page": 3})
    r.raise_for_status()
    fotos = r.json().get("hits") or []
    return fotos[0]["largeImageURL"] if fotos else None


def imagem(busca: str) -> Image.Image | None:
    for nome, fonte in (("Pexels", _pexels), ("Pixabay", _pixabay)):
        try:
            url = fonte(busca) if busca else None
            if url:
                r = requests.get(url, timeout=30)
                r.raise_for_status()
                return Image.open(io.BytesIO(r.content)).convert("RGB")
        except Exception as e:  # noqa: BLE001 — só o tipo: a mensagem do Pixabay traria a chave da URL
            print(f"[Imagem] {nome} falhou em \"{busca}\" ({type(e).__name__})")
    return None


FOCO_CARTOES = {**FOCO, "y0": 740, "y1": 1140}  # com os dois cartões no alto, a ação (e o balão de pensamento) desce


def escolher_visual(formato: str, usados: list) -> str:
    """Dilema pede gente; os outros formatos alternam."""
    if formato == "dilema":
        return "bonecos"
    return "palco" if usados and usados[-1] == "bonecos" else "bonecos"


def desenhar(rot: dict, visual: str, pasta: str) -> list | None:
    """Uma cena desenhada para o gancho e uma por cena do roteiro: [{quadros, laco}]. None se não der."""
    fabrica = Path(os.getenv("FABRICA_DIR") or RAIZ / "fabrica")
    if not fabrica.is_dir() or not shutil.which("node"):
        print("[Cenas] sem a fábrica ou sem o Node: vou de foto ou fundo colorido")
        return None
    itens = [{"fala": rot["gancho"], "tela": rot["gancho"]}] + [{"fala": c["fala"], "tela": c["tela"]} for c in rot["cenas"]]
    destino = os.path.join(pasta, "cenas")
    os.makedirs(destino, exist_ok=True)
    pedido = os.path.join(pasta, "pedido.json")
    with open(pedido, "w", encoding="utf-8") as f:
        json.dump({"estilo": visual, "itens": itens, "pasta": destino, "id": rot["assunto"]["titulo"],
                   "foco": FOCO_CARTOES if rot["formato"] in ("dilema", "comparacao") else FOCO,
                   "historia": rot["formato"] == "dilema"}, f)
    try:
        # NODE_PATH: a fábrica procura o "three" que está instalado em src/cenas
        subprocess.run(["node", str(RAIZ / "src/cenas/filmar.js"), pedido], check=True, timeout=900,
                       env={**os.environ, "FABRICA_DIR": str(fabrica.resolve()),
                            "NODE_PATH": str(RAIZ / "src/cenas/node_modules")})
        with open(os.path.join(destino, "cenas.json"), encoding="utf-8") as f:
            cenas = json.load(f)
        return cenas if len(cenas) == len(itens) else None
    except Exception as e:  # noqa: BLE001 — o vídeo sai mesmo sem o desenho
        print(f"[Cenas] não desenhei ({type(e).__name__})")
        return None


# ------------------------------------------------------------ tempo

def planejar(falas: list, cortes: list | None = None, fim_voz: float | None = None) -> list:
    """Início de cada cena + fim. Sem voz: tempo de leitura."""
    lim = [0.0]
    if cortes:
        lim += [c + ATRASO for c in cortes] + [(fim_voz or 0) + ATRASO + 0.7]
        for i in range(1, len(lim)):
            lim[i] = max(lim[i], lim[i - 1] + 1.0)
    else:
        for f in falas:
            lim.append(lim[-1] + max(2.2, 0.38 * len(f.split())))
    return [round(x, 3) for x in lim]


def _peso(palavra: str) -> int:
    """Tempo da palavra na fala: as letras, mais a pausa da pontuação."""
    return len(palavra) + (8 if palavra[-1] in ".!?" else 4 if palavra[-1] in ",;:" else 1)


def pedacos(fala: str, n: int = 3) -> list:
    """[(início 0-1, [palavras], índice da falada)]: um item por palavra, em grupos de até n."""
    grupos, atual = [], []
    for w in fala.split():
        atual.append(w)
        if len(atual) == n or w[-1] in ".!?":
            grupos.append(atual)
            atual = []
    if atual:
        grupos.append(atual)
    total, pos, saida = sum(_peso(w) for g in grupos for w in g) or 1, 0, []
    for g in grupos:
        for i, w in enumerate(g):
            saida.append((pos / total, g, i))
            pos += _peso(w)
    return saida


def legenda(palavras: list, falada: int, cor: tuple, tam: int = 84) -> Image.Image:
    """Grupo de palavras numa linha, com a palavra falada numa caixa. As outras não saem do lugar."""
    palavras = [idv.sem_emoji(w).upper() for w in palavras]
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    while True:
        fonte, vao = idv._fonte_capa(tam), int(tam * 0.36)
        larguras = [d.textlength(w, font=fonte) for w in palavras]
        total = int(sum(larguras) + vao * (len(palavras) - 1))
        if total <= LARG - 40 or tam <= 40:
            break
        tam -= 4
    img = Image.new("RGBA", (total + 40, int(tam * 1.6)), (0, 0, 0, 0))
    d, x, meio = ImageDraw.Draw(img), 20, img.height / 2
    for i, (w, larg) in enumerate(zip(palavras, larguras)):
        if i == falada:
            d.rounded_rectangle([x - 12, meio - tam * 0.66, x + larg + 12, meio + tam * 0.66], radius=16, fill=cor + (255,))
            d.text((x, meio), w, font=fonte, fill=PRETO + (255,), anchor="lm")
        else:
            d.text((x, meio), w, font=fonte, fill=BRANCO + (255,), anchor="lm", stroke_width=7, stroke_fill=PRETO + (255,))
        x += larg + vao
    return img


# ------------------------------------------------------------ desenho

class Cena:
    def __init__(self, rot: dict, estilo: dict, limites: list, fotos: list, pagina: str = "", desenhos: list | None = None):
        self.rot, self.lim, self.duracao = rot, limites, limites[-1]
        self.formato, self.ritmo = rot["formato"], max(1.0, estilo["ritmo"])
        self.legenda = estilo["texto"] == "legenda" or self.formato == "dilema"  # história sem legenda perde quem vê sem som
        self.cima, self.baixo, self.cor = PALETAS[zlib.crc32(rot["assunto"]["titulo"].encode()) % len(PALETAS)]
        n = len(rot["cenas"])
        self.degrade = self._degrade()
        self.sombra = self._sombra()
        self.desenhos, self._quadro_cena = desenhos, (None, None)
        proprias = [f for f in fotos if f is not None]
        # sem foto na cena: usa a de outra cena; sem nenhuma, o degradê
        self.fotos = [self._cobrir(f if f is not None else proprias[i % len(proprias)] if proprias else None)
                      for i, f in enumerate(fotos)]
        linhas = 2 if self.formato in ("dilema", "comparacao") else 3  # com os dois cartões embaixo, cabe menos
        self.capa = idv.capa_texto(rot["gancho"], rot["destaque"], 116 if linhas == 3 else 88, LARG - 10, linhas, fundo_destaque=self.cor, reduzir_ate=48)
        self.telas = [idv.capa_texto(c["tela"], None, 96, LARG - 10, 2, reduzir_ate=60) for c in rot["cenas"]]
        self.legendas = [[(p, legenda(g, i, self.cor)) for p, g, i in pedacos(c["fala"])] for c in rot["cenas"]]
        self.numeros = [self._numero(n - i) for i in range(n)] if self.formato == "lista" else None
        self.fim = idv.capa_texto(rot["fechamento"], None, 104 if linhas == 3 else 88, LARG - 10, linhas, reduzir_ate=48)
        self.comenta = idv.pilula("COMENTA AÍ", 62, fundo=self.cor, cor=PRETO, pad_x=44, pad_y=24)
        self.pagina = idv.texto(pagina, 48, LARG, 1, espessura=4) if pagina else None
        if self.formato == "quiz":
            self.opcoes = [idv.pilula(f"{'ABC'[i]}  {o}", 58, fundo=BRANCO, cor=PRETO, pad_x=40, pad_y=24)
                           for i, o in enumerate(rot["opcoes"])]
            self.certa = idv.pilula(f"{'ABC'[rot['certa']]}  {rot['opcoes'][rot['certa']]}", 72, fundo=VERDE,
                                    cor=BRANCO, pad_x=48, pad_y=28)
        lados = rot.get("lados") or (rot["opcoes"] if self.formato == "dilema" else None)
        self.lados = [self._cartao(x.upper(), c) for x, c in zip(lados, (AZUL, LARANJA))] if lados else None
        if self.formato == "dilema":  # a pergunta fica no alto o vídeo todo, no lugar do título de cada cena
            self.telas = [idv.capa_texto(rot["gancho"], rot["destaque"], 72, LARG - 10, 2, fundo_destaque=self.cor,
                                         reduzir_ate=48)] * n
            self.selo = idv.pilula("HISTÓRIA INVENTADA", 28, fundo=PRETO, cor=BRANCO, pad_x=20, pad_y=10)

    def _degrade(self) -> Image.Image:
        g = Image.new("RGB", (1, A))
        for y in range(A):
            t = y / (A - 1)
            g.putpixel((0, y), tuple(int(a * (1 - t) + b * t) for a, b in zip(self.cima, self.baixo)))
        return g.resize((L, A))

    @staticmethod
    def _sombra() -> Image.Image:
        """Escurece mais no alto e embaixo, onde fica o texto."""
        m = Image.new("L", (1, A))
        for y in range(A):
            m.putpixel((0, y), int(90 + 100 * abs(y / A - 0.45) * 1.8))
        s = Image.new("RGBA", (L, A), (0, 0, 0, 0))
        s.putalpha(m.resize((L, A)))
        return s

    def _cobrir(self, foto, w: int = L, h: int = A) -> Image.Image | None:
        if foto is None:
            return None
        e = max(w / foto.width, h / foto.height)
        f = foto.resize((math.ceil(foto.width * e), math.ceil(foto.height * e)), Image.LANCZOS)
        x, y = (f.width - w) // 2, (f.height - h) // 2
        return f.crop((x, y, x + w, y + h))

    @staticmethod
    def _cartao(texto: str, cor: tuple) -> Image.Image:
        """Um dos dois lados: cartão do mesmo tamanho para os dois."""
        larg, alt = LARG // 2 - 14, 116
        img = Image.new("RGBA", (larg, alt), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, larg - 1, alt - 1], radius=26, fill=cor + (255,), outline=BRANCO + (255,), width=5)
        tam = 68
        while tam > 30 and d.textlength(texto, font=idv._fonte_capa(tam)) > larg - 40:
            tam -= 2
        d.text((larg / 2, alt / 2), texto, font=idv._fonte_capa(tam), fill=BRANCO + (255,), anchor="mm",
               stroke_width=3, stroke_fill=PRETO + (255,))
        return img

    def _desenho(self, i: int, tl: float) -> Image.Image:
        """Quadro da cena desenhada i no segundo tl; acabou, o trecho final vai e volta (laco)."""
        c = self.desenhos[i]
        f, n = int(tl * FPS_CENA), len(c["quadros"])
        if f >= n:
            f = c["laco"] + (f - n) % max(1, n - c["laco"])
        if self._quadro_cena[0] != (i, f):
            with Image.open(c["quadros"][f]) as img:
                self._quadro_cena = ((i, f), img.convert("RGB"))
        img = self._quadro_cena[1]
        zoom = 1.0 if int(tl // self.ritmo) % 2 == 0 else 1.1  # corte de enquadramento, sem tirar ninguém da tela
        w, h = img.width / zoom, img.height / zoom
        x, y = (img.width - w) * 0.45, (img.height - h) * 0.42
        return img.resize((L, A), Image.BILINEAR, box=(x, y, x + w, y + h)).convert("RGBA")

    def _numero(self, n: int) -> Image.Image:
        lado = 230
        img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([4, 4, lado - 5, lado - 5], fill=self.cor + (255,), outline=PRETO + (255,), width=8)
        d.text((lado / 2, lado / 2), str(n), font=idv._fonte_capa(140), fill=PRETO + (255,), anchor="mm")
        return img

    def _fundo(self, foto, tl: float, dur: float) -> Image.Image:
        if foto is None:  # degradê com círculos à deriva: a tela nunca fica parada
            q = self.degrade.convert("RGBA")
            v = Image.new("RGBA", (L // 4, A // 4), (0, 0, 0, 0))
            d = ImageDraw.Draw(v)
            for j in range(4):
                x = (0.5 + 0.45 * math.sin(tl * 0.5 + j * 1.9)) * L / 4
                y = (0.5 + 0.45 * math.cos(tl * 0.4 + j * 2.3)) * A / 4
                r = 34 + 14 * j
                d.ellipse([x - r, y - r, x + r, y + r], fill=self.cor + (26,))
            q.alpha_composite(v.resize((L, A), Image.BILINEAR))
            return q
        corte = int(tl // self.ritmo)  # enquadramento novo a cada `ritmo` segundos
        zoom = (1.04, 1.22, 1.12)[corte % 3] + 0.05 * (tl % self.ritmo) / self.ritmo
        fx, fy = ((0.5, 0.5), (0.35, 0.4), (0.65, 0.6))[corte % 3]
        w, h = L / zoom, A / zoom
        x, y = (L - w) * fx, (A - h) * fy
        q = foto.resize((L, A), Image.BILINEAR, box=(x, y, x + w, y + h)).convert("RGBA")
        q.alpha_composite(self.sombra)
        return q

    def quadro(self, t: float) -> Image.Image:
        if t > self.duracao - LOOP:  # o fim emenda no começo
            a = _suave((t - (self.duracao - LOOP)) / LOOP)
            return Image.blend(self._quadro(t).convert("RGB"), self._quadro(0.0).convert("RGB"), a)
        return self._quadro(t)

    def _quadro(self, t: float) -> Image.Image:
        k = next((i for i in range(len(self.lim) - 1) if t < self.lim[i + 1]), len(self.lim) - 2)
        tl, dur = t - self.lim[k], self.lim[k + 1] - self.lim[k]
        n = len(self.rot["cenas"])
        if self.desenhos:
            q = self._desenho(0 if k == n + 1 else k, tl)
        else:
            q = self._fundo(self.fotos[min(max(k - 1, 0), n - 1)], tl, dur)
        if k == 0:  # gancho já completo no 1º quadro (miniatura)
            colar(q, self.capa, CENTRO_X, 335 if self.lados else 390, escala=1 + 0.02 * math.sin(tl * 7))
            self._lados(q, 508, tl)
        elif k == n + 1:
            e = _entrada(tl, 0.0, 0.3)
            colar(q, self.fim, CENTRO_X, 335 if self.lados else 390, escala=0.6 + 0.4 * e, alfa=min(1, e * 2))
            self._lados(q, 508, tl)
            e2 = _entrada(tl, 0.35, 0.3)
            colar(q, self.comenta, CENTRO_X, 1200, escala=e2 * (1 + 0.04 * math.sin(tl * 7)), alfa=min(1, e2 * 2))
            colar(q, self.pagina, CENTRO_X, 1290, alfa=min(1, e2 * 2))
        else:
            self._conteudo(q, k - 1, tl, dur)
        if self.formato == "dilema":
            colar(q, self.selo, CENTRO_X, 190)
        d = ImageDraw.Draw(q)  # barra de progresso
        d.rectangle([0, 0, L * t / self.duracao, 12], fill=self.cor + (255,))
        return q

    def _lados(self, q: Image.Image, y: float, tl: float) -> None:
        """Os dois cartões; um de cada vez dá um pulinho (nada parado, nenhum lado favorecido)."""
        if not self.lados:
            return
        for j, cartao in enumerate(self.lados):
            pulo = max(0.0, math.sin(tl * 2.2 + j * math.pi)) * 0.05
            colar(q, cartao, CENTRO_X + (j * 2 - 1) * (LARG / 4 + 7), y, escala=1 + pulo)

    def _conteudo(self, q: Image.Image, i: int, tl: float, dur: float) -> None:
        e = _entrada(tl, 0.0, 0.3)
        y = 340
        if self.numeros:
            colar(q, self.numeros[i], CENTRO_X, 270, escala=0.75 * e, angulo=14 * (1 - e))
            y = 460
        if self.lados:
            y = 335
            self._lados(q, 508, tl)
        if self.formato == "dilema":
            colar(q, self.telas[i], CENTRO_X, y)
        else:
            colar(q, self.telas[i], CENTRO_X, y, escala=0.6 + 0.4 * e, alfa=min(1, e * 2))
        if self.formato == "quiz" and i == 0:
            for j, op in enumerate(self.opcoes):
                eo = _entrada(tl, 0.3 + 0.2 * j, 0.3)
                colar(q, op, CENTRO_X, 560 + 150 * j, escala=eo, alfa=min(1, eo * 2))
            d, resta = ImageDraw.Draw(q), max(0.0, 1 - tl / dur)
            d.rounded_rectangle([SEGURA_X0, 1000, SEGURA_X1, 1026], radius=13, fill=(255, 255, 255, 255))
            if resta > 0.03:
                d.rounded_rectangle([SEGURA_X0, 1000, SEGURA_X0 + LARG * resta, 1026], radius=13,
                                    fill=self.cor + (255,))
        elif self.formato == "quiz" and i == 1:
            colar(q, self.certa, CENTRO_X, 520, escala=e * (1 + 0.03 * math.sin(tl * 6)), alfa=min(1, e * 2))
        if self.legenda:
            for img in [img for p, img in self.legendas[i] if p * max(0.1, dur - 0.25) <= tl][-1:]:
                colar(q, img, CENTRO_X, Y_LEGENDA)

    def eventos(self) -> list:
        ev = [(max(0.0, t - 0.12), "whoosh") for t in self.lim[1:-1]]
        if self.formato == "quiz":
            ev += [(self.lim[1] + 0.3 + 0.2 * j, "pop") for j in range(3)] + [(self.lim[2] + 0.1, "plim")]
        return ev


# ------------------------------------------------------------ vídeo

def gerar(rot: dict, estilo: dict, saida: str, pagina: str = "", narrar: bool = True, fotos: list | None = None,
          musica=True, visual: str = "", desenhos: list | None = None) -> bool:
    ffmpeg, pasta = _ffmpeg(), tempfile.mkdtemp(prefix="trends-")
    try:
        falas = [rot["gancho"], *(c["fala"] for c in rot["cenas"]), rot["fechamento"]]
        falas = [f if f.endswith((".", "!", "?")) else f + "." for f in falas]
        voz = narracao.falar("\n\n".join(falas), os.path.join(pasta, "voz"), ffmpeg, VOZ) if narrar else None
        tempo, cortes, fim = 1.0, None, None
        if voz:
            sil = audio.silencios(ffmpeg, voz[0])
            cortes = (audio.cortes_por_frases(sil, voz[1], falas)
                      or audio.escolher_cortes(sil, voz[1], [len(f) for f in falas]))
            arq, seg, tirados = audio.encurtar_pausas(ffmpeg, voz[0], os.path.join(pasta, "voz-curta.wav"))
            voz, tempo = (arq, seg), min(1.25, max(1.0, seg / (DUR_MAX - 1)))
            fim = seg / tempo
            cortes = [audio.mapear(c, tirados) / tempo for c in cortes]
        limites = planejar(falas, cortes, fim)
        if desenhos is None and visual:
            desenhos = desenhar(rot, visual, pasta)
        if fotos is None:
            fotos = [None if desenhos else imagem(c["imagem"]) for c in rot["cenas"]]
        cena = Cena(rot, estilo, limites, fotos, pagina, desenhos)
        print(f"[Trends] {rot['formato']}: {cena.duracao:.1f}s, "
              + (f"cenas desenhadas ({visual})" if desenhos else f"{sum(f is not None for f in fotos)} fotos"))
        if musica is True:
            musica = audio.sortear_musica(ffmpeg, cena.duracao, MUSICAS)
        trilha = audio.mixar(ffmpeg, os.path.join(pasta, "trilha.wav"), cena.duracao, voz[0] if voz else None,
                             ATRASO, cena.eventos(), musica, tempo)
        som = (["-i", trilha] if trilha else ["-i", voz[0]] if voz else
               ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
        proc = subprocess.Popen(
            [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}",
             "-r", str(FPS), "-i", "-", *som, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,apad", "-t", f"{cena.duracao:.3f}", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "22", "-maxrate", "6M", "-bufsize", "12M", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", saida],
            stdin=subprocess.PIPE)
        try:
            for f in range(int(round(cena.duracao * FPS))):
                proc.stdin.write(cena.quadro(f / FPS).convert("RGB").tobytes())
        finally:
            proc.stdin.close()
        return proc.wait() == 0
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
