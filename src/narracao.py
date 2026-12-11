"""
narracao.py — Voz do vídeo das ofertas (mesmo esquema do Jararaca).

1. Gemini TTS (API oficial, a mesma GEMINI_API_KEY do classificador/redator).
   Voz "Puck" (animada), diferente da do Jararaca, para as marcas não soarem iguais.
2. Reserva: edge-tts (voz do Edge, grátis, sem chave; endpoint não documentado).
3. Se as duas falharem: None, e o vídeo sai sem voz.

O roteiro é montado aqui (sem gastar outra chamada de IA), sem ler a chamada:
nome curto, "de X por Y", desconto e "link na bio".
"""

import base64
import os
import re
import subprocess
import wave

import requests

MODELO_TTS = os.getenv("GEMINI_TTS_MODELO", "gemini-3.1-flash-tts-preview")
VOZ_GEMINI = os.getenv("GEMINI_TTS_VOZ", "Puck")
VOZ_EDGE = "pt-BR-AntonioNeural"
ESTILO = ("Narre em português do Brasil, com voz animada e natural, como um amigo que achou "
          "uma promoção muito boa e quer contar rapidinho. Ritmo ágil, sem pausas longas.")


def _reais_falado(v: float, centavos: bool = True) -> str:
    """95.35 → '95 reais e 35 centavos' (a voz lê melhor que 'R$ 95,35'); centavos=False arredonda."""
    inteiro, cent = int(v), round((v - int(v)) * 100)
    if cent == 100:
        inteiro, cent = inteiro + 1, 0
    if not centavos:
        return f"{round(v)} reais"
    return f"{inteiro} reais" + (f" e {cent}" if cent else "")


_SOLTAS = {"de", "da", "do", "das", "dos", "com", "e", "em", "para", "pra", "p", "a", "o", "sem", "por"}


def _nome_curto(nome: str, palavras: int = 6) -> str:
    # corta a especificação depois de " - ", " | ", ", " ou "(" (não a vírgula de "4,8V")
    nome = re.split(r"\s+[-–|]\s+|,\s+|\s*\(", nome)[0]
    lista = nome.split()[:palavras]
    while len(lista) > 2 and lista[-1].lower() in _SOLTAS:  # não termina em "16 em"
        lista.pop()
    return " ".join(lista)


GANCHOS = ["Olha o que eu achei!", "Para tudo, olha isso!", "Achei um precinho bom!",
           "Corre que tá barato!", "Você não vai acreditar nesse preço!"]


def gancho(p: dict) -> str:
    """A frase de abertura do Fafito (fixa pelo itemId): a voz fala e o balão mostra."""
    from fafito_apresentador import escolher
    return escolher(GANCHOS, p.get("itemId", ""))


def roteiro(p: dict, com_gancho: bool = False) -> str:
    from video_oferta import sem_emoji
    # A chamada (texto acima da foto) não é lida: a voz começa pelo produto.
    # com_gancho: com o Fafito apresentando, ele abre com uma frase curta (fixa pelo itemId)
    nome = _nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""))
    preco = p["priceMin"] / 100_000
    desc = p.get("priceDiscountRate") or 0
    partes = []
    if com_gancho:
        partes.append(gancho(p))
    if 0 < desc < 1:
        de = round(preco / (1 - desc))
        partes.append(f"{nome}, de {de} por só {_reais_falado(preco)}, {round(desc * 100)} por cento off!")
    else:
        partes.append(f"{nome} por só {_reais_falado(preco)}!")
    partes.append("Link na bio!")
    return " ".join(partes)


def _duracao_wav(arquivo: str) -> float:
    with wave.open(arquivo) as w:
        return w.getnframes() / float(w.getframerate())


def _anotar_voz(resp, chave: str) -> None:
    """Vigia de riscos (10/12/2026): anota o pedido de voz na cota grátis (dados/cotas.json, que a Central lê)."""
    try:
        import cotas
        conta = cotas.apelido("gemini", chave)
        if resp.status_code < 400:
            cotas.contar("voz", 1, conta)
        elif resp.status_code == 429 and cotas.eh_cota_diaria_google(resp.text[:1000]):
            cotas.esgotou("voz", conta)
    except Exception as e:
        print(f"[Cotas] não anotei a voz ({e})")


def _gemini(texto: str, destino: str) -> float | None:
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if not chave:
        return None
    corpo = {"contents": [{"parts": [{"text": f"{ESTILO} Leia exatamente o texto abaixo, sem acrescentar "
                                              f"nem tirar palavras:\n\n{texto}"}]}],
             "generationConfig": {"responseModalities": ["AUDIO"],
                                  "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOZ_GEMINI}}}}}
    try:
        resp = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODELO_TTS}:generateContent",
                             headers={"x-goog-api-key": chave}, json=corpo, timeout=180)
        _anotar_voz(resp, chave)  # vigia de riscos (10/12/2026)
        if resp.status_code == 429:
            print("[Voz] Cota grátis de voz do Gemini acabou hoje — tentando a reserva")
            return None
        if resp.status_code >= 400:
            print(f"[Voz] Gemini respondeu {resp.status_code}: {resp.text[:200]}")
            return None
        partes = resp.json()["candidates"][0]["content"]["parts"]
        dado = next(x["inlineData"] for x in partes if x.get("inlineData", {}).get("data"))
        taxa = int((re.search(r"rate=(\d+)", dado.get("mimeType", "")) or [0, 24000])[1])
        with wave.open(destino, "wb") as w:  # PCM 16 bits mono cru → WAV
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(taxa)
            w.writeframes(base64.b64decode(dado["data"]))
        return _duracao_wav(destino)
    except Exception as e:
        print(f"[Voz] Gemini falhou: {e}")
        return None


def _edge(texto: str, destino_mp3: str, ffmpeg: str) -> float | None:
    try:
        import asyncio
        import edge_tts  # pip install edge-tts
        asyncio.run(edge_tts.Communicate(texto, VOZ_EDGE, rate="+15%").save(destino_mp3))
        saida = subprocess.run([ffmpeg, "-i", destino_mp3], capture_output=True, text=True).stderr
        h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", saida).groups()
        return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception as e:
        print(f"[Voz] edge-tts falhou: {e}")
        return None


def narrar(p: dict, pasta: str, ffmpeg: str, gancho: bool = False) -> tuple[str, float] | None:
    """(arquivo de áudio, segundos) da narração da oferta, ou None (vídeo sem voz)."""
    base = os.path.join(pasta, f"voz-{str(p.get('itemId', 'x')).replace('/', '_')}")
    return falar(roteiro(p, gancho), base, ffmpeg)


def falar(texto: str, base: str, ffmpeg: str) -> tuple[str, float] | None:
    """Narra qualquer texto (Gemini, reserva edge-tts). base: caminho sem extensão."""
    seg = _gemini(texto, base + ".wav")
    if seg:
        print(f"[Voz] Gemini ({VOZ_GEMINI}) {seg:.1f}s: {texto}")
        return base + ".wav", seg
    seg = _edge(texto, base + ".mp3", ffmpeg)
    if seg:
        print(f"[Voz] edge-tts {seg:.1f}s: {texto}")
        return base + ".mp3", seg
    return None
