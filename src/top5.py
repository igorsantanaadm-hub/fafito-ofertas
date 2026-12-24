"""
top5.py — Top 5 temático (1080x1920, 20 a 30 s, narrado), 2 por semana.

Mesmo visual e mesma música do achado único (identidade.py, audio.py):
  capa com o gancho do tema ("5 PRESENTES ATÉ R$ 50") e as fotos dos 5;
  contagem 5 → 1, um produto por vez (foto grande, fundo = a própria foto desfocada);
  fechamento "Salva pra não perder · links na bio" com o Fafito; o fim emenda na capa (loop).

O tema muda a cada edição (rodízio pela data) e só sai se houver 5 ofertas da última semana
que caibam nele. Itens do Top 5 anterior não se repetem.

A narração sai numa chamada só (a cota grátis de voz do Gemini é pequena) e é cortada nas
pausas entre os trechos para cada produto entrar junto com a fala. Sem voz, tempo fixo.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw

import audio
import identidade as idv
import narracao
from identidade import (A, AMARELO, BRANCO, CENTRO_X, CREME, L, LARANJA, PRETO, SEGURA_X0, SEGURA_X1,
                        VERMELHO, colar, reais, sem_emoji)
from video_oferta import FPS, _entrada, _ffmpeg, _suave, baixar_foto

RAIZ = Path(__file__).parent.parent
CANAIS = ["tech", "casa", "beleza", "moda", "pet", "fitness", "baby", "livros"]
PRECO_MINIMO = 10.0
ATRASO_VOZ = 0.3
DUR_MIN, DUR_MAX = 20.0, 30.0
LOOP = 0.5
LARG = SEGURA_X1 - SEGURA_X0

# Temas: gancho da capa, fala de abertura e o filtro das ofertas
TEMAS = [
    {"id": "presentes50", "gancho": "5 PRESENTES ATÉ R$ 50", "fala": "Cinco presentes até 50 reais!",
     "preco_max": 50},
    {"id": "casa100", "gancho": "5 ACHADOS PRA CASA ATÉ R$ 100", "fala": "Cinco achados pra casa até 100 reais!",
     "canais": ["casa"], "preco_max": 100},
    {"id": "tech150", "gancho": "5 ACHADOS TECH ATÉ R$ 150", "fala": "Cinco achados tech até 150 reais!",
     "canais": ["tech"], "preco_max": 150},
    {"id": "presentes100", "gancho": "5 PRESENTES ATÉ R$ 100", "fala": "Cinco presentes até 100 reais!",
     "preco_max": 100},
    {"id": "cozinha", "gancho": "5 ACHADOS PRA COZINHA", "fala": "Cinco achados pra sua cozinha!",
     "canais": ["casa"], "palavras": r"cozinha|panela|frigideira|air ?fryer|fritadeira|forma|faca|t[áa]bua|"
                                     r"pote|garrafa|caf[ée]|liquidificador|copo|talher|assadeira"},
    {"id": "beleza80", "gancho": "5 ACHADOS DE BELEZA ATÉ R$ 80", "fala": "Cinco achados de beleza até 80 reais!",
     "canais": ["beleza"], "preco_max": 80},
    {"id": "abaixo30", "gancho": "5 ACHADOS ATÉ R$ 30", "fala": "Cinco achados até 30 reais!",
     "preco_max": 30},
    {"id": "descontos", "gancho": "5 MAIORES DESCONTOS DA SEMANA", "fala": "Os cinco maiores descontos da semana!",
     "desconto_min": 0.3},
]


# ------------------------------------------------------------ escolha

def _data(texto: str):
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def ofertas_recentes(dias: int = 7) -> list:
    """[(canal, produto)] postadas nos últimos `dias` dias, com foto e preço."""
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    saida = []
    for canal in CANAIS:
        caminho = RAIZ / "channels" / canal / "posts_log.json"
        if not caminho.exists():
            continue
        for e in json.loads(caminho.read_text(encoding="utf-8")):
            p = e.get("produto_data")
            quando = _data(e.get("postado_em") or "")
            if not p or not quando or quando < limite or not p.get("priceMin"):
                continue
            if not (p.get("imagem") or p.get("imageUrl")):
                continue
            saida.append((canal, dict(p, _canal=canal)))
    return saida


def _nota(p: dict) -> float:
    """Ordem dentro do tema: desconto crível e economia em reais."""
    preco = p["priceMin"] / 100_000
    desc = idv.desconto_valido(p)
    desc_util = min(desc, idv.DESCONTO_MAX_CREDIVEL)  # desconto inflado não ganha ponto extra
    economia = preco / (1 - desc) - preco if desc else 0
    return desc_util * 100 + 15 * math.log10(economia + 1)


def cabe_no_tema(tema: dict, canal: str, p: dict) -> bool:
    preco = p["priceMin"] / 100_000
    if preco < PRECO_MINIMO:
        return False
    if tema.get("canais") and canal not in tema["canais"]:
        return False
    if tema.get("preco_max") and preco > tema["preco_max"]:
        return False
    if tema.get("desconto_min") and not (tema["desconto_min"] <= idv.desconto_valido(p) <= idv.DESCONTO_MAX_CREDIVEL):
        return False
    if tema.get("palavras") and not re.search(tema["palavras"], p.get("productName") or "", re.I):
        return False
    return True


def escolher_itens(tema: dict, ofertas: list, evitar: set = frozenset(), n: int = 5) -> list:
    """[(canal, produto)] na ordem da contagem (5º → 1º), sem nome repetido nem item de Top 5 recente."""
    lista = [(c, p) for c, p in ofertas if cabe_no_tema(tema, c, p) and str(p.get("itemId")) not in evitar]
    lista.sort(key=lambda x: -_nota(x[1]))
    escolhidos, nomes, por_canal = [], set(), {}
    limite_canal = 5 if tema.get("canais") and len(tema["canais"]) == 1 else 2  # temas gerais: variedade
    for canal, p in lista:
        nome = sem_emoji(p.get("_nome") or p.get("productName") or "").lower()[:40]
        if nome in nomes or por_canal.get(canal, 0) >= limite_canal:
            continue
        escolhidos.append((canal, p))
        nomes.add(nome)
        por_canal[canal] = por_canal.get(canal, 0) + 1
        if len(escolhidos) == n:
            break
    return escolhidos[::-1]  # do 5º ao 1º: o melhor fica por último


def escolher(quando: datetime | None = None, evitar: set = frozenset(), ofertas: list | None = None
             ) -> tuple[dict | None, list]:
    """(tema, itens) da edição: rodízio dos temas pela data; pula tema sem 5 ofertas."""
    quando = quando or datetime.now(timezone.utc)
    ofertas = ofertas if ofertas is not None else ofertas_recentes()
    inicio = (quando.toordinal() // 3) % len(TEMAS)  # 2 edições por semana: o tema muda a cada uma
    for k in range(len(TEMAS)):
        tema = TEMAS[(inicio + k) % len(TEMAS)]
        itens = escolher_itens(tema, ofertas, evitar)
        if len(itens) == 5:
            return tema, itens
    return None, []


# ------------------------------------------------------------ roteiro

def trechos(tema: dict, itens: list) -> list:
    """Falas: abertura do tema, um trecho por produto (do 5 ao 1) e fechamento."""
    falas = [tema["fala"]]
    total = len(itens)
    for i, (_, p) in enumerate(itens):
        pos = total - i
        nome = narracao._nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""), 5)
        valor = narracao._reais_falado(p["priceMin"] / 100_000)
        falas.append(f"{'E o número 1' if pos == 1 else f'Número {pos}'}: {nome}, por {valor}.")
    falas.append("Salva pra não perder. Os links tão na bio!")
    return falas


def planejar(n: int, cortes_voz: list | None = None, fim_voz: float | None = None) -> list:
    """Início de cada trecho (capa, produtos, fechamento) + fim, entre 20 e 30 s."""
    if not cortes_voz:
        tempos = [2.5] + [4.2] * n + [3.0]
        lim = [0.0]
        for d in tempos:
            lim.append(lim[-1] + d)
        return [round(x, 3) for x in lim]
    minimos = [1.8] + [2.6] * n + [2.4]
    lim = [0.0] + [c + ATRASO_VOZ for c in cortes_voz]
    lim.append(max(DUR_MIN, min(DUR_MAX, (fim_voz or 0) + ATRASO_VOZ + 1.4)))
    for i in range(1, len(lim)):
        lim[i] = max(lim[i], lim[i - 1] + minimos[i - 1])
    if lim[-1] > DUR_MAX:
        lim[-1] = DUR_MAX
        for i in range(len(lim) - 2, 0, -1):
            lim[i] = min(lim[i], lim[i + 1] - minimos[i])
    return [round(x, 3) for x in lim]


# ------------------------------------------------------------ desenho

class CenaTop5:
    def __init__(self, tema: dict, itens: list, fotos: list, limites: list):
        self.itens, self.lim, self.fotos = itens, limites, fotos
        self.duracao = limites[-1]
        n = len(itens)
        import estilos
        estilo = estilos.escolher("top5")   # o mesmo no vídeo todo
        self.fundos = [idv.fundo_desfocado(f, estilo=estilo) for f in fotos]
        self.fundo_capa = idv.fundo_desfocado(next((f for f in reversed(fotos) if f is not None), None), estilo=estilo)
        self.gancho = idv.texto(tema["gancho"], 112, LARG - 10, 3, cor=BRANCO, reduzir_ate=80)
        self.selo_top = idv.pilula("TOP 5 DO FAFITO", 44, fundo=LARANJA, cor=BRANCO)
        self.miniaturas = [idv.sombra(idv.foto_recortada(f, 330, 330, 1.0, (0.5, 0.5), raio=30), raio=14)
                           if f is not None else None for f in fotos]
        self.fotos_grandes = [idv.sombra(idv.foto_recortada(f, 760, 760, 1.0, (0.5, 0.5)), raio=22, alfa=170)
                              if f is not None else None for f in fotos]
        self.numeros = [self._numero(n - i) for i in range(n)]
        self.nomes, self.precos, self.etiquetas = [], [], []
        for canal, p in itens:
            nome = narracao._nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""), 7)
            self.nomes.append(idv.texto(nome, 56, LARG - 200, 2, cor=CREME))
            ref = idv.preco_referencia(p)
            na_loja = idv.texto(f"Na loja: {reais(ref)}", 50, LARG, 1, cor=CREME) if ref else None
            aqui = idv.texto(f"Aqui: {reais(p['priceMin'] / 100_000)}", 104, LARG, 1, cor=AMARELO,
                             reduzir_ate=72, espessura=8)
            self.precos.append((na_loja, aqui))
            self.etiquetas.append(idv.etiqueta(canal))
        self.salva = idv.texto("SALVA PRA NÃO PERDER", 84, LARG - 140, 2, cor=BRANCO)
        self.marcador = idv.marcador(150)
        self.bio = idv.pilula("LINKS NA BIO", 72, fundo=LARANJA, cor=BRANCO, pad_x=44, pad_y=22)
        self.arroba = idv.texto(idv.ARROBA, 48, LARG, 1, cor=CREME, espessura=4)
        self.mascote = idv.mascote(560)
        self.primeiro = None
        self.primeiro = self.quadro(0.0)

    @staticmethod
    def _numero(n: int) -> Image.Image:
        from cupom_arte import _fonte
        lado = 200
        img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([0, 0, lado - 1, lado - 1], fill=AMARELO + (255,), outline=PRETO + (255,), width=8)
        f = _fonte(112)
        texto = f"#{n}"
        w = d.textlength(texto, font=f)
        d.text(((lado - w) / 2, lado / 2 - 70), texto, font=f, fill=PRETO + (255,))
        return img

    def _trecho(self, t: float) -> tuple[int, float, float]:
        for i in range(len(self.lim) - 1):
            if t < self.lim[i + 1] or i == len(self.lim) - 2:
                return i, t - self.lim[i], self.lim[i + 1] - self.lim[i]
        return len(self.lim) - 2, 0.0, 1.0

    def quadro(self, t: float) -> Image.Image:
        if self.primeiro is not None and t > self.duracao - LOOP:
            a = _suave((t - (self.duracao - LOOP)) / LOOP)
            return Image.blend(self._desenhar(t).convert("RGB"), self.primeiro.convert("RGB"), a).convert("RGBA")
        return self._desenhar(t)

    def _desenhar(self, t: float) -> Image.Image:
        k, tl, dur = self._trecho(t)
        ultimo = len(self.lim) - 2
        if k == 0:  # capa: já completa no 1º quadro (miniatura do vídeo e loop)
            q = self.fundo_capa.copy()
            colar(q, self.selo_top, CENTRO_X, 215)
            colar(q, self.gancho, CENTRO_X, 300 + self.gancho.height / 2, escala=1 + 0.02 * math.sin(t * 8))
            posicoes = [(CENTRO_X - 230, 930, -7), (CENTRO_X + 220, 900, 6), (CENTRO_X - 200, 1270, 5),
                        (CENTRO_X + 210, 1250, -5), (CENTRO_X, 1090, 0)]
            for j, (x, y, ang) in enumerate(posicoes[:len(self.miniaturas)]):
                deriva = 10 * math.sin(t * 2 + j)
                colar(q, self.miniaturas[j], x, y + deriva, angulo=ang)
            return q

        if k == ultimo:  # fechamento
            q = self.fundo_capa.copy()
            e = _entrada(tl, 0.0, 0.3)
            colar(q, self.marcador, SEGURA_X0 + 90, 470, escala=e, angulo=8)
            colar(q, self.salva, CENTRO_X, 640, escala=0.5 + 0.5 * e, alfa=min(1, e * 2))
            e2 = _entrada(tl, 0.35, 0.3)
            colar(q, self.bio, CENTRO_X, 800, escala=e2 * (1 + 0.04 * math.sin(tl * 7)), alfa=min(1, e2 * 2))
            colar(q, self.arroba, CENTRO_X, 890, alfa=min(1, e2 * 2))
            if self.mascote is not None:
                ep = _entrada(tl, 0.15, 0.45)
                quica = abs(math.sin(max(0.0, tl - 0.6) * 6)) * 22 * max(0.0, 1 - (tl - 0.6) / 1.5)
                colar(q, self.mascote, CENTRO_X - 40, 1290 + (1 - ep) * 700 - quica, angulo=5 * math.sin(tl * 7))
            return q

        i = k - 1  # produto
        q = self.fundos[i].copy()
        colar(q, self.etiquetas[i], SEGURA_X0 + self.etiquetas[i].width / 2, 185)
        colar(q, self.nomes[i], CENTRO_X + 90, 300)
        en = _entrada(tl, 0.0, 0.3)
        colar(q, self.numeros[i], SEGURA_X0 + 100, 300, escala=en, angulo=12 * (1 - en))
        if self.fotos_grandes[i] is not None:
            # corte seco na troca + aproximação; na metade, um segundo enquadramento (algo muda a cada ~2 s)
            meio = tl > dur / 2
            z = (1.0 if not meio else 1.08) + 0.05 * (tl / max(dur, 0.1))
            entra = 1 + 0.07 * (1 - _suave(tl / 0.18))
            colar(q, self.fotos_grandes[i], CENTRO_X, 820, escala=z * entra, angulo=0 if not meio else -2)
        na_loja, aqui = self.precos[i]
        y = 1300
        if na_loja is not None:
            colar(q, na_loja, CENTRO_X, y - 20)
            r = _suave((tl - 0.6) / 0.25)
            if r > 0:
                x0 = CENTRO_X - na_loja.width / 2
                ImageDraw.Draw(q).line([x0 - 8, y - 14, x0 - 8 + (na_loja.width + 16) * r, y - 24],
                                       fill=VERMELHO + (255,), width=10)
            y += 90
        ep = _entrada(tl, 0.9, 0.3)
        colar(q, aqui, CENTRO_X, y + 20, escala=0.5 + 0.5 * ep, alfa=min(1, ep * 2))
        return q

    def eventos(self) -> list:
        ev = []
        for t in self.lim[1:-1]:
            ev.append((max(0.0, t - 0.12), "whoosh"))
        for t in self.lim[1:-2]:
            ev.append((t + 0.9, "plim"))
        return ev


# ------------------------------------------------------------ vídeo

def gerar_top5(saida: str, itens: list | None = None, tema: dict | None = None, narrar: bool = True,
               fotos: list | None = None, musica=True, evitar: set = frozenset()) -> tuple[bool, dict | None, list]:
    """Grava o MP4. Devolve (ok, tema, itens usados)."""
    if itens is None or tema is None:
        tema, itens = escolher(evitar=evitar)
    if not tema or len(itens) < 5:
        print("[Top 5] Nenhum tema com 5 ofertas na semana: sem vídeo")
        return False, tema, itens or []
    ffmpeg = _ffmpeg()
    falas = trechos(tema, itens)
    pasta = tempfile.mkdtemp(prefix="fafito-top5-")
    voz = narracao.falar("\n\n".join(falas), os.path.join(pasta, "voz-top5"), ffmpeg) if narrar else None
    tempo, cortes, fim_voz = 1.0, None, None
    if voz:
        sil = audio.silencios(ffmpeg, voz[0])
        cortes = audio.cortes_por_frases(sil, voz[1], falas) or audio.escolher_cortes(sil, voz[1], [len(f) for f in falas])
        arq, seg, tirados = audio.encurtar_pausas(ffmpeg, voz[0], os.path.join(pasta, "voz-curta.wav"))
        voz = (arq, seg)
        limite = DUR_MAX - ATRASO_VOZ - 1.4
        tempo = min(1.25, seg / limite) if seg > limite else 1.0
        fim_voz = seg / tempo
        cortes = [audio.mapear(c, tirados) / tempo for c in cortes]
    limites = planejar(len(itens), cortes, fim_voz)
    duracao = limites[-1]
    print(f"[Top 5] {tema['id']}: {duracao:.1f}s, trechos em {[round(x, 1) for x in limites]}")
    fotos = fotos if fotos is not None else [baixar_foto(p) for _, p in itens]
    cena = CenaTop5(tema, itens, fotos, limites)
    trilha = audio.mixar(ffmpeg, os.path.join(pasta, "trilha.wav"), duracao, voz[0] if voz else None,
                         ATRASO_VOZ, cena.eventos(), musica, tempo)
    entrada_audio = (["-i", trilha] if trilha else ["-i", voz[0]] if voz else
                     ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
    cmd = [ffmpeg, "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L}x{A}", "-r", str(FPS), "-i", "-", *entrada_audio,
           "-af", "apad", "-t", f"{duracao:.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", saida]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(int(round(duracao * FPS))):
            proc.stdin.write(cena.quadro(f / FPS).convert("RGB").tobytes())
    finally:
        proc.stdin.close()
    ok = proc.wait() == 0
    shutil.rmtree(pasta, ignore_errors=True)
    return ok, tema, itens
