"""
top5.py — Vídeo "TOP 5 ACHADOS DA SEMANA" (1080x1920, ~35 s, narrado).

Abertura com o Fafito, contagem do 5 ao 1 (um produto por vez, na cor do canal
dele) e fechamento com "Link na bio". As 5 melhores ofertas postadas nos
últimos 7 dias, no máximo 1 por canal.

A narração sai numa chamada só (a cota grátis de voz do Gemini é pequena) e é
cortada nos silêncios entre os trechos para cada produto entrar junto com a fala
(mesmo método do Jararaca). Sem voz, cada trecho tem tempo fixo.
"""

import json
import math
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image

import narracao
from cupom_arte import _mascote_original
from video_oferta import (A, FPS, L, CORES_CANAL, Cena, _entrada, _ffmpeg, _reais, _rgb,
                          baixar_foto, sem_emoji)

RAIZ = Path(__file__).parent.parent
CANAIS = ["tech", "casa", "beleza", "moda", "pet", "fitness", "baby", "livros"]
ARROBA = "@fafitoofertas"
AMARELO = (253, 224, 71, 255)
PRECO_MINIMO = 20.0  # barrinha de R$ 4 não vira "achado da semana"
ATRASO_VOZ = 0.4  # a voz entra 0,4 s depois do início


# ------------------------------------------------------------ escolha

def _data(texto: str):
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def escolher(dias: int = 7, n: int = 5) -> list:
    """[(canal, produto)] das n melhores da semana, 1 por canal, na ordem da contagem (5º → 1º)."""
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    lista = []
    for canal in CANAIS:
        caminho = RAIZ / "channels" / canal / "posts_log.json"
        if not caminho.exists():
            continue
        for e in json.loads(caminho.read_text(encoding="utf-8")):
            p = e.get("produto_data")
            quando = _data(e.get("postado_em") or "")
            if not p or not quando or quando < limite or not p.get("priceMin"):
                continue
            if not (p.get("imagem") or p.get("imageUrl")) or not (p.get("priceDiscountRate") or 0) > 0:
                continue
            preco = p["priceMin"] / 100_000
            desc = p.get("priceDiscountRate") or 0
            if preco < PRECO_MINIMO or desc >= 1:
                continue
            # muitas empatam com nota 100: vale o desconto e a economia em reais
            economia = preco / (1 - desc) - preco
            lista.append((desc * 100 + 15 * math.log10(economia + 1), canal, dict(p, _canal=canal)))
    lista.sort(key=lambda x: -x[0])
    escolhidos, canais, nomes = [], set(), set()
    for _, canal, p in lista:
        nome = sem_emoji(p.get("_nome") or p.get("productName") or "").lower()[:40]
        if canal in canais or nome in nomes:
            continue
        escolhidos.append((canal, p))
        canais.add(canal)
        nomes.add(nome)
        if len(escolhidos) == n:
            break
    return escolhidos[::-1]  # do 5º ao 1º: o melhor fica por último


# ------------------------------------------------------------ roteiro e voz

def trechos(itens: list) -> list:
    """Falas: abertura, um trecho por produto (do 5 ao 1) e fechamento."""
    falas = ["Top 5 achados da semana do Fafito!"]
    total = len(itens)
    for i, (_, p) in enumerate(itens):
        pos = total - i
        nome = narracao._nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""), 6)
        preco = p["priceMin"] / 100_000
        desc = p.get("priceDiscountRate") or 0
        de = round(preco / (1 - desc)) if 0 < desc < 1 else None
        valor = (f"de {de} por só {narracao._reais_falado(preco)}" if de
                 else f"por só {narracao._reais_falado(preco)}")
        falas.append(f"{'E o número 1' if pos == 1 else f'Número {pos}'}: {nome}, {valor}!")
    falas.append("Todos os links na bio. Segue o Fafito pra não perder nenhum achado!")
    return falas


def escolher_cortes(silencios: list, total: float, pesos: list) -> list:
    """Para cada divisa esperada (pelo tamanho do texto), o silêncio mais perto (do Jararaca)."""
    # As pausas entre os trechos são bem mais longas que as de dentro da frase:
    # quando há silêncios longos suficientes, só eles servem de corte
    longos = [s for s in silencios if s[0] > 0.3 and s[1] < total - 0.3]
    maior = max((f - i for i, f in longos), default=0)
    longos = [s for s in longos if (s[1] - s[0]) >= 0.55 * maior]
    if len(longos) >= len(pesos) - 1:
        silencios = longos
    soma = sum(pesos) or 1
    cortes, acumulado, anterior = [], 0, 0.0
    for peso in pesos[:-1]:
        acumulado += peso
        esperado = total * acumulado / soma
        folga = max(1.5, total * 0.12)
        melhor = None
        for ini, fim in silencios:
            meio = (ini + fim) / 2
            if meio <= anterior + 0.3 or abs(meio - esperado) > folga:
                continue
            if melhor is None or abs(meio - esperado) < abs(melhor - esperado):
                melhor = meio
        corte = melhor if melhor is not None else max(esperado, anterior + 0.3)
        cortes.append(round(corte, 3))
        anterior = corte
    return cortes


