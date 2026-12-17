"""
audio.py — Trilha dos vídeos do Fafito: voz + música de fundo + efeitos sonoros, num WAV só.

Música (assets/musica/):
- Só faixas que VOCÊ baixou à mão do Pixabay Music ou da Biblioteca de Áudio do YouTube, sem
  exigência de atribuição, e que estão listadas em assets/musica/CREDITOS.md (faixa fora da lista
  não toca: evita subir música sem licença conferida). Nada é baixado daqui.
- Uma faixa sorteada por vídeo, começando num ponto aleatório, com fade in/out de 0,5 s.
- Com narração: a música fica em -20 dB (baixa sob a voz). Sem narração: sobe para -10 dB.
- Pasta vazia (ou sem faixa listada nos créditos): o vídeo sai só com a voz e um aviso no log.

Efeitos (gerados aqui com o ffmpeg, sem arquivo de terceiros): "whoosh" na troca de cena,
"pop" em cada benefício e "plim" (caixa registradora) no preço.
"""

from __future__ import annotations

import os
import random
import re
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA_MUSICA = RAIZ / "assets" / "musica"
EXTENSOES = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac"}

GANHO_MUSICA_COM_VOZ_DB = -20.0
GANHO_MUSICA_SEM_VOZ_DB = -10.0
FADE = 0.5
TAXA = 44100

# efeitos: expressão do aevalsrc e duração (s)
EFEITOS = {
    # varrida de ruído filtrado subindo
    "whoosh": ("0.35*(random(0)*2-1)*sin(PI*t/0.32)", 0.32, "highpass=f=900,lowpass=f=5000"),
    # bolha curta descendo de tom
    "pop": ("0.6*sin(2*PI*(900-1400*t)*t)*exp(-28*t)", 0.14, None),
    # dois tons de sino (caixa registradora)
    "plim": ("0.42*(sin(2*PI*1318.5*t)+0.8*sin(2*PI*1975.5*t))*exp(-5*t)*gte(t\\,0.09)"
             "+0.45*sin(2*PI*2637*t)*exp(-30*t)", 0.75, None),
}


def faixas(pasta: Path | str = PASTA_MUSICA) -> list[Path]:
    """Faixas da pasta que estão listadas em CREDITOS.md (as outras são ignoradas com aviso)."""
    pasta = Path(pasta)
    if not pasta.is_dir():
        return []
    arquivos = sorted(f for f in pasta.iterdir() if f.suffix.lower() in EXTENSOES and f.is_file())
    creditos = pasta / "CREDITOS.md"
    texto = creditos.read_text(encoding="utf-8").lower() if creditos.exists() else ""
    ok = []
    for f in arquivos:
        if f.name.lower() in texto:
            ok.append(f)
        else:
            print(f"[Música] {f.name} não está em CREDITOS.md: não vou usar (anote nome, fonte e licença)")
    return ok


def duracao(ffmpeg: str, arquivo: str) -> float:
    saida = subprocess.run([ffmpeg, "-i", str(arquivo)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", saida)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def sortear_musica(ffmpeg: str, dur_video: float, pasta: Path | str = PASTA_MUSICA,
                   rng: random.Random | None = None) -> tuple[Path, float] | None:
    """(faixa, segundo de início) sorteados; None com aviso se não houver faixa."""
    rng = rng or random.Random()
    lista = faixas(pasta)
    if not lista:
        print(f"[Música] AVISO: nenhuma faixa em {pasta} (com crédito em CREDITOS.md): vídeo sai só com a voz")
        return None
    faixa = rng.choice(lista)
    total = duracao(ffmpeg, str(faixa))
    # começa num ponto aleatório, deixando o vídeo inteiro dentro da faixa (pula os 10% finais)
    folga = total * 0.9 - dur_video
    inicio = round(rng.uniform(0, folga), 2) if folga > 0 else 0.0
    print(f"[Música] {faixa.name} a partir de {inicio:.1f}s (faixa de {total:.0f}s)")
    return faixa, inicio


def _efeito(ffmpeg: str, nome: str, pasta: str) -> str:
    destino = os.path.join(pasta, f"sfx-{nome}.wav")
    if not os.path.exists(destino):
        expr, dur, filtro = EFEITOS[nome]
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi",
               "-i", f"aevalsrc={expr}:s={TAXA}:d={dur}"]
        if filtro:
            cmd += ["-af", filtro]
        subprocess.run(cmd + ["-ac", "1", destino], check=True)
    return destino


def ganho_musica(tem_voz: bool) -> float:
    return GANHO_MUSICA_COM_VOZ_DB if tem_voz else GANHO_MUSICA_SEM_VOZ_DB


