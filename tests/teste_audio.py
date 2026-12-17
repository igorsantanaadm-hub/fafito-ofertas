"""
Testes da trilha dos vídeos (src/audio.py): escolha da música, níveis da mixagem, fade,
pasta vazia e o vídeo inteiro com música. Roda SEM internet (precisa do ffmpeg):
  python tests/teste_audio.py
"""

import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import audio  # noqa: E402
from video_oferta import _ffmpeg  # noqa: E402

FF = _ffmpeg()
falhas = []
tmp = Path(tempfile.mkdtemp(prefix="teste-audio-"))


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperado {esperado!r}, veio {obtido!r}")


def perto(nome, obtido, esperado, tol):
    if obtido is None or abs(obtido - esperado) > tol:
        falhas.append(f"{nome}: esperado {esperado}±{tol}, veio {obtido}")


def gerar(destino: Path, expr: str, dur: float):
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"{expr}:d={dur}", "-ac", "2", str(destino)],
                   check=True)


def nivel(arquivo, filtro="anull", inicio=None, fim=None) -> float | None:
    """Volume médio (dB) do arquivo, num trecho e numa faixa de frequência."""
    cadeia = (f"atrim={inicio}:{fim}," if inicio is not None else "") + f"{filtro},volumedetect"
    saida = subprocess.run([FF, "-i", str(arquivo), "-af", cadeia, "-f", "null", "-"],
                           capture_output=True, text=True).stderr
    m = re.search(r"mean_volume: (-?[\d.]+) dB", saida)
    return float(m.group(1)) if m else None


# música = tom grave (200 Hz); voz = tom agudo (1 kHz): dá para medir cada uma separada
MUSICA = tmp / "musica-teste.wav"
VOZ = tmp / "voz.wav"
gerar(MUSICA, "sine=f=200:sample_rate=44100", 40)
gerar(VOZ, "sine=f=1000:sample_rate=44100", 4)
GRAVE, AGUDO = "lowpass=f=400,lowpass=f=400", "highpass=f=700,highpass=f=700"
musica_pura = nivel(MUSICA, GRAVE)

# --- pasta de música
vazia = tmp / "vazia"
vazia.mkdir()
confere("pasta vazia", audio.faixas(vazia), [])
confere("pasta que não existe", audio.faixas(tmp / "nao-existe"), [])
confere("pasta vazia: sem música (só voz)", audio.sortear_musica(FF, 12, vazia), None)

pasta = tmp / "musica"
pasta.mkdir()
(pasta / "liberada.wav").write_bytes(MUSICA.read_bytes())
(pasta / "sem-credito.mp3").write_bytes(b"x")
(pasta / "leia-me.txt").write_text("não é música")
(pasta / "CREDITOS.md").write_text("| liberada.wav | Faixa · Autor | Pixabay Music | Pixabay (sem atribuição) |\n")
confere("só faixa com crédito", [f.name for f in audio.faixas(pasta)], ["liberada.wav"])
for semente in range(5):
    faixa, inicio = audio.sortear_musica(FF, 12, pasta, random.Random(semente))
    confere("sorteia a faixa liberada", faixa.name, "liberada.wav")
    if not 0 <= inicio <= 40 * 0.9 - 12:
        falhas.append(f"início fora da faixa: {inicio}")
inicios = {audio.sortear_musica(FF, 12, pasta, random.Random(s))[1] for s in range(5)}
if len(inicios) < 3:
    falhas.append(f"início não é aleatório: {inicios}")
curta = tmp / "curta"
curta.mkdir()
gerar(curta / "c.wav", "sine=f=200", 5)
(curta / "CREDITOS.md").write_text("c.wav")
confere("faixa mais curta que o vídeo começa do 0", audio.sortear_musica(FF, 12, curta)[1], 0.0)

# --- níveis da mixagem
com_voz = audio.mixar(FF, str(tmp / "com-voz.wav"), 6, str(VOZ), 0.5, musica=(str(MUSICA), 3.0))
confere("mixou com voz", bool(com_voz), True)
perto("música sob a voz em -20 dB", nivel(com_voz, GRAVE, 1, 4) - musica_pura, -20, 1.5)
perto("voz inteira (sem baixar)", nivel(com_voz, AGUDO, 1, 4) - nivel(VOZ, AGUDO), 0, 1.5)

sem_voz = audio.mixar(FF, str(tmp / "sem-voz.wav"), 6, None, musica=(str(MUSICA), 3.0))
perto("sem narração a música sobe para -10 dB", nivel(sem_voz, GRAVE, 1, 4) - musica_pura, -10, 1.5)
# fade in/out de 0,5 s
inicio_fade = nivel(sem_voz, GRAVE, 0, 0.2)
if inicio_fade is None or inicio_fade > nivel(sem_voz, GRAVE, 1, 4) - 4:
    falhas.append(f"sem fade in: {inicio_fade}")
fim_fade = nivel(sem_voz, GRAVE, 5.8, 6)
if fim_fade is None or fim_fade > nivel(sem_voz, GRAVE, 1, 4) - 4:
    falhas.append(f"sem fade out: {fim_fade}")
perto("duração da trilha", audio.duracao(FF, sem_voz), 6, 0.05)