def _silencios(ffmpeg: str, arquivo: str) -> list:
    saida = subprocess.run([ffmpeg, "-v", "info", "-i", arquivo, "-af", "silencedetect=noise=-35dB:d=0.15",
                            "-f", "null", "-"], capture_output=True, text=True).stderr
    lista, ini = [], None
    for linha in saida.splitlines():
        a = re.search(r"silence_start:\s*(-?[\d.]+)", linha)
        if a:
            ini = max(0.0, float(a.group(1)))
        b = re.search(r"silence_end:\s*([\d.]+)", linha)
        if b and ini is not None:
            lista.append((ini, float(b.group(1))))
            ini = None
    return lista


# ------------------------------------------------------------ desenho

class CenaTop5:
    def __init__(self, itens: list, fotos: list, limites: list):
        """limites: instantes (s) em que cada trecho começa, + o fim do vídeo."""
        self.itens, self.limites = itens, limites
        tx = Cena._texto_camada
        self.fundo_marca = Cena._degrade(_rgb("#C2410C", 1.15), _rgb("#C2410C", 0.5))
        self.fundos = [Cena._degrade(_rgb(CORES_CANAL.get(c, "#C2410C"), 1.15), _rgb(CORES_CANAL.get(c, "#C2410C"), 0.5))
                       for c, _ in itens]
        self.cabecalho = tx("TOP 5 DA SEMANA", 58, 1, L - 160, cor=AMARELO)
        self.cartoes = [Cena._cartao(f) for f in fotos]
        self.nomes = [tx(sem_emoji(p.get("_nome") or p.get("productName") or ""), 48, 2, L - 160) for _, p in itens]
        self.precos = []
        for _, p in itens:
            preco = p["priceMin"] / 100_000
            desc = p.get("priceDiscountRate") or 0
            de = tx(f"De {_reais(preco / (1 - desc))}", 46, 1, L - 200, cor=(255, 255, 255, 200)) if 0 < desc < 1 else None
            self.precos.append((de, tx(f"Por {_reais(preco)}", 96, 1, L - 120, cor=AMARELO),
                                Cena._selo(f"-{round(desc * 100)}%") if 0 < desc < 1 else None))
        self.numeros = [self._numero(len(itens) - i) for i in range(len(itens))]
        # abertura e fechamento
        self.top = tx("TOP 5", 230, 1, L - 100, cor=AMARELO)
        self.achados = tx("ACHADOS DA SEMANA", 82, 2, L - 160)
        self.cta = tx("Link na bio", 96, 1, L - 160)
        self.arroba = tx(ARROBA, 60, 1, L - 160, cor=(255, 255, 255, 230))
        self.rodape = tx(f"Links na bio · {ARROBA}", 44, 1, L - 160, cor=(255, 255, 255, 215))
        self.segue = tx("Segue pra não perder nenhum achado", 50, 2, L - 200)
        m = _mascote_original()
        self.mascote_grande = m.resize((round(m.width * 620 / m.height), 620), Image.LANCZOS) if m else None
        self.mascote = m.resize((round(m.width * 330 / m.height), 330), Image.LANCZOS) if m else None

    @staticmethod
    def _numero(n: int) -> Image.Image:
        from PIL import ImageDraw
        from cupom_arte import _fonte
        lado = 210
        img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([0, 0, lado - 1, lado - 1], fill=AMARELO, outline="white", width=8)
        f = _fonte(120)
        texto = f"#{n}" if n > 1 else "#1"
        w = d.textlength(texto, font=f)
        d.text(((lado - w) / 2, lado / 2 - 72), texto, font=f, fill=(30, 30, 30, 255))
        return img

    def _trecho(self, t: float) -> tuple[int, float]:
        for i in range(len(self.limites) - 1):
            if t < self.limites[i + 1]:
                return i, t - self.limites[i]
        return len(self.limites) - 2, t - self.limites[-2]

    def quadro(self, t: float) -> Image.Image:
        k, tl = self._trecho(t)
        ultimo = len(self.limites) - 2
        if k == 0 or k == ultimo:
            q = self.fundo_marca.copy()
        else:
            q = self.fundos[k - 1].copy()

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

        if k == 0:  # abertura
            e = _entrada(tl, 0.05, 0.5)
            pulso = 1 + 0.03 * math.sin(tl * 5)
            colar(self.top, L / 2, 380, escala=(0.4 + 0.6 * e) * pulso, alfa=min(1, e * 1.5))
            e2 = _entrada(tl, 0.4)
            colar(self.achados, L / 2, 620, alfa=min(1, e2 * 1.5))
            if self.mascote_grande is not None:
                e3 = _entrada(tl, 0.6, 0.6)
                colar(self.mascote_grande, L / 2, A - self.mascote_grande.height / 2 + 40
                      + (self.mascote_grande.height) * (1 - e3), alfa=1.0 if e3 > 0 else 0)
            return q

        if k == ultimo:  # fechamento
            e = _entrada(tl, 0.05)
            pulso = 1 + 0.04 * math.sin(tl * 5)
            colar(self.cta, L / 2, 420, escala=e * pulso, alfa=min(1, e * 1.5))
            colar(self.arroba, L / 2, 560, alfa=min(1, e * 1.5))
            colar(self.segue, L / 2, 700, alfa=min(1, _entrada(tl, 0.5) * 1.5))
            if self.mascote_grande is not None:
                colar(self.mascote_grande, L / 2, A - self.mascote_grande.height / 2 + 40)
            return q

        i = k - 1  # produto
        dur = self.limites[k + 1] - self.limites[k]
        colar(self.cabecalho, L / 2, 120)
        e = _entrada(tl, 0.05, 0.45)
        zoom = 1 + 0.03 * max(0.0, tl / max(dur, 1))
        colar(self.cartoes[i], L / 2, 640, escala=(0.6 + 0.4 * e) * zoom * 0.92, alfa=min(1, e * 1.6))
        en = _entrada(tl, 0.15, 0.4)
        colar(self.numeros[i], 190, 300, escala=en, alfa=min(1, en * 2), angulo=10 * (1 - en))
        de, por, selo = self.precos[i]
        if selo is not None:
            es = _entrada(tl, 0.5, 0.4)
            colar(selo, L - 200, 300, escala=es * 0.85, alfa=min(1, es * 2), angulo=-12 * es)
        y = 1040
        colar(self.nomes[i], L / 2, y + self.nomes[i].height / 2, alfa=min(1, _entrada(tl, 0.3) * 1.5))
        y += self.nomes[i].height + 10
        if de is not None:
            colar(de, L / 2, y + de.height / 2, alfa=min(1, _entrada(tl, 0.45) * 1.5))
            y += de.height
        ep = _entrada(tl, 0.6, 0.45)
        colar(por, L / 2, y + por.height / 2, escala=0.6 + 0.4 * ep, alfa=min(1, ep * 1.5))
        colar(self.rodape, L / 2, y + por.height + 70, alfa=min(1, _entrada(tl, 0.8) * 1.5))
        if self.mascote is not None:
            colar(self.mascote, self.mascote.width / 2 - 40, A - self.mascote.height / 2)
        return q


