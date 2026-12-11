"""
fafito_apresentador.py — O Fafito apresentando os vídeos das ofertas.

Três momentos no vídeo (video_oferta.py):
  abertura   (0 a ~1,6 s)        grande no meio da tela, surpreso, enquanto a voz dá o gancho
  apresenta  (meio do vídeo)     no canto de baixo, "falando" do produto (repete em loop)
  final      (últimos ~2,4 s)    no canto, comemorando, junto do "Link na bio"

Clipes de verdade ficam em assets/fafito_clipes/ (veja o LEIA-ME.md de lá):
  abertura*.mp4 | .webm | .mov   (o mesmo para apresenta* e final*)
  .mp4 = fundo verde liso (a cor é lida no canto do 1º quadro e tirada com chromakey)
  .webm / .mov = vídeo já com fundo transparente
Com mais de um clipe no mesmo momento, cada vídeo sorteia um (fixo pelo itemId, para
o mesmo produto sempre sair igual). Sem clipe para um momento, entra um provisório
animado a partir do assets/fafito.png, então nada quebra enquanto os clipes não existem.
"""

import hashlib
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

PASTA_CLIPES = Path(__file__).resolve().parent.parent / "assets" / "fafito_clipes"
EXTENSOES = (".mp4", ".webm", ".mov")
FPS = 24  # o mesmo do video_oferta.py

INTRO = 1.6        # segundos com o Fafito grande no meio
TRANSICAO = 0.45   # ele encolhe e vai para o canto
FINAL = 2.4        # últimos segundos: comemorando
ALTURA_GRANDE = 1150
ALTURA_CANTO = 380
ALTURA_FINAL = 440
# limite de quadros lidos de cada clipe (memória: um quadro grande tem ~4 MB)
MAX_SEGUNDOS = {"abertura": INTRO + 0.5, "apresenta": 8.0, "final": FINAL + 0.5}


def escolher(itens: list, semente: str):
    """Sorteio fixo pela semente (itemId): o mesmo produto sempre pega o mesmo item."""
    if not itens:
        return None
    n = int(hashlib.md5(str(semente).encode()).hexdigest(), 16)
    return itens[n % len(itens)]


# ------------------------------------------------------------------ clipes de arquivo

def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _cor_do_fundo(ffmpeg: str, arquivo: Path, pasta: str) -> str:
    """Cor do canto de cima à esquerda do 1º quadro, em 0xRRGGBB (a cor do fundo verde)."""
    png = Path(pasta) / "primeiro.png"
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(arquivo), "-frames:v", "1", str(png)],
                   check=True)
    r, g, b = Image.open(png).convert("RGB").getpixel((6, 6))
    if not (g > r + 40 and g > b + 40):
        print(f"[Fafito] {arquivo.name}: o fundo não parece verde ({r},{g},{b}); "
              "o recorte pode comer partes do personagem")
    return f"0x{r:02X}{g:02X}{b:02X}"


def _alfa(q: Image.Image):
    """Caixa do que não é transparente (o personagem); None se o quadro for todo transparente."""
    return q.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()


def _extrair(ffmpeg: str, arquivo: Path, filtros: list[str], saida: str, extra: list[str]) -> bool:
    # .webm com transparência só mantém o alfa no decodificador libvpx
    decod = [["-c:v", "libvpx-vp9"], ["-c:v", "libvpx"], []] if arquivo.suffix.lower() == ".webm" else [[]]
    for d in decod:
        cmd = [ffmpeg, "-y", "-loglevel", "error", *d, "-i", str(arquivo), *extra,
               "-vf", ",".join(filtros + ["format=rgba"]), saida]
        if subprocess.run(cmd).returncode == 0:
            return True
    return False