# pasta vazia: vídeo só com a voz (sem quebrar)
so_voz = audio.mixar(FF, str(tmp / "so-voz.wav"), 6, str(VOZ), 0.2, musica=None)
confere("só voz: gerou", bool(so_voz), True)
# na faixa grave só sobra o vazamento da própria voz (igual ao da voz sozinha)
perto("só voz: sem música", nivel(so_voz, GRAVE, 1, 4), nivel(VOZ, GRAVE), 1.5)

# nada (sem voz, sem música): silêncio com a duração certa (as redes exigem faixa de áudio)
mudo = audio.mixar(FF, str(tmp / "mudo.wav"), 3, None, musica=None)
perto("silêncio: duração", audio.duracao(FF, mudo), 3, 0.05)

# efeitos sonoros entram no tempo pedido
fx = audio.mixar(FF, str(tmp / "fx.wav"), 3, None, eventos=[(1.5, "plim")], musica=None)
antes, depois = nivel(fx, "anull", 0.5, 1.4), nivel(fx, "anull", 1.55, 2.0)
if antes is None or depois is None or depois < antes + 30:
    falhas.append(f"plim não tocou em 1,5 s (antes {antes}, depois {depois})")

# voz longa acelerada (atempo) cabe no vídeo
longa = tmp / "voz-longa.wav"
gerar(longa, "sine=f=1000:sample_rate=44100", 8)
acel = audio.mixar(FF, str(tmp / "acel.wav"), 8, str(longa), 0.0, musica=None, tempo_voz=1.25)
if (nivel(acel, AGUDO, 6.6, 7.8) or 0) > -60:
    falhas.append("voz acelerada 1,25x deveria acabar em 6,4 s")

# --- cortes da narração nas pausas
confere("cortes nas pausas", audio.escolher_cortes([(1.0, 1.4), (3.0, 3.5), (4.4, 4.5)], 5.0, [5, 10, 10]),
        [1.2, 3.25])

# --- troca de cena pelas frases: "Na loja, X. Aqui, Y!" tem pausa no meio, mas é uma fala só
falas = ["Calor?", "6 pás.", "Na loja, 300 reais. Aqui, só 189!", "Salva. Link na bio!"]
sil = [(1.0, 1.6), (2.4, 3.0), (3.9, 4.15), (5.0, 5.6), (6.2, 6.4), (7.5, 8.0)]  # (6.2, 6.4) é a menor
confere("frases", [audio.frases(f) for f in falas], [1, 1, 2, 2])
confere("cortes pelas frases", audio.cortes_por_frases(sil, 7.5, falas), [1.3, 2.7, 5.3])
confere("poucas pausas: None", audio.cortes_por_frases(sil[:2], 7.5, falas), None)
confere("mapear antes do corte", audio.mapear(0.5, [(1.2, 1.4)]), 0.5)
confere("mapear dentro do corte", audio.mapear(1.3, [(1.2, 1.4)]), 1.2)
perto("mapear depois do corte", audio.mapear(3.0, [(1.2, 1.4), (2.6, 2.8)]), 2.6, 1e-9)

# pausas longas encurtadas (voz com 1 s de silêncio entre dois tons)
pausada = tmp / "pausada.wav"
subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=500:d=1", "-f", "lavfi", "-i",
                "anullsrc=r=44100:cl=mono:d=1", "-f", "lavfi", "-i", "sine=f=500:d=1", "-filter_complex",
                "[0:a][1:a][2:a]concat=n=3:v=0:a=1", str(pausada)], check=True)
arq, seg, tirados = audio.encurtar_pausas(FF, str(pausada), str(tmp / "pausada-curta.wav"))
perto("pausa encurtada para ~0,32 s", seg, 2.32, 0.08)
confere("ainda tem a pausa", len([s for s in audio.silencios(FF, arq) if 0.2 < s[1] - s[0] < 0.45]), 1)

# --- vídeo inteiro com música (sem voz, sem internet): MP4 com áudio e duração certa
import narracao  # noqa: E402
from PIL import Image  # noqa: E402
from video_oferta import gerar_video  # noqa: E402

p = {"itemId": "t", "productName": "Ventilador de Mesa 6 Pás Silencioso", "priceMin": 18_990_000,
     "priceDiscountRate": 0.45}
mp4 = tmp / "video.mp4"
ok = gerar_video(p, str(mp4), "casa", foto=Image.new("RGBA", (600, 600), (40, 90, 200, 255)), narrar=False,
                 rot=narracao.roteiro_video(p, "casa", usar_ia=False), musica=(str(MUSICA), 2.0))
confere("vídeo gerado", ok, True)
info = subprocess.run([FF, "-i", str(mp4)], capture_output=True, text=True).stderr
confere("vídeo 1080x1920", "1080x1920" in info, True)
confere("vídeo com áudio aac", bool(re.search(r"Audio: aac", info)), True)
perto("vídeo de 12 s", audio.duracao(FF, str(mp4)), 12, 0.1)
perto("música do vídeo em -10 dB (sem narração)", nivel(mp4, GRAVE, 3, 5) - musica_pura, -10, 2)

if falhas:
    print("FALHOU:\n" + "\n".join(falhas))
    sys.exit(1)
print("✅ testes da trilha (música, voz, efeitos e mixagem) ok")
