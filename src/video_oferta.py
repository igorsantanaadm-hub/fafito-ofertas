"""
video_oferta.py — Vídeo vertical (1080x1920, 9 s) de uma oferta para TikTok,
YouTube Shorts e Reels.

Roteiro: a chamada do redator no topo, a foto do produto num cartão branco
(entra crescendo e depois aproxima devagar), o nome, o "De/Por" com o desconto,
o Fafito subindo no canto e "Link na bio · @fafitoofertas".

Com apresentador=True (o padrão do gerar_video), o Fafito apresenta o vídeo
(fafito_apresentador.py): abre grande no meio com o gancho, vai para o canto
enquanto o produto entra e comemora no fim. O produto entra ATRASO segundos depois. Sem música: as redes
deixam pôr som em alta na hora de postar.

Os quadros são desenhados com o Pillow e o ffmpeg junta em MP4 (H.264 + áudio
mudo, que algumas redes exigem). ffmpeg: o do sistema ou o do pacote imageio-ffmpeg.
"""

import io
import math
import os
import re
import shutil
import subprocess

import requests
from PIL import Image, ImageDraw

from cupom_arte import _fonte, _quebrar, _mascote_original
from publisher import imagem_oferta

L, A = 1080, 1920
FPS = 24
DURACAO = 9.0
# Área segura: o topo e a lateral direita/base ficam sob os botões e a legenda das redes
CARTAO_Y = 330 + 390
NOME_Y = 1135
ARROBA = "@fafitoofertas"
ATRASO = 1.1  # com o Fafito apresentando, o produto entra depois da abertura dele

CORES_CANAL = {
    "tech": "#1D4ED8", "casa": "#C2410C", "moda": "#BE185D", "beleza": "#9D174D",
    "pet": "#15803D", "fitness": "#0F766E", "livros": "#7E22CE", "baby": "#0E7490",
}


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg  # pip install imageio-ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _rgb(cor: str, fator: float = 1.0) -> tuple:
    return tuple(min(255, int(int(cor[i:i + 2], 16) * fator)) for i in (1, 3, 5))


def sem_emoji(texto: str) -> str:
    """A fonte do vídeo não tem emoji: fica só letra, número e pontuação comum."""
    limpo = re.sub(r"[^\w\s.,;:!?%$/()+\-–'\"ºª°&@#]", "", str(texto or ""))
    return " ".join(limpo.split())


def _reais(v: float) -> str:
    inteiro, cent = f"{v:.2f}".split(".")
    return f"R$ {int(inteiro):,}".replace(",", ".") + f",{cent}"


def _ease(t: float) -> float:
    """0→1 com freio no fim (easeOutBack leve: passa um pouco e volta)."""
    t = max(0.0, min(1.0, t))
    c = 1.4
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def _entrada(tempo: float, inicio: float, dur: float = 0.45) -> float:
    return _ease((tempo - inicio) / dur) if tempo >= inicio else 0.0


def baixar_foto(p: dict) -> Image.Image | None:
    url = imagem_oferta(p)
    if not url:
        return None
    try:
        resp = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (FafitoOfertas)"})
        resp.raise_for_status()
        return Image.open(io.BytesIO(resp.content)).convert("RGBA")
    except Exception as e:
        print(f"[Vídeo] Foto não baixou ({e})")
        return None