def montar_comando(ffmpeg: str, saida: str, duracao_video: float, voz: str | None = None,
                   atraso_voz: float = 0.0, musica: tuple[str, float] | None = None,
                   efeitos: list[tuple[float, str]] | None = None, tempo_voz: float = 1.0) -> list:
    """Comando ffmpeg que grava a trilha final (WAV estéreo 44,1 kHz) com duracao_video segundos.
    efeitos: [(segundo, arquivo wav)]. tempo_voz > 1 acelera a voz (atempo) para caber no vídeo."""
    entradas, cadeias, rotulos = [], [], []
    d = f"{duracao_video:.3f}"
    if voz:
        entradas += ["-i", voz]
        ms = int(round(atraso_voz * 1000))
        acel = f"atempo={tempo_voz:.3f}," if abs(tempo_voz - 1) > 1e-3 else ""
        cadeias.append(f"[{_indice(entradas)}:a]aformat=sample_rates={TAXA}:channel_layouts=stereo,"
                       f"{acel}adelay={ms}:all=1,apad,atrim=0:{d}[voz]")
        rotulos.append("[voz]")
    if musica:
        arquivo, inicio = musica
        entradas += ["-stream_loop", "-1", "-ss", f"{inicio:.2f}", "-i", str(arquivo)]
        g = ganho_musica(bool(voz))
        cadeias.append(f"[{_indice(entradas)}:a]aformat=sample_rates={TAXA}:channel_layouts=stereo,"
                       f"atrim=0:{d},asetpts=N/SR/TB,volume={g}dB,"
                       f"afade=t=in:st=0:d={FADE},afade=t=out:st={max(0.0, duracao_video - FADE):.3f}:d={FADE}[mus]")
        rotulos.append("[mus]")
    for i, (t, arq) in enumerate(efeitos or []):
        entradas += ["-i", arq]
        idx = _indice(entradas)
        cadeias.append(f"[{idx}:a]aformat=sample_rates={TAXA}:channel_layouts=stereo,volume=-6dB,"
                       f"adelay={int(round(max(0.0, t) * 1000))}:all=1[fx{i}]")
        rotulos.append(f"[fx{i}]")
    if not rotulos:  # nada: silêncio (algumas redes exigem faixa de áudio)
        entradas += ["-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate={TAXA}"]
        rotulos.append(f"[{_indice(entradas)}:a]")
    n = len(rotulos)
    mix = (f"{''.join(rotulos)}amix=inputs={n}:duration=longest:normalize=0," if n > 1
           else f"{rotulos[0]}anull,")
    cadeias.append(f"{mix}apad,atrim=0:{d},alimiter=limit=0.89:level=disabled[saida]")
    return [ffmpeg, "-y", "-loglevel", "error", *entradas, "-filter_complex", ";".join(cadeias),
            "-map", "[saida]", "-ac", "2", "-ar", str(TAXA), "-c:a", "pcm_s16le", saida]


def _indice(entradas: list) -> int:
    """Índice da última entrada (-i) da lista."""
    return sum(1 for x in entradas if x == "-i") - 1


def mixar(ffmpeg: str, saida: str, duracao_video: float, voz: str | None = None, atraso_voz: float = 0.0,
          eventos: list[tuple[float, str]] | None = None, musica: tuple[str, float] | None | bool = True,
          tempo_voz: float = 1.0) -> str | None:
    """Grava a trilha em `saida` (WAV). eventos: [(segundo, "whoosh"|"pop"|"plim")].
    musica=True sorteia da pasta; None/False = sem música; (arquivo, início) = essa faixa.
    Devolve o caminho, ou None se o ffmpeg falhar (o vídeo então sai com a voz pura)."""
    pasta = os.path.dirname(os.path.abspath(saida))
    if musica is True:
        musica = sortear_musica(ffmpeg, duracao_video)
    efeitos = []
    for t, nome in eventos or []:
        try:
            efeitos.append((t, _efeito(ffmpeg, nome, pasta)))
        except Exception as e:  # noqa: BLE001 — efeito é enfeite: sem ele o vídeo sai igual
            print(f"[Áudio] efeito {nome} não gerou ({e})")
    cmd = montar_comando(ffmpeg, saida, duracao_video, voz, atraso_voz, musica or None, efeitos, tempo_voz)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"[Áudio] mixagem falhou: {r.stderr[-400:]}")
        return None
    return saida


# ------------------------------------------------------------ cortes da narração

def silencios(ffmpeg: str, arquivo: str) -> list:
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


def escolher_cortes(silencios_: list, total: float, pesos: list) -> list:
    """Para cada divisa esperada (pelo tamanho do texto), o silêncio mais perto (do Jararaca)."""
    # As pausas entre os trechos são bem mais longas que as de dentro da frase:
    # quando há silêncios longos suficientes, só eles servem de corte
    longos = [s for s in silencios_ if s[0] > 0.3 and s[1] < total - 0.3]
    maior = max((f - i for i, f in longos), default=0)
    longos = [s for s in longos if (s[1] - s[0]) >= 0.55 * maior]
    if len(longos) >= len(pesos) - 1:
        silencios_ = longos
    soma = sum(pesos) or 1
    cortes, acumulado, anterior = [], 0, 0.0
    for peso in pesos[:-1]:
        acumulado += peso
        esperado = total * acumulado / soma
        folga = max(1.5, total * 0.12)
        melhor = None
        for ini, fim in silencios_:
            meio = (ini + fim) / 2
            if meio <= anterior + 0.3 or abs(meio - esperado) > folga:
                continue
            if melhor is None or abs(meio - esperado) < abs(melhor - esperado):
                melhor = meio
        corte = melhor if melhor is not None else max(esperado, anterior + 0.3)
        cortes.append(round(corte, 3))
        anterior = corte
    return cortes