def _decodificar(arquivo: Path, altura: int, max_seg: float) -> list[Image.Image]:
    """Quadros RGBA do clipe, a 24 fps, com o personagem (não o clipe) na altura pedida."""
    ffmpeg = _ffmpeg()
    with tempfile.TemporaryDirectory() as pasta:
        chroma = []
        if arquivo.suffix.lower() == ".mp4":
            chroma = [f"chromakey={_cor_do_fundo(ffmpeg, arquivo, pasta)}:0.13:0.06"]
        # 1º quadro no tamanho original: quanto da altura do clipe o personagem ocupa
        teste = str(Path(pasta) / "teste.png")
        if not _extrair(ffmpeg, arquivo, chroma, teste, ["-frames:v", "1"]):
            return []
        q1 = Image.open(teste)
        caixa = _alfa(q1)
        fracao = (caixa[3] - caixa[1]) / q1.height if caixa else 1.0
        alt_clipe = min(2 * altura, round(altura / max(fracao, 0.05) / 2) * 2)
        if not _extrair(ffmpeg, arquivo, chroma + [f"fps={FPS}", f"scale=-2:{alt_clipe}:flags=lanczos"],
                        str(Path(pasta) / "q%04d.png"), ["-t", f"{max_seg:.2f}"]):
            return []
        quadros = [Image.open(q).convert("RGBA") for q in sorted(Path(pasta).glob("q*.png"))]
    for q in quadros:
        q.load()
    return quadros


class ClipeArquivo:
    def __init__(self, arquivo: Path, altura: int, max_seg: float):
        self.nome = arquivo.name
        self.quadros = _decodificar(arquivo, altura, max_seg)
        if not self.quadros:
            raise ValueError("nenhum quadro lido")
        # corta a sobra transparente em volta (a mesma caixa em todos os quadros, para não tremer):
        # o personagem fica centrado e com a base no ponto de apoio, seja o clipe 9:16, 1:1 ou 16:9
        caixas = [_alfa(q) for q in self.quadros]
        caixas = [c for c in caixas if c]
        if caixas:
            caixa = (min(c[0] for c in caixas), min(c[1] for c in caixas),
                     max(c[2] for c in caixas), max(c[3] for c in caixas))
            self.quadros = [q.crop(caixa) for q in self.quadros]

    def quadro(self, t: float, repetir: bool = False):
        """(imagem, dx, dy): dx/dy deslocam o ponto de apoio (meio da base da imagem)."""
        n = len(self.quadros)
        i = int(max(0.0, t) * FPS)
        return self.quadros[i % n if repetir else min(i, n - 1)], 0, 0


# ------------------------------------------------------------- clipes provisórios

def _ease(u: float) -> float:
    u = max(0.0, min(1.0, u))
    c = 1.7
    return 1 + (c + 1) * (u - 1) ** 3 + c * (u - 1) ** 2


class ClipeProvisorio:
    """O fafito.png parado, animado com pulo, balanço e "estica e achata"."""

    def __init__(self, momento: str, altura: int, base: Image.Image):
        self.nome = f"provisório ({momento})"
        self.momento = momento
        self.base = base.resize((round(base.width * altura / base.height), altura), Image.BICUBIC)

    def _movimento(self, t: float):
        """(escala x, escala y, ângulo, dy) no tempo t."""
        if self.momento == "abertura":
            # já começa quase no tamanho (o 1º quadro vira a capa do vídeo), toma um susto
            # (pulinho com tremida) e fica balançando
            e = _ease(t / 0.3)
            sx = sy = 0.85 + 0.15 * e
            dy, ang = 0.0, 0.0
            u = (t - 0.5) / 0.35
            if 0 <= u <= 1:
                dy = -70 * math.sin(math.pi * u)
                sy *= 1 + 0.06 * math.sin(math.pi * u)
                ang = 5 * math.sin(t * 40) * (1 - u)
            elif u > 1:
                pouso = max(0.0, 1 - (u - 1) * 3)  # achata um pouco ao pousar
                sy *= 1 - 0.07 * pouso
                sx *= 1 + 0.04 * pouso
                ang = 2.5 * math.sin((t - 0.85) * 5)
            return sx, sy, ang, dy
        if self.momento == "final":
            # comemora pulando
            per = 0.55
            u = (t % per) / per
            dy = -55 * math.sin(math.pi * u)
            esticada = math.sin(math.pi * u)
            pouso = max(0.0, 1 - u * 5) + max(0.0, (u - 0.85) / 0.15)
            sy = 1 + 0.05 * esticada - 0.07 * min(1.0, pouso)
            sx = 1 - 0.03 * esticada + 0.05 * min(1.0, pouso)
            return sx, sy, 7 * math.sin(t * 2 * math.pi / per), dy
        # apresenta: balança como quem está falando
        dy = -12 * abs(math.sin(t * 4.2))
        return 1.0, 1 + 0.015 * math.sin(t * 8.4), 3.5 * math.sin(t * 2.1), dy

    def quadro(self, t: float, repetir: bool = False):
        sx, sy, ang, dy = self._movimento(max(0.0, t))
        img = self.base
        if abs(sx - 1) > 0.002 or abs(sy - 1) > 0.002:
            img = img.resize((max(1, round(img.width * sx)), max(1, round(img.height * sy))), Image.BILINEAR)
        if abs(ang) > 0.05:
            # gira em volta do meio; expand mantém tudo à vista
            img = img.rotate(ang, resample=Image.BICUBIC, expand=True)
        return img, 0, dy