class Cena:
    """Camadas que não mudam (fundo, cartão, textos), desenhadas uma vez só."""

    def __init__(self, p: dict, foto: Image.Image | None, canal: str, duracao: float = DURACAO,
                 apresentador: bool = False):
        self.duracao = duracao
        self.apresentador = None
        self.atraso = 0.0
        if apresentador:
            import fafito_apresentador
            import narracao
            preco = p["priceMin"] / 100_000
            self.apresentador = fafito_apresentador.Apresentador(
                str(p.get("itemId", "")), duracao, fala=narracao.gancho(p), preco=_reais(preco))
            self.atraso = ATRASO
        cor = CORES_CANAL.get(canal, "#C2410C")
        self.fundo = self._degrade(_rgb(cor, 1.15), _rgb(cor, 0.55))
        self.preco = p["priceMin"] / 100_000
        desc = p.get("priceDiscountRate") or 0
        self.pct = int(round(desc * 100))
        self.original = self.preco / (1 - desc) if 0 < desc < 1 else self.preco

        # topo: chamada (ou "ACHADO DO DIA")
        self.chamada = self._texto_camada(sem_emoji(p.get("_chamada")) or "ACHADO DO DIA", 68, 2, L - 120)
        # cartão branco com a foto
        self.cartao = self._cartao(foto)
        # nome do produto
        nome = sem_emoji(p.get("_nome") or p.get("productName") or "")
        self.nome = self._texto_camada(nome, 50, 2, L - 140, cor=(255, 255, 255, 235))
        # preços
        self.de = self._de() if self.pct > 0 else None
        self.por = self._texto_camada(f"Por {_reais(self.preco)}", 104, 1, L - 100, cor=(253, 224, 71, 255))
        self.selo = self._selo(f"-{self.pct}%") if self.pct > 0 else None
        # rodapé
        self.cta = self._texto_camada("Link na bio", 72, 1, 640)
        self.arroba = self._texto_camada(ARROBA, 46, 1, 640, cor=(255, 255, 255, 220))
        m = _mascote_original()
        self.mascote = m.resize((round(m.width * 360 / m.height), 360), Image.LANCZOS) if m else None

    @staticmethod
    def _degrade(topo: tuple, base: tuple) -> Image.Image:
        g = Image.new("RGB", (1, A))
        for y in range(A):
            t = y / (A - 1)
            g.putpixel((0, y), tuple(int(topo[i] * (1 - t) + base[i] * t) for i in range(3)))
        return g.resize((L, A)).convert("RGBA")

    @staticmethod
    def _texto_camada(texto, tam, max_linhas, largura, cor=(255, 255, 255, 255)) -> Image.Image:
        f = _fonte(tam)
        rasc = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        linhas = _quebrar(rasc, texto, f, largura, max_linhas) or [""]
        alt = int(tam * 1.22)
        img = Image.new("RGBA", (largura, alt * len(linhas) + 10), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i, linha in enumerate(linhas):
            w = d.textlength(linha, font=f)
            # sombra leve para ler em qualquer fundo
            d.text(((largura - w) / 2 + 3, i * alt + 4), linha, font=f, fill=(0, 0, 0, 90))
            d.text(((largura - w) / 2, i * alt), linha, font=f, fill=cor)
        return img

    @staticmethod
    def _cartao(foto) -> Image.Image:
        lado = 780
        c = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
        ImageDraw.Draw(c).rounded_rectangle([0, 0, lado - 1, lado - 1], radius=56, fill="white")
        if foto is not None:
            f = foto.copy()
            f.thumbnail((lado - 90, lado - 90), Image.LANCZOS)
            c.alpha_composite(f, ((lado - f.width) // 2, (lado - f.height) // 2))
        return c

    def _de(self) -> Image.Image:
        texto = f"De {_reais(self.original)}"
        f = _fonte(52)
        d0 = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        w = int(d0.textlength(texto, font=f))
        img = Image.new("RGBA", (w + 10, 70), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.text((5, 0), texto, font=f, fill=(255, 255, 255, 200))
        d.line([0, 34, w + 10, 34], fill=(255, 255, 255, 220), width=5)
        return img

    @staticmethod
    def _selo(texto: str) -> Image.Image:
        lado = 230
        img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([0, 0, lado - 1, lado - 1], fill=(220, 38, 38, 255), outline="white", width=8)
        f = _fonte(74 if len(texto) <= 4 else 62)
        w = d.textlength(texto, font=f)
        d.text(((lado - w) / 2, lado / 2 - 44), texto, font=f, fill="white")
        return img

    def quadro(self, t: float) -> Image.Image:
        q = self.fundo.copy()
        t_video, t = t, t - self.atraso  # o produto entra depois da abertura do Fafito

        def colar(img, x, y, escala=1.0, alfa=1.0, angulo=0.0):
            if img is None or alfa <= 0 or escala <= 0.01:
                return
            if escala != 1.0:
                img = img.resize((max(1, int(img.width * escala)), max(1, int(img.height * escala))), Image.BILINEAR)
            if angulo:
                img = img.rotate(angulo, resample=Image.BICUBIC, expand=True)
            if alfa < 1.0:
                img = img.copy()
                img.putalpha(img.getchannel("A").point(lambda a: int(a * alfa)))
            q.alpha_composite(img, (int(x - img.width / 2), int(y - img.height / 2)))

        # chamada desce do topo
        # com o Fafito, a chamada já está no 1º quadro (a capa do vídeo)
        e = 1.0 if self.apresentador is not None else _entrada(t_video, 0.15)
        colar(self.chamada, L / 2, 95 + self.chamada.height / 2 - 60 * (1 - e), alfa=min(1, e * 1.3))

        # cartão cresce e depois aproxima devagar (Ken Burns)
        e = _entrada(t, 0.35, 0.55)
        zoom = 1 + 0.035 * max(0.0, (t - 1.0) / (self.duracao - self.atraso - 1.0))
        colar(self.cartao, L / 2, CARTAO_Y, escala=(0.55 + 0.45 * e) * zoom, alfa=min(1, e * 1.5))

        # selo de desconto: entra girando e pulsa
        if self.selo is not None:
            e = _entrada(t, 1.6, 0.4)
            pulso = 1 + 0.05 * math.sin(max(0.0, t - 2.0) * 6)
            colar(self.selo, L / 2 + 330, CARTAO_Y - 330, escala=e * pulso, alfa=min(1, e * 2), angulo=-12 * e)

        # nome
        e = _entrada(t, 0.9)
        colar(self.nome, L / 2, NOME_Y + self.nome.height / 2, alfa=min(1, e * 1.4))

        # De / Por
        y = NOME_Y + self.nome.height + 10
        if self.de is not None:
            e = _entrada(t, 1.2)
            colar(self.de, L / 2, y + 35, alfa=min(1, e * 1.4))
            y += 80
        e = _entrada(t, 1.4, 0.5)
        colar(self.por, L / 2, y + self.por.height / 2, escala=0.6 + 0.4 * e, alfa=min(1, e * 1.5))

        # "Link na bio" pulsando + @, logo abaixo do preço
        y += self.por.height + 40
        e = _entrada(t, 2.8)
        pulso = 1 + 0.04 * math.sin(max(0.0, t - 3.2) * 5)
        x = L / 2 + (150 if self.apresentador is not None else 0)  # abre espaço para o Fafito no canto
        colar(self.cta, x, y + 45, escala=e * pulso, alfa=min(1, e * 1.5))
        colar(self.arroba, x, y + 125, alfa=min(1, e * 1.5))

        if self.apresentador is not None:
            self.apresentador.desenhar(q, t_video)
        # Fafito sobe no canto de baixo à esquerda (a direita é dos botões do TikTok/Shorts)
        elif self.mascote is not None:
            e = _entrada(t, 2.2, 0.6)
            colar(self.mascote, self.mascote.width / 2 - 40,
                  A - self.mascote.height / 2 + (self.mascote.height + 40) * (1 - e), alfa=1.0 if e > 0 else 0)
        return q


def gerar_video(p: dict, saida: str, canal: str, foto: Image.Image | None = None,
                narrar: bool = True, apresentador: bool = True) -> bool:
    """Grava o MP4 em `saida`, com narração (narracao.py) quando der. False se o ffmpeg falhar.
    apresentador: o Fafito abre o vídeo, apresenta e comemora no fim (fafito_apresentador.py)."""
    ffmpeg = _ffmpeg()
    voz = None
    if narrar:
        import narracao
        voz = narracao.narrar(p, os.path.dirname(os.path.abspath(saida)), ffmpeg, gancho=apresentador)
    minimo = DURACAO + (ATRASO if apresentador else 0)
    duracao = max(minimo, voz[1] + 1.2) if voz else minimo
    cena = Cena(p, foto if foto is not None else baixar_foto(p), canal, duracao, apresentador)
    audio = (["-i", voz[0]] if voz else
             ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
    cmd = [ffmpeg, "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS), "-i", "-",
           *audio,
           # a voz entra 0,4 s depois do início (dá tempo da chamada aparecer) e o fim é completado com silêncio
           "-af", "adelay=400:all=1,apad", "-t", f"{duracao:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
           "-movflags", "+faststart", saida]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(int(duracao * FPS)):
            proc.stdin.write(cena.quadro(i / FPS).convert("RGB").tobytes())
    finally:
        proc.stdin.close()
    return proc.wait() == 0