# ------------------------------------------------------------ vídeo

def gerar_top5(saida: str, itens: list | None = None, narrar: bool = True) -> tuple[bool, list]:
    """Grava o MP4. Devolve (ok, itens usados)."""
    itens = itens if itens is not None else escolher()
    if len(itens) < 3:
        print(f"[Top 5] Só {len(itens)} oferta(s) na semana: sem vídeo")
        return False, itens
    ffmpeg = _ffmpeg()
    falas = trechos(itens)
    voz = None
    if narrar:
        base = os.path.join(os.path.dirname(os.path.abspath(saida)), "voz-top5")
        voz = narracao.falar("\n\n".join(falas), base, ffmpeg)
    if voz:
        cortes = escolher_cortes(_silencios(ffmpeg, voz[0]), voz[1], [len(f) for f in falas])
        limites = [0.0] + [c + ATRASO_VOZ for c in cortes] + [voz[1] + ATRASO_VOZ + 1.2]
    else:
        tempos = [2.5] + [5.0] * len(itens) + [3.0]
        limites = [0.0]
        for d in tempos:
            limites.append(limites[-1] + d)
    duracao = limites[-1]
    print(f"[Top 5] {duracao:.1f}s, trechos em {[round(x, 1) for x in limites]}")
    fotos = [baixar_foto(p) for _, p in itens]
    cena = CenaTop5(itens, fotos, limites)
    audio = (["-i", voz[0]] if voz else ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
    cmd = [ffmpeg, "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS), "-i", "-", *audio,
           "-af", f"adelay={int(ATRASO_VOZ * 1000)}:all=1,apad", "-t", f"{duracao:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", saida]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(int(duracao * FPS)):
            proc.stdin.write(cena.quadro(f / FPS).convert("RGB").tobytes())
    finally:
        proc.stdin.close()
    return proc.wait() == 0, itens
