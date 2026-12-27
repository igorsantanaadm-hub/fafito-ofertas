"""
trends_video.py — Desenha o vídeo de trends (1080x1920, narrado). Visual neutro, sem a marca do Fafito.

O que muda com o estilo do dia: o formato (contagem, quiz, tela dividida...), o ritmo (a cada `ritmo` segundos
a imagem troca de enquadramento) e o texto ("legenda" = a fala em pedaços; "titulo" = só o destaque).
Imagens: Pexels ou Pixabay (licença livre), nunca as fotos das notícias.
"""

from __future__ import annotations

import io
import math
import os
import shutil
import subprocess
import tempfile
import zlib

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


def pedacos(fala: str, n: int = 4) -> list:
    """[(início 0-1, texto)]: a fala em grupos de até n palavras, com o tempo pelo tamanho do texto."""
    grupos, atual = [], []
    for w in fala.split():
        atual.append(w)
        if len(atual) == n or w[-1] in ".!?":
            grupos.append(" ".join(atual))
            atual = []
    if atual:
        grupos.append(" ".join(atual))
    total, pos, saida = sum(map(len, grupos)) or 1, 0, []
    for g in grupos:
        saida.append((pos / total, g))
        pos += len(g)
    return saida


# ------------------------------------------------------------ desenho