# ------------------------------------------------------------------ o apresentador

def _carregar(momento: str, altura: int, semente: str, base: Image.Image | None):
    arquivos = sorted(a for a in PASTA_CLIPES.glob(f"{momento}*") if a.suffix.lower() in EXTENSOES)
    escolhido = escolher(arquivos, f"{momento}-{semente}")
    if escolhido is not None:
        try:
            return ClipeArquivo(escolhido, altura, MAX_SEGUNDOS[momento])
        except Exception as e:
            print(f"[Fafito] Clipe {escolhido.name} não abriu ({e}); usando o provisório")
    return ClipeProvisorio(momento, altura, base) if base is not None else None


def _raios(lado: int = 2200, n: int = 18) -> Image.Image:
    """Raios claros saindo do centro, para pôr atrás do Fafito na abertura."""
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = lado / 2
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = a0 + math.pi / n
        d.polygon([(c, c), (c + c * math.cos(a0), c + c * math.sin(a0)),
                   (c + c * math.cos(a1), c + c * math.sin(a1))], fill=(255, 255, 255, 34))
    # some aos poucos para as bordas
    mascara = Image.radial_gradient("L").resize((lado, lado)).point(lambda v: max(0, 255 - v))
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", img.size, 0), mascara))
    return img


def _balao(fala: str, preco: str, largura: int = 860) -> Image.Image:
    """Balão de fala branco: a frase do gancho e, embaixo, o preço em vermelho."""
    from cupom_arte import _fonte, _quebrar
    f_fala, f_preco = _fonte(70), _fonte(112)
    rasc = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    linhas = _quebrar(rasc, fala, f_fala, largura - 100, 2) or [fala]
    alt_fala = int(70 * 1.2) * len(linhas)
    alt = 50 + alt_fala + (20 + 120 if preco else 0) + 40
    rabo = 70
    img = Image.new("RGBA", (largura, alt + rabo), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # sombra, corpo e rabinho apontando para baixo (para a cabeça do Fafito)
    d.rounded_rectangle([8, 12, largura - 1, alt + 11], radius=60, fill=(0, 0, 0, 70))
    d.rounded_rectangle([0, 0, largura - 9, alt - 1], radius=60, fill="white")
    meio = largura * 0.42
    d.polygon([(meio - 50, alt - 8), (meio + 40, alt - 8), (meio - 30, alt + rabo)], fill="white")
    y = 50
    for linha in linhas:
        w = d.textlength(linha, font=f_fala)
        d.text(((largura - 9 - w) / 2, y), linha, font=f_fala, fill=(17, 24, 39))
        y += int(70 * 1.2)
    if preco:
        w = d.textlength(preco, font=f_preco)
        d.text(((largura - 9 - w) / 2, y + 10), preco, font=f_preco, fill=(220, 38, 38))
    return img


class Apresentador:
    def __init__(self, semente: str, duracao: float, fala: str = "", preco: str = ""):
        """fala/preco: o que vai no balão da abertura (sem fala, sem balão)."""
        from cupom_arte import _mascote_original
        base = _mascote_original()
        self.duracao = duracao
        self.raios = _raios()
        self.balao = _balao(fala, preco) if fala else None
        self.abertura = _carregar("abertura", ALTURA_GRANDE, semente, base)
        self.apresenta = _carregar("apresenta", ALTURA_CANTO, semente, base)
        self.final = _carregar("final", ALTURA_FINAL, semente, base)
        print("[Fafito] Clipes: " + ", ".join(c.nome for c in (self.abertura, self.apresenta, self.final) if c))

    @staticmethod
    def _colar(q: Image.Image, img: Image.Image, x: float, base_y: float, escala: float = 1.0):
        """Cola com o meio da base da imagem em (x, base_y)."""
        if escala != 1.0:
            img = img.resize((max(1, round(img.width * escala)), max(1, round(img.height * escala))),
                             Image.BILINEAR)
        q.alpha_composite(img, (int(x - img.width / 2), int(base_y - img.height)))

    def desenhar(self, q: Image.Image, t: float):
        L, A = q.size
        grande = (L / 2, A + 20)            # de pé no meio, cortado na cintura pela borda de baixo
        canto = (ALTURA_CANTO * 0.47, A + 20)  # canto de baixo à esquerda (a direita é dos botões das redes)
        sai = INTRO - TRANSICAO * 0.65

        if t < sai + TRANSICAO:
            # raios girando atrás da cabeça, somem na transição
            alfa = 1.0 if t < sai else max(0.0, 1 - (t - sai) / (TRANSICAO * 0.6))
            if alfa > 0:
                r = self.raios.rotate(t * 25, resample=Image.BILINEAR)
                if alfa < 1:
                    r.putalpha(r.getchannel("A").point(lambda a: int(a * alfa)))
                q.alpha_composite(r, (int(L / 2 - r.width / 2), int(A - ALTURA_GRANDE * 0.62 - r.height / 2)))

        if t < sai and self.abertura:
            img, dx, dy = self.abertura.quadro(t)
            self._colar(q, img, grande[0] + dx, grande[1] + dy)
        elif t < sai + TRANSICAO and self.abertura:
            # encolhe e desliza do meio para o canto
            u = _ease((t - sai) / TRANSICAO)
            img, _, _ = self.abertura.quadro(t)
            escala = 1 + (ALTURA_CANTO / ALTURA_GRANDE - 1) * u
            self._colar(q, img, grande[0] + (canto[0] - grande[0]) * u, grande[1], escala)
        elif t >= self.duracao - FINAL and self.final:
            tf = t - (self.duracao - FINAL)
            img, dx, dy = self.final.quadro(tf, repetir=True)
            entra = _ease(tf / 0.25)  # pequeno "pop" na troca
            x = ALTURA_FINAL * 0.47
            self._colar(q, img, x + dx, A + 20 + dy, 0.85 + 0.15 * entra)
        elif self.apresenta:
            img, dx, dy = self.apresenta.quadro(t - (sai + TRANSICAO), repetir=True)
            self._colar(q, img, canto[0] + dx, canto[1] + dy)

        # balão de fala: já aparece no 1º quadro (capa) e estoura na transição
        if self.balao is not None and t < sai + 0.18:
            if t < sai:
                escala = 0.9 + 0.1 * _ease(t / 0.25)
                ang = 2.0 * math.sin(t * 7)
            else:
                escala = 1 + 0.4 * (t - sai) / 0.18
                ang = 0.0
            b = self.balao
            if escala != 1.0:
                b = b.resize((round(b.width * escala), round(b.height * escala)), Image.BILINEAR)
            if ang:
                b = b.rotate(ang, resample=Image.BICUBIC, expand=True)
            if t >= sai:
                b = b.copy()
                fade = max(0.0, 1 - (t - sai) / 0.18)
                b.putalpha(b.getchannel("A").point(lambda a: int(a * fade)))
            topo_fafito = A + 20 - ALTURA_GRANDE
            q.alpha_composite(b, (int(L / 2 - b.width / 2), int(topo_fafito - 40 - b.height)))
