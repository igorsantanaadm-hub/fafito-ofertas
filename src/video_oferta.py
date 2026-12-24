"""
video_oferta.py — "Achado único": vídeo vertical (1080x1920, 10 a 14 s) de uma oferta para
TikTok, YouTube Shorts e Reels.

Roteiro (narracao.roteiro_video), uma cena por fala:
  0 a 1,5 s   gancho num dos modelos de "achadinhos" (texto de capa grande, com a palavra-chave
              numa caixa colorida) + voz, e o produto ocupando a tela.
  1,5 a 6 s   2 ou 3 benefícios curtos, um por vez, com zoom/corte na foto a cada um.
  6 a 9 s     preço por último: "Na loja: R$ X" riscado → "Aqui: R$ Y" com efeito sonoro
              (sem o "Na loja" quando o desconto passa de 60%: referência inflada).
  9 a 12 s    "Comenta QUERO que te mando o link · ou link na bio" com o Fafito reagindo.
  O último quadro emenda no primeiro (loop).

Base da imagem:
  - com o vídeo oficial do anúncio (p["video"], hoje só AliExpress): trechos dele, um por cena
    (corte seco a cada troca), em 1080x1920: recortado se for vertical; se for quadrado ou
    deitado, ocupa a largura toda sobre ele mesmo desfocado. Só URL dos servidores da loja
    (aliexpress_fetch.video_oficial): nunca vídeo de terceiros.
  - sem vídeo: a foto do produto, com zoom/corte a cada benefício, sobre ela mesma desfocada.

Áreas seguras: nada importante nos 20% de baixo nem nos ~15% da direita (botões e legenda
das redes). Paleta única do Fafito (identidade.py); o nicho aparece só numa etiqueta pequena.

Trilha: voz + música sorteada de assets/musica/ + efeitos (audio.py). Os quadros são
desenhados com o Pillow e o ffmpeg junta em MP4 (H.264 + AAC).
"""

from __future__ import annotations

import io
import math
import os
import shutil
import subprocess
import tempfile

import requests
from PIL import Image, ImageDraw

import audio
import identidade as idv
from identidade import (A, AMARELO, BRANCO, CENTRO_X, CREME, L, LARANJA, SEGURA_X0, SEGURA_X1,
                        VERMELHO, colar, reais, sem_emoji)
from publisher import imagem_oferta

FPS = 30
DUR_MIN, DUR_MAX = 10.0, 14.0
ATRASO_VOZ = 0.15          # a voz entra quase junto: o gancho já está na tela no 1º quadro
LOOP = 0.45                # últimos segundos: funde de volta no primeiro quadro
LARG_UTIL = SEGURA_X1 - SEGURA_X0   # 858 px