class Cena:
    def __init__(self, rot: dict, estilo: dict, limites: list, fotos: list, pagina: str = ""):
        self.rot, self.lim, self.duracao = rot, limites, limites[-1]
        self.formato, self.ritmo = rot["formato"], max(1.0, estilo["ritmo"])
        self.legenda = estilo["texto"] == "legenda"
        self.cima, self.baixo, self.cor = PALETAS[zlib.crc32(rot["assunto"]["titulo"].encode()) % len(PALETAS)]
        n = len(rot["cenas"])
        self.degrade = self._degrade()
        self.sombra = self._sombra()
        metade = self.formato == "comparacao"
        proprias = [f for f in fotos if f is not None]
        # sem foto na cena: usa a de outra cena; sem nenhuma, o degradê
        self.fotos = [self._cobrir(f if f is not None else proprias[i % len(proprias)] if proprias else None)
                      for i, f in enumerate(fotos)]
        self.divididas = [self._dividir(fotos)] if metade and len(proprias) >= 2 else None
        self.capa = idv.capa_texto(rot["gancho"], rot["destaque"], 128, LARG - 10, 5, fundo_destaque=self.cor)
        self.telas = [idv.capa_texto(c["tela"], None, 96, LARG - 10, 2, reduzir_ate=60) for c in rot["cenas"]]
        falas = [c["fala"] for c in rot["cenas"]]
        self.legendas = [[(p, idv.texto(t, 68, LARG - 20, 2, reduzir_ate=48, espessura=7)) for p, t in pedacos(f)]
                         for f in falas]
        self.numeros = [self._numero(n - i) for i in range(n)] if self.formato == "lista" else None
        self.fim = idv.capa_texto(rot["fechamento"], None, 104, LARG - 10, 5, reduzir_ate=64)
        self.comenta = idv.pilula("COMENTA AÍ", 62, fundo=self.cor, cor=PRETO, pad_x=44, pad_y=24)
        self.pagina = idv.texto(pagina, 48, LARG, 1, espessura=4) if pagina else None
        if self.formato == "quiz":
            self.opcoes = [idv.pilula(f"{'ABC'[i]}  {o}", 58, fundo=BRANCO, cor=PRETO, pad_x=40, pad_y=24)
                           for i, o in enumerate(rot["opcoes"])]
            self.certa = idv.pilula(f"{'ABC'[rot['certa']]}  {rot['opcoes'][rot['certa']]}", 72, fundo=VERDE,
                                    cor=BRANCO, pad_x=48, pad_y=28)
        if metade:
            self.lados = [idv.pilula(x.upper(), 60, fundo=c, cor=PRETO, pad_x=40, pad_y=20)
                          for x, c in zip(rot["lados"], (self.cor, BRANCO))]
            self.vs = idv.pilula("VS", 80, fundo=PRETO, cor=self.cor, pad_x=34, pad_y=26)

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

    def _dividir(self, fotos: list) -> Image.Image:
        """Tela dividida, uma foto em cada metade."""
        duas = [f for f in fotos if f is not None][:2]
        q = Image.new("RGB", (L, A))
        q.paste(self._cobrir(duas[0], L, A // 2), (0, 0))
        q.paste(self._cobrir(duas[1], L, A // 2), (0, A // 2))
        ImageDraw.Draw(q).rectangle([0, A // 2 - 6, L, A // 2 + 6], fill=self.cor)
        return q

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
        k = next((i for i in range(len(self.lim) - 1) if t < self.lim[i + 1]), len(self.lim) - 2)
        tl, dur = t - self.lim[k], self.lim[k + 1] - self.lim[k]
        n = len(self.rot["cenas"])
        foto = self.divididas[0] if self.divididas else self.fotos[min(max(k - 1, 0), n - 1)]
        if self.divididas:
            q = foto.convert("RGBA")
            q.alpha_composite(self.sombra)
        else:
            q = self._fundo(foto, tl, dur)
        if k == 0:  # gancho já completo no 1º quadro (miniatura)
            colar(q, self.capa, CENTRO_X, 800, escala=1 + 0.02 * math.sin(tl * 7))
        elif k == n + 1:
            e = _entrada(tl, 0.0, 0.3)
            colar(q, self.fim, CENTRO_X, 700, escala=0.6 + 0.4 * e, alfa=min(1, e * 2))
            e2 = _entrada(tl, 0.35, 0.3)
            colar(q, self.comenta, CENTRO_X, 1080, escala=e2 * (1 + 0.04 * math.sin(tl * 7)), alfa=min(1, e2 * 2))
            colar(q, self.pagina, CENTRO_X, 1220, alfa=min(1, e2 * 2))
        else:
            self._conteudo(q, k - 1, tl, dur)
        d = ImageDraw.Draw(q)  # barra de progresso
        d.rectangle([0, 0, L * t / self.duracao, 12], fill=self.cor + (255,))
        return q

    def _conteudo(self, q: Image.Image, i: int, tl: float, dur: float) -> None:
        e = _entrada(tl, 0.0, 0.3)
        y = 360
        if self.numeros:
            colar(q, self.numeros[i], CENTRO_X, 330, escala=e, angulo=14 * (1 - e))
            y = 590
        if self.formato == "comparacao":
            colar(q, self.lados[0], CENTRO_X, 220)
            colar(q, self.lados[1], CENTRO_X, 1500)
            colar(q, self.vs, CENTRO_X, 960, escala=1 + 0.03 * math.sin(tl * 6))
            y = 480
        colar(q, self.telas[i], CENTRO_X, y, escala=0.6 + 0.4 * e, alfa=min(1, e * 2))
        if self.formato == "quiz" and i == 0:
            for j, op in enumerate(self.opcoes):
                eo = _entrada(tl, 0.3 + 0.2 * j, 0.3)
                colar(q, op, CENTRO_X, 700 + 170 * j, escala=eo, alfa=min(1, eo * 2))
            d, resta = ImageDraw.Draw(q), max(0.0, 1 - tl / dur)
            d.rounded_rectangle([SEGURA_X0, 1190, SEGURA_X1, 1216], radius=13, fill=(255, 255, 255, 255))
            if resta > 0.03:
                d.rounded_rectangle([SEGURA_X0, 1190, SEGURA_X0 + LARG * resta, 1216], radius=13,
                                    fill=self.cor + (255,))
        elif self.formato == "quiz" and i == 1:
            colar(q, self.certa, CENTRO_X, 860, escala=e * (1 + 0.03 * math.sin(tl * 6)), alfa=min(1, e * 2))
        if self.legenda:
            atual = [img for p, img in self.legendas[i] if p * max(0.1, dur - 0.3) <= tl][-1:]
            for img in atual:
                colar(q, img, CENTRO_X, 1340)

    def eventos(self) -> list:
        ev = [(max(0.0, t - 0.12), "whoosh") for t in self.lim[1:-1]]
        if self.formato == "quiz":
            ev += [(self.lim[1] + 0.3 + 0.2 * j, "pop") for j in range(3)] + [(self.lim[2] + 0.1, "plim")]
        return ev


# ------------------------------------------------------------ vídeo

def gerar(rot: dict, estilo: dict, saida: str, pagina: str = "", narrar: bool = True, fotos: list | None = None,
          musica=True) -> bool:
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
        fotos = fotos if fotos is not None else [imagem(c["imagem"]) for c in rot["cenas"]]
        cena = Cena(rot, estilo, limites, fotos, pagina)
        print(f"[Trends] {rot['formato']}: {cena.duracao:.1f}s, {sum(f is not None for f in fotos)} fotos")
        trilha = audio.mixar(ffmpeg, os.path.join(pasta, "trilha.wav"), cena.duracao, voz[0] if voz else None,
                             ATRASO, cena.eventos(), musica, tempo)
        som = (["-i", trilha] if trilha else ["-i", voz[0]] if voz else
               ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
        proc = subprocess.Popen(
            [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}",
             "-r", str(FPS), "-i", "-", *som, "-af", "apad", "-t", f"{cena.duracao:.3f}", "-c:v", "libx264",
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