_reais = reais  # nome antigo (videos.py importa daqui)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg  # pip install imageio-ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _ease(t: float) -> float:
    """0→1 com freio no fim (easeOutBack leve: passa um pouco e volta)."""
    t = max(0.0, min(1.0, t))
    c = 1.6
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def _suave(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _entrada(tempo: float, inicio: float, dur: float = 0.3) -> float:
    return _ease((tempo - inicio) / dur) if tempo >= inicio else 0.0


def baixar_foto(p: dict) -> Image.Image | None:
    url = imagem_oferta(p)
    if not url:
        return None
    try:
        resp = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (FafitoOfertas)"})
        resp.raise_for_status()
        return Image.open(io.BytesIO(resp.content)).convert("RGBA")
    except Exception as e:  # noqa: BLE001
        print(f"[Vídeo] Foto não baixou ({e})")
        return None


VIDEO_MAX_MB = 80


def baixar_video(p: dict, pasta: str) -> str | None:
    """Baixa o vídeo oficial do anúncio (p["video"]) para `pasta`. None se não houver, se a URL
    não for da própria loja ou se o download falhar/for grande demais."""
    from aliexpress_fetch import video_oficial
    url = video_oficial(p.get("video"))
    if not url:
        return None
    destino = os.path.join(pasta, "anuncio.mp4")
    try:
        with requests.get(url, timeout=30, stream=True,
                          headers={"User-Agent": "Mozilla/5.0 (FafitoOfertas)"}) as resp:
            resp.raise_for_status()
            if not video_oficial(resp.url):  # redirecionou para fora da loja: não usa
                raise ValueError(f"redirecionou para fora da loja ({resp.url.split('/')[2]})")
            total = 0
            with open(destino, "wb") as f:
                for bloco in resp.iter_content(1 << 16):
                    total += len(bloco)
                    if total > VIDEO_MAX_MB << 20:
                        raise ValueError(f"vídeo passa de {VIDEO_MAX_MB} MB")
                    f.write(bloco)
        return destino
    except Exception as e:  # noqa: BLE001
        print(f"[Vídeo] Vídeo do anúncio não baixou ({e}); usando a foto")
        return None


def info_video(ffmpeg: str, arq: str) -> tuple[float, int, int] | None:
    """(duração, largura, altura) do vídeo, lidos do ffmpeg. None se não for vídeo."""
    import re
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", arq], capture_output=True, text=True)
    m_d = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    m_v = re.search(r"Stream #.*Video:.*?(\d{2,5})x(\d{2,5})", proc.stderr)
    if not m_d or not m_v:
        return None
    h, m, sec = m_d.groups()
    dur = int(h) * 3600 + int(m) * 60 + float(sec)
    w, a = int(m_v.group(1)), int(m_v.group(2))
    rot = re.search(r"rotation of (-?\d+)|rotate\s*:\s*(-?\d+)", proc.stderr)
    if rot and abs(int(rot.group(1) or rot.group(2))) in (90, 270):
        w, a = a, w
    return (dur, w, a) if dur > 0.5 else None


def trechos(dur_fonte: float, limites: list) -> list:
    """(início no vídeo do anúncio, duração) de cada cena: trechos espalhados pelo vídeo, em
    ordem, para cada troca de cena ser um corte seco para outra parte do anúncio. Vídeo curto:
    os trechos se repetem (o vídeo entra em loop)."""
    durs = [limites[i + 1] - limites[i] for i in range(len(limites) - 1)]
    n = len(durs)
    folga = 0.3  # não pega o finalzinho (tela preta/logo em muitos anúncios)
    util = max(0.0, dur_fonte - folga)
    saida = []
    for i, d in enumerate(durs):
        if util >= sum(durs):
            # cabe tudo sem repetir: distribui os trechos com o mesmo espaço entre eles
            sobra = util - sum(durs)
            ini = sum(durs[:i]) + sobra * (i / max(1, n - 1))
        else:
            ini = (util * i / n) % max(util, 0.1)
        saida.append((round(ini, 3), round(d, 3)))
    return saida


class FonteVideo:
    """Quadros 1080x1920 (RGB) do vídeo do anúncio, já cortados nos trechos de cada cena.
    Um ffmpeg decodifica e monta tudo; aqui só se lê quadro a quadro, em ordem."""

    def __init__(self, ffmpeg: str, arq: str, limites: list, info: tuple[float, int, int]):
        dur, w, h = info
        partes = trechos(dur, limites)
        if w / h <= 0.7:   # já vertical: recorta para 9:16
            layout = f"scale={L}:{A}:force_original_aspect_ratio=increase,crop={L}:{A},setsar=1"
        else:              # quadrado/deitado: largura toda, sobre ele mesmo desfocado
            layout = (f"split[a][b];[a]scale={L}:{A}:force_original_aspect_ratio=increase,crop={L}:{A},"
                      f"boxblur=28:2,eq=brightness=-0.12:saturation=1.15[fundo];"
                      f"[b]scale={L}:-2[frente];[fundo][frente]overlay=0:'max(0,min({A}-h,1000-h/2))',setsar=1")
        cortes = "".join(f"[0:v]trim=start={ini}:duration={d},setpts=PTS-STARTPTS,fps={FPS}[t{i}];"
                         for i, (ini, d) in enumerate(partes))
        juntos = "".join(f"[t{i}]" for i in range(len(partes))) + f"concat=n={len(partes)}:v=1:a=0[c];"
        grafo = cortes + juntos + f"[c]{layout},format=rgb24[saida]"
        self.proc = subprocess.Popen(
            [ffmpeg, "-loglevel", "error", "-stream_loop", "-1", "-i", arq,
             "-filter_complex", grafo, "-map", "[saida]", "-t", f"{limites[-1] + 0.5:.3f}",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE)
        self.i, self.atual = -1, None
        self.tam = L * A * 3

    def quadro(self, i: int) -> Image.Image:
        while self.i < i:
            dados = self.proc.stdout.read(self.tam)
            self.i += 1
            if len(dados) == self.tam:
                self.atual = Image.frombytes("RGB", (L, A), dados).convert("RGBA")
            elif self.atual is None:  # nada decodificado: fundo da marca
                self.atual = idv.fundo_desfocado(None)
        return self.atual.copy()

    def fechar(self):
        try:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------ tempo das cenas

def planejar(n_beneficios: int, cortes_voz: list | None = None, fim_voz: float | None = None) -> list:
    """Instantes de início de cada cena + o fim: [gancho, benefício..., preço, chamada, fim].
    Sem voz: 1,5 s de gancho, benefícios até 6 s, preço até 9 s, chamada até 12 s.
    Com voz: as trocas seguem as pausas da narração, sem cena curta demais, e o vídeo dura
    entre 10 e 14 s."""
    n = max(1, n_beneficios)
    if not cortes_voz:
        lim = [0.0, 1.5] + [1.5 + 4.5 * (i + 1) / n for i in range(n)] + [9.0, 12.0]
        return [round(x, 3) for x in lim]
    minimos = [1.1] + [1.0] * n + [2.4, 2.4]
    lim = [0.0] + [c + ATRASO_VOZ for c in cortes_voz]
    fim = max(DUR_MIN, min(DUR_MAX, (fim_voz or 0) + ATRASO_VOZ + 1.3))
    lim.append(fim)
    # empurra para a frente quem ficou curto e, se estourar o fim, puxa de volta
    for i in range(1, len(lim)):
        lim[i] = max(lim[i], lim[i - 1] + minimos[i - 1])
    if lim[-1] > DUR_MAX:
        lim[-1] = DUR_MAX
        for i in range(len(lim) - 2, 0, -1):
            lim[i] = min(lim[i], lim[i + 1] - minimos[i])
    return [round(x, 3) for x in lim]


# ------------------------------------------------------------ desenho

# zoom/foco da foto em cada cena de benefício (corte seco + aproximação contínua)
ENQUADRAMENTOS = [(1.35, (0.38, 0.42)), (1.6, (0.62, 0.6)), (1.25, (0.5, 0.35))]


class Cena:
    def __init__(self, p: dict, foto: Image.Image | None, canal: str, rot: dict, limites: list,
                 video: FonteVideo | None = None):
        self.p, self.rot, self.lim = p, rot, limites
        self.duracao = limites[-1]
        self.foto = foto
        self.video = video
        import estilos
        self.fundo = idv.fundo_desfocado(foto, estilo=estilos.escolher("video", str(p.get("_nome") or p.get("productName") or "")))
        self.preco = p["priceMin"] / 100_000
        self.ref = idv.preco_referencia(p)
        self.pct = round(idv.desconto_valido(p) * 100)

        self.etiqueta = idv.etiqueta(canal)
        import narracao
        destaque = rot.get("destaque") or narracao.destaque_do_gancho(rot["gancho"], rot.get("modelo"))
        self.gancho = idv.capa_texto(rot["gancho"], destaque, 112, LARG_UTIL - 10, 4, reduzir_ate=74)
        nome = sem_emoji(p.get("_nome") or p.get("productName") or "")
        self.nome = idv.texto(narracao._nome_curto(nome, 7), 50, LARG_UTIL - 40, 2, cor=CREME)
        self.beneficios = [idv.pilula(b.upper(), 76, fundo=LARANJA, cor=BRANCO) for b in rot["beneficios"]]
        # preço
        self.na_loja = idv.texto(f"Na loja: {reais(self.ref)}", 64, LARG_UTIL, 1, cor=CREME) if self.ref else None
        self.aqui_rotulo = idv.texto("Aqui:", 70, LARG_UTIL, 1, cor=BRANCO)
        self.aqui = idv.texto(reais(self.preco), 150, LARG_UTIL, 1, cor=AMARELO, reduzir_ate=96, espessura=9)
        self.selo = self._selo(f"-{self.pct}%") if self.ref and self.pct >= 10 else None
        # chamada final: comenta QUERO (o link chega no direct) ou link na bio
        self.comenta = idv.capa_texto('Comenta "QUERO"', "quero", 120, LARG_UTIL - 120, 2, reduzir_ate=90)
        self.mando = idv.texto("te mando o link no direct", 56, LARG_UTIL - 60, 2, cor=CREME)
        self.bio = idv.pilula("OU LINK NA BIO", 60, fundo=LARANJA, cor=BRANCO, pad_x=40, pad_y=18)
        self.arroba = idv.texto(idv.ARROBA, 48, LARG_UTIL, 1, cor=CREME, espessura=4)
        self.mascote = idv.mascote(440)
        self.exclama = idv.texto("!!", 120, 200, 1, cor=AMARELO, espessura=8)
        # véus para o texto ler bem por cima do vídeo
        self.veu_topo = self._veu(900, de_cima=True)
        self.veu_meio = Image.new("RGBA", (L, A), (8, 14, 40, 190))
        # caixas da foto em cada cena
        self.foto_gancho = self._foto(740, 660, 1.0, (0.5, 0.5)) if foto is not None else None
        # a foto encosta logo abaixo do texto do gancho (gancho curto não deixa buraco)
        self.y_foto_gancho = min(1155, 235 + self.gancho.height + 60 + 330)
        self.primeiro = None
        self.primeiro = self.quadro(0.0)

    @staticmethod
    def _veu(altura: int, de_cima: bool) -> Image.Image:
        """Degradê escuro (de cima para baixo) atrás do texto de capa."""
        coluna = Image.new("L", (1, altura))
        coluna.putdata([int(190 * (1 - (y / altura)) ** 1.4) for y in range(altura)])
        alfa = coluna.resize((L, altura))
        veu = Image.new("RGBA", (L, altura), (8, 14, 40, 0))
        veu.putalpha(alfa)
        return veu if de_cima else veu.transpose(Image.FLIP_TOP_BOTTOM)

    @staticmethod
    def _selo(texto: str) -> Image.Image:
        from cupom_arte import _fonte
        lado = 230
        img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([0, 0, lado - 1, lado - 1], fill=VERMELHO + (255,), outline=BRANCO + (255,), width=9)
        f = _fonte(78 if len(texto) <= 4 else 64)
        w = d.textlength(texto, font=f)
        d.text(((lado - w) / 2, lado / 2 - f.size * 0.62), texto, font=f, fill=BRANCO + (255,))
        return img

    def _foto(self, w: int, h: int, zoom: float, foco) -> Image.Image | None:
        if self.foto is None:
            return None
        return idv.sombra(idv.foto_recortada(self.foto, w, h, zoom, foco), raio=22, alfa=170)

    def _cena(self, t: float) -> tuple[int, float, float]:
        """(índice da cena, tempo dentro dela, duração dela)."""
        for i in range(len(self.lim) - 1):
            if t < self.lim[i + 1] or i == len(self.lim) - 2:
                return i, t - self.lim[i], self.lim[i + 1] - self.lim[i]
        return len(self.lim) - 2, 0.0, 1.0

    def quadro(self, t: float) -> Image.Image:
        # emenda: nos últimos LOOP segundos, funde de volta no primeiro quadro
        if self.primeiro is not None and t > self.duracao - LOOP:
            a = _suave((t - (self.duracao - LOOP)) / LOOP)
            return Image.blend(self._desenhar(t).convert("RGB"), self.primeiro.convert("RGB"), a).convert("RGBA")
        return self._desenhar(t)

    def _base(self, t: float) -> Image.Image:
        if self.video is not None:
            return self.video.quadro(int(round(t * FPS)))
        return self.fundo.copy()

    def _desenhar(self, t: float) -> Image.Image:
        q = self._base(t)
        k, tl, dur = self._cena(t)
        nb = len(self.beneficios)
        com_video = self.video is not None

        if k == 0:  # gancho: tudo na tela já no 1º quadro (capa e loop), só respira
            if com_video:
                q.alpha_composite(self.veu_topo, (0, 0))
            elif self.foto_gancho is not None:
                z = 1.0 + 0.05 * (t / max(dur, 0.1))
                colar(q, self.foto_gancho, CENTRO_X, self.y_foto_gancho, escala=z)
            colar(q, self.etiqueta, SEGURA_X0 + self.etiqueta.width / 2, 185)
            pulso = 1 + 0.02 * math.sin(t * 9)
            colar(q, self.gancho, CENTRO_X, 235 + self.gancho.height / 2, escala=pulso)
            return q

        if 1 <= k <= nb:  # benefícios: corte seco + zoom contínuo, pílula entra pulando
            i = k - 1
            if com_video:
                q.alpha_composite(self.veu_topo, (0, 0))
            elif self.foto is not None:
                zoom, foco = ENQUADRAMENTOS[i % len(ENQUADRAMENTOS)]
                z = zoom * (1 + 0.08 * (tl / max(dur, 0.1)))
                img = self._foto(800, 900, z, foco)
                entra = 1 + 0.08 * (1 - _suave(tl / 0.18))  # "soco" do corte
                colar(q, img, CENTRO_X, 900, escala=entra)
            colar(q, self.etiqueta, SEGURA_X0 + self.etiqueta.width / 2, 185)
            colar(q, self.nome, CENTRO_X, 330)
            e = _entrada(tl, 0.05, 0.28)
            pil = self.beneficios[i]
            colar(q, pil, CENTRO_X, 1420, escala=0.3 + 0.7 * e, alfa=min(1, e * 2), angulo=3 * (1 - e))
            # contador de benefícios (bolinhas)
            for j in range(nb):
                cor = AMARELO if j <= i else (255, 255, 255)
                bola = Image.new("RGBA", (26, 26), (0, 0, 0, 0))
                ImageDraw.Draw(bola).ellipse([0, 0, 25, 25], fill=cor + (255 if j <= i else 120,))
                colar(q, bola, CENTRO_X + (j - (nb - 1) / 2) * 44, 1520 - 20)
            return q

        if k == nb + 1:  # preço por último
            if com_video:
                q.alpha_composite(self.veu_meio)
            elif self.foto is not None:
                img = self._foto(800, 720, 1.0 + 0.12 * tl / max(dur, 0.1), (0.5, 0.5))
                colar(q, img, CENTRO_X, 640)
            colar(q, self.etiqueta, SEGURA_X0 + self.etiqueta.width / 2, 185)
            y = 1100 if not com_video else 860
            if self.na_loja is not None:
                e = _entrada(tl, 0.0, 0.25)
                colar(q, self.na_loja, CENTRO_X, y, alfa=min(1, e * 2))
                # risco vermelho atravessando
                r = _suave((tl - 0.35) / 0.25)
                if r > 0:
                    w = self.na_loja.width * r
                    x0 = CENTRO_X - self.na_loja.width / 2
                    ImageDraw.Draw(q).line([x0 - 10, y + 6, x0 - 10 + w + 20, y - 4], fill=VERMELHO + (255,), width=12)
                y += 120
            t_aqui = self._t_aqui() - self.lim[k]
            e = _entrada(tl, t_aqui, 0.3)
            colar(q, self.aqui_rotulo, CENTRO_X, y, alfa=min(1, e * 2))
            tremor = 6 * math.sin(tl * 60) * max(0.0, 1 - (tl - t_aqui) / 0.25) if tl > t_aqui else 0
            pulso = 1 + 0.05 * math.sin(max(0.0, tl - t_aqui - 0.4) * 7) if tl > t_aqui + 0.4 else 1
            colar(q, self.aqui, CENTRO_X + tremor, y + 150, escala=(0.4 + 0.6 * e) * pulso, alfa=min(1, e * 2))
            if self.selo is not None:
                es = _entrada(tl, t_aqui + 0.25, 0.3)
                colar(q, self.selo, SEGURA_X1 - 125, 370, escala=es * 0.9, alfa=min(1, es * 2), angulo=-14 * es)
            return q

        # chamada final: comenta QUERO + link na bio + Fafito reagindo
        if com_video:
            q.alpha_composite(self.veu_meio)
        elif self.foto is not None:
            img = self._foto(380, 360, 1.0, (0.5, 0.5))
            colar(q, img, CENTRO_X + 200, 400, angulo=-6)
        colar(q, self.etiqueta, SEGURA_X0 + self.etiqueta.width / 2, 185)
        e = _entrada(tl, 0.0, 0.3)
        colar(q, self.comenta, CENTRO_X, 620, escala=(0.5 + 0.5 * e) * (1 + 0.025 * math.sin(tl * 8)),
              alfa=min(1, e * 2))
        e2 = _entrada(tl, 0.3, 0.3)
        colar(q, self.mando, CENTRO_X, 620 + self.comenta.height / 2 + 55, alfa=min(1, e2 * 2))
        e3 = _entrada(tl, 0.55, 0.3)
        y_bio = 620 + self.comenta.height / 2 + 160
        colar(q, self.bio, CENTRO_X, y_bio, escala=e3 * (1 + 0.04 * math.sin(tl * 7)), alfa=min(1, e3 * 2))
        colar(q, self.arroba, CENTRO_X, y_bio + 85, alfa=min(1, e3 * 2))
        if self.mascote is not None:
            # pula de baixo, quica e balança (reagindo ao preço)
            ep = _entrada(tl, 0.15, 0.45)
            quica = abs(math.sin(max(0.0, tl - 0.6) * 6)) * 22 * max(0.0, 1 - (tl - 0.6) / 1.5)
            ang = 5 * math.sin(tl * 7)
            y = 1290 + (1 - ep) * 700 - quica
            colar(q, self.mascote, CENTRO_X - 60, y, angulo=ang)
            ex = _entrada(tl, 0.7, 0.25)
            colar(q, self.exclama, CENTRO_X + 150, y - 170, escala=ex, alfa=min(1, ex * 2), angulo=-12)
        return q

    def _t_aqui(self) -> float:
        """Instante (no vídeo) em que o "Aqui: R$ Y" bate na tela (e toca o plim)."""
        k = len(self.beneficios) + 1
        return self.lim[k] + (0.75 if self.na_loja is not None else 0.2)

    def eventos(self) -> list:
        """Efeitos sonoros: whoosh em cada troca de cena, pop nos benefícios, plim no preço."""
        ev = []
        nb = len(self.beneficios)
        for i, t in enumerate(self.lim[1:-1], start=1):
            ev.append((max(0.0, t - 0.12), "whoosh"))
            if 1 <= i <= nb:
                ev.append((t + 0.05, "pop"))
        ev.append((self._t_aqui(), "plim"))
        return ev


# ------------------------------------------------------------ story com o vídeo do anúncio

def clipe_story(p: dict, frase: str, saida: str, dur: float = 10.0, arq_video: str | None = None) -> bool:
    """Story 1080x1920 (até `dur` s) com trechos do vídeo oficial do anúncio, a frase do topo em texto
    de capa e o @ embaixo, sem som (o story é postado à mão, com a figurinha de link no espaço livre).
    False se o produto não tiver vídeo do anúncio ou o ffmpeg falhar."""
    ffmpeg = _ffmpeg()
    pasta = tempfile.mkdtemp(prefix="fafito-story-")
    try:
        arq = arq_video or baixar_video(p, pasta)
        info = info_video(ffmpeg, arq) if arq else None
        if not info:
            return False
        dur = max(3.0, min(dur, info[0] - 0.3))
        partes = max(1, min(4, int(dur // 2.5)))
        limites = [round(dur * i / partes, 3) for i in range(partes + 1)]
        fonte = FonteVideo(ffmpeg, arq, limites, info)
        veu = Cena._veu(760, de_cima=True)
        texto = idv.capa_texto(frase, None, 100, LARG_UTIL, 3, reduzir_ate=68)
        arroba = idv.texto(idv.ARROBA, 44, LARG_UTIL, 1, cor=CREME, espessura=4)
        cmd = [ffmpeg, "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS), "-i", "-",
               "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100", "-t", f"{dur:.3f}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "64k", "-shortest", "-movflags", "+faststart", saida]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for i in range(int(round(dur * FPS))):
                q = fonte.quadro(i)
                q.alpha_composite(veu, (0, 0))
                colar(q, texto, L / 2, 260 + texto.height / 2)
                colar(q, arroba, L / 2, A - 470)
                proc.stdin.write(q.convert("RGB").tobytes())
        finally:
            proc.stdin.close()
            fonte.fechar()
        return proc.wait() == 0
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


# ------------------------------------------------------------ vídeo

def _acelerar(fim_voz: float) -> float:
    """atempo para a voz caber em 14 s (no máximo 1,25x: mais que isso fica atropelado)."""
    limite = DUR_MAX - ATRASO_VOZ - 1.0
    return min(1.25, fim_voz / limite) if fim_voz > limite else 1.0


def gerar_video(p: dict, saida: str, canal: str, foto: Image.Image | None = None,
                narrar: bool = True, rot: dict | None = None, musica=True,
                video: str | None | bool = True) -> bool:
    """Grava o MP4 em `saida`. False se o ffmpeg falhar. musica: True sorteia de assets/musica/,
    False tira, (arquivo, início) usa essa faixa. video: True baixa o vídeo oficial do anúncio
    (p["video"]) se houver; um caminho usa esse arquivo; False/None força a foto."""
    import narracao
    ffmpeg = _ffmpeg()
    rot = rot or narracao.roteiro_video(p, canal)
    pasta = tempfile.mkdtemp(prefix="fafito-")
    voz = narracao.narrar(p, pasta, ffmpeg, rot) if narrar else None
    tempo, cortes, fim_voz = 1.0, None, None
    if voz:
        sil = audio.silencios(ffmpeg, voz[0])
        cortes = (audio.cortes_por_frases(sil, voz[1], rot["falas"])
                  or audio.escolher_cortes(sil, voz[1], [len(f) + 8 for f in rot["falas"]]))
        arq, seg, tirados = audio.encurtar_pausas(ffmpeg, voz[0], os.path.join(pasta, "voz-curta.wav"))
        voz = (arq, seg)
        tempo = _acelerar(seg)
        fim_voz = seg / tempo
        cortes = [audio.mapear(c, tirados) / tempo for c in cortes]
    limites = planejar(len(rot["beneficios"]), cortes, fim_voz)
    duracao = limites[-1]
    print(f"[Vídeo] {duracao:.1f}s, cenas em {limites}" + (f", voz {tempo:.2f}x" if tempo > 1 else ""))
    arq_video = video if isinstance(video, str) else (baixar_video(p, pasta) if video else None)
    info = info_video(ffmpeg, arq_video) if arq_video else None
    fonte = FonteVideo(ffmpeg, arq_video, limites, info) if info else None
    if arq_video and not info:
        print("[Vídeo] Arquivo do anúncio não é um vídeo legível; usando a foto")
    print(f"[Vídeo] Base: {'vídeo do anúncio' if fonte else 'foto'}")
    if fonte is None:
        foto = foto if foto is not None else baixar_foto(p)
    cena = Cena(p, foto, canal, rot, limites, video=fonte)

    trilha = audio.mixar(ffmpeg, os.path.join(pasta, "trilha.wav"), duracao, voz[0] if voz else None,
                         ATRASO_VOZ, cena.eventos(), musica, tempo)
    if trilha:
        entrada_audio = ["-i", trilha]
    elif voz:
        entrada_audio = ["-i", voz[0]]
    else:
        entrada_audio = ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    cmd = [ffmpeg, "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS), "-i", "-",
           *entrada_audio, "-af", "apad", "-t", f"{duracao:.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
           "-movflags", "+faststart", saida]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(int(round(duracao * FPS))):
            proc.stdin.write(cena.quadro(i / FPS).convert("RGB").tobytes())
    finally:
        proc.stdin.close()
        if fonte is not None:
            fonte.fechar()
    ok = proc.wait() == 0
    shutil.rmtree(pasta, ignore_errors=True)
    return ok
