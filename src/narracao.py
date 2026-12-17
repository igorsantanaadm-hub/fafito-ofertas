"""
narracao.py — Roteiro e voz do vídeo das ofertas (mesmo esquema do Jararaca).

Roteiro (roteiro_video): o Gemini escreve 3 partes a partir do produto, no lugar de ler o título:
  1. gancho: o PROBLEMA que o produto resolve, em pergunta curta ("Tá derretendo de calor?");
  2. benefícios: 2 ou 3 itens curtos ("6 pás", "Silencioso"), só o que o nome do produto mostra;
  3. preço: montado aqui, com os números da loja (a IA nunca escreve preço).
Sem GEMINI_API_KEY, ou se a resposta vier fora das regras, um roteiro por regras (palavras do
nome do produto) entra no lugar: o vídeo nunca deixa de sair.

Voz:
1. Gemini TTS (API oficial, a mesma GEMINI_API_KEY do classificador/redator).
   Voz "Puck" (animada), diferente da do Jararaca, para as marcas não soarem iguais.
2. Reserva: edge-tts (voz do Edge, grátis, sem chave; endpoint não documentado).
3. Se as duas falharem: None, e o vídeo sai sem voz.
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
    # não termina em "16 em" nem num número solto ("Garrafa Térmica Inox 1")
    while len(lista) > 2 and (lista[-1].lower() in _SOLTAS or lista[-1].isdigit()):
        lista.pop()
    return " ".join(lista)


# ------------------------------------------------------------ roteiro do vídeo

GANCHO_MAX = 38      # caracteres do gancho (texto grande na tela)
BENEFICIO_MAX = 24   # caracteres de cada benefício (pílula na tela)

SISTEMA_ROTEIRO = """Você escreve o roteiro de vídeos curtos (Reels/TikTok) do Fafito Ofertas.
Para o produto abaixo, devolva:

GANCHO: UMA pergunta curta (até 38 caracteres) com o PROBLEMA que o produto resolve,
no tom de um amigo ("Tá derretendo de calor?" para ventilador; "Panela grudando tudo?"
para frigideira antiaderente; "Celular morrendo antes do almoço?" para power bank).
Nunca fale o nome do produto, preço ou desconto no gancho. Sem emoji.

BENEFICIOS: 2 ou 3 itens bem curtos (até 24 caracteres cada, 1 a 4 palavras), do mais
forte para o mais fraco ("6 pás", "Silencioso", "Cabe em qualquer canto"). Só o que dá
para saber pelo nome do produto: não invente medida, número, potência, material ou
recurso que não esteja no nome. Todo número que você usar tem que estar no nome.

Regras: português do Brasil, nada de palavrão, política, religião, conteúdo sexual,
promessa de saúde ou exagero ("muda sua vida"). Produto infantil: tom carinhoso.
Responda só com JSON: {"gancho": "...", "beneficios": ["...", "..."]}"""

# gancho por regras: (palavras no nome, pergunta). A primeira que bater vale.
GANCHOS = [
    (r"ventilador|climatizador|circulador|ar[- ]condicionado", "Tá derretendo de calor?"),
    (r"aquecedor|cobertor|manta t[ée]rmica", "Passando frio em casa?"),
    (r"air ?fryer|fritadeira", "Cansou de comida encharcada de óleo?"),
    (r"panela|frigideira|ca[çc]arola|wok", "Sua panela vive grudando?"),
    (r"\bmop\b|esfreg|vassoura|rodo|aspirador|limpeza", "Cansou de limpar a casa toda hora?"),
    (r"organizador|prateleira|gaveteiro|nicho|carrinho|cesto|sapateira", "Casa sempre bagunçada?"),
    (r"lanterna|lumin[áa]ria|l[âa]mpada|\bled\b|refletor|luz", "Cantinho escuro em casa?"),
    (r"fone|headphone|headset|earbud|\btws\b", "Cansou de fone ruim?"),
    (r"caixa de som|soundbar|speaker", "Rolê sem som bom?"),
    (r"power ?bank|carregador|bateria externa", "Celular morrendo antes do almoço?"),
    (r"c[âa]mera de seguran|c[âa]mera ip|babá eletr", "Quer ver sua casa de qualquer lugar?"),
    (r"microfone|lapela", "Áudio dos seus vídeos tá ruim?"),
    (r"projetor", "Quer uma tela de cinema em casa?"),
    (r"mouse|teclado|monitor|suporte de notebook", "Seu setup tá pedindo upgrade?"),
    (r"smartwatch|rel[óo]gio inteligente|smartband", "Ainda sem relógio inteligente?"),
    (r"celular|smartphone", "Celular lento te irritando?"),
    (r"cafeteira|caf[ée]", "Café de manhã demorando demais?"),
    (r"liquidificador|mixer|processador", "Cansou de cortar tudo na mão?"),
    (r"garrafa|squeeze|t[ée]rmica|copo", "Sua água esquenta rápido?"),
    (r"travesseiro|colch[ãa]o|len[çc]ol", "Dormindo mal?"),
    (r"toalha|tapete|cortina", "Casa sem aquele toque caprichado?"),
    (r"secador|chapinha|escova alisadora|modelador", "Cabelo dando trabalho todo dia?"),
    (r"perfume|col[ôo]nia|body splash", "Querendo um cheiro marcante?"),
    (r"t[êe]nis|sapat|sand[áa]lia", "Pé doendo no fim do dia?"),
    (r"mochila|mala|bolsa", "Bolsa que não cabe nada?"),
    (r"ra[çc][ãa]o|petisco|arranhador|comedouro|coleira|caminha", "Seu pet merece um mimo?"),
    (r"halter|anilha|el[áa]stico|tapete de yoga|corda de pular|academia", "Sem tempo pra academia?"),
    (r"fralda|len[çc]o umedecido|mamadeira|chupeta|beb[êe]", "Bebê dando trabalho?"),
    (r"livro|romance|mang[áa]|box", "Procurando a próxima leitura?"),
]
GANCHO_NICHO = {
    "casa": "Sua casa tá pedindo isso?", "tech": "Seu setup tá pedindo isso?",
    "moda": "Sem nada pra vestir?", "beleza": "Rotina de beleza sem graça?",
    "pet": "Seu pet merece um mimo?", "fitness": "Treino sem resultado?",
    "baby": "Bebê dando trabalho?", "livros": "Procurando a próxima leitura?",
}

# benefícios por regras: (expressão no nome, texto; \\1 = número achado)
BENEFICIOS_REGRAS = [
    (r"(\d+)\s*p[áa]s\b", r"\1 pás"),
    (r"(\d+(?:[.,]\d+)?)\s*(?:l|litros?)\b", r"\1 litros"),
    (r"(\d+)\s*(?:pe[çc]as|p[çc]s)\b", r"\1 peças"),
    (r"(\d+)\s*(?:mah)\b", r"\1 mAh"),
    (r"(\d+)\s*(?:gb)\b", r"\1 GB"),
    (r"(\d{3,4})\s*w\b", r"\1 W de potência"),
    (r"(\d+)\s*(?:velocidades|n[íi]veis)\b", r"\1 velocidades"),
    (r"bluetooth\s*(\d\.\d)", r"Bluetooth \1"),
    (r"cancelamento de ru[íi]do|\banc\b", "Cancela ruído"),
    (r"sem fio|wireless", "Sem fio"),
    (r"\b4k\b", "Imagem 4K"),
    (r"full ?hd|1080p", "Full HD"),
    (r"silencios", "Silencioso"),
    (r"antiaderente", "Antiaderente"),
    (r"\binox\b|a[çc]o inoxid", "Inox"),
    (r"port[áa]til", "Portátil"),
    (r"recarreg[áa]vel", "Recarregável"),
    (r"prova d.?[áa]gua|\bipx?\d\b|imperme[áa]vel", "À prova d'água"),
    (r"\bsolar(es)?\b", "Energia solar"),
    (r"dobr[áa]vel", "Dobrável"),
    (r"\bsmart\b|wi-?fi|alexa", "Smart"),
    (r"vis[ãa]o noturna|\bir\b|infravermelho", "Visão noturna"),
    (r"\bled\b", "Luz LED"),
    (r"silicone", "Silicone"),
    (r"ergon[ôo]mic", "Ergonômico"),
    (r"bivolt", "Bivolt"),
]


def _numeros(texto: str) -> set:
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", texto or "")}


def _beneficios_regras(p: dict) -> list:
    nome = " ".join(str(p.get(k) or "") for k in ("productName", "_nome"))
    achados = []
    for padrao, texto in BENEFICIOS_REGRAS:
        m = re.search(padrao, nome, re.I)
        if not m or re.search(r"\bou\s*$", nome[:m.start()], re.I):
            continue  # "1 ou 3 peças": quantidade que depende da variação, não vira benefício
        b = m.expand(texto) if "\\1" in texto else texto
        if b.lower() not in {x.lower() for x in achados}:
            achados.append(b)
        if len(achados) == 3:
            return achados
    # a chamada do redator, quando curta, vira benefício ("NÃO GRUDA NADA NA AIR FRYER")
    from identidade import sem_emoji
    chamada = sem_emoji(p.get("_chamada") or "").strip()
    if chamada and len(chamada) <= BENEFICIO_MAX and len(achados) < 3:
        achados.append(chamada.capitalize())
    if len(achados) < 2 and p.get("freeShipping"):
        achados.append("Frete grátis")
    nota = p.get("ratingStar")
    try:
        if len(achados) < 2 and nota and float(nota) >= 4.5:
            achados.append(f"Nota {float(nota):.1f} de 5".replace(".", ","))
    except (TypeError, ValueError):
        pass
    for extra in ("Fácil de usar", "Ótimo custo-benefício"):
        if len(achados) >= 2:
            break
        achados.append(extra)
    return achados[:3]


def _gancho_regras(p: dict, canal: str | None) -> str:
    nome = " ".join(str(p.get(k) or "") for k in ("productName", "_nome"))
    for padrao, gancho in GANCHOS:
        if re.search(padrao, nome, re.I):
            return gancho
    return GANCHO_NICHO.get(canal or "", "Olha o que eu achei pra você!")


def validar_roteiro_ia(dados: dict, p: dict) -> dict | None:
    """Confere a resposta do Gemini; None se não servir (aí entra o roteiro por regras)."""
    from identidade import sem_emoji
    if not isinstance(dados, dict):
        return None
    gancho = sem_emoji(dados.get("gancho") or "").strip()
    bens = dados.get("beneficios") or []
    if not gancho or len(gancho) > GANCHO_MAX + 6 or not isinstance(bens, list):
        return None
    if re.search(r"\d|r\$|reais|%|desconto", gancho, re.I):
        return None  # preço/número no gancho: o preço vem por último
    nomes = " ".join(str(p.get(k) or "") for k in ("productName", "_nome"))
    permitidos = _numeros(nomes)
    limpos = []
    for b in bens:
        b = sem_emoji(b).strip().rstrip(".!")
        if not b or len(b) > BENEFICIO_MAX + 4 or re.search(r"r\$|reais|%|desconto|frete", b, re.I):
            continue
        if not _numeros(b) <= permitidos:
            continue  # número que não está no nome do produto: inventado
        if b.lower() not in {x.lower() for x in limpos}:
            limpos.append(b)
    if len(limpos) < 2:
        return None
    if not gancho.endswith(("?", "!")):
        gancho += "?"
    return {"gancho": gancho, "beneficios": limpos[:3]}


def _roteiro_ia(p: dict, canal: str | None) -> dict | None:
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if not chave:
        return None
    from classificador import GEMINI_MODELO, GEMINI_RESERVA, _post
    import json
    nome = (p.get("productName") or "")[:200]
    pedido = f"{SISTEMA_ROTEIRO}\n\nNicho: {canal or 'geral'}\nProduto: {nome}"
    if p.get("_chamada"):
        pedido += f"\nChamada do redator (pode inspirar o benefício): {p['_chamada']}"
    for modelo in (GEMINI_MODELO, GEMINI_RESERVA):
        resp = _post(f"Roteiro Gemini ({modelo})",
                     f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                     {"x-goog-api-key": chave, "Content-Type": "application/json"},
                     {"contents": [{"parts": [{"text": pedido}]}],
                      "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"}},
                     espera_429=False, prazo=60)
        if resp is None:
            continue
        try:
            texto = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            dados = json.loads(re.search(r"\{.*\}", texto, re.S).group(0))
        except Exception as e:  # noqa: BLE001
            print(f"[Roteiro] Resposta inesperada ({e})")
            continue
        ok = validar_roteiro_ia(dados, p)
        if ok:
            return ok
        print(f"[Roteiro] Resposta fora das regras, usando o roteiro por regras: {dados}")
        return None
    return None


def fala_preco(p: dict) -> str:
    """'Na loja, 189 reais. Aqui, só 79 e 90!' (sem 'Na loja' se o desconto passar de 60%)."""
    from identidade import preco_referencia
    preco = p["priceMin"] / 100_000
    ref = preco_referencia(p)
    aqui = _reais_falado(preco)
    if re.search(r" e \d\d$", aqui):
        aqui = aqui.replace(" reais e ", " e ")  # "189 e 90", como se fala
    elif re.search(r" e \d$", aqui):
        aqui += " centavos"  # "37 reais e 3 centavos" (e não "37 e 3")
    if ref:
        return f"Na loja, {_reais_falado(ref, centavos=False)}. Aqui, só {aqui}!"
    return f"Aqui, sai por só {aqui}!"


FALA_CTA = "Salva pra não perder. Link na bio!"


def roteiro_video(p: dict, canal: str | None = None, usar_ia: bool = True) -> dict:
    """{gancho, beneficios[2-3], preco (fala), falas[...], fonte: 'ia'|'regras'}.
    falas = gancho, um benefício por fala, preço e chamada final (uma cena cada)."""
    canal = canal or p.get("_canal")
    base = _roteiro_ia(p, canal) if usar_ia else None
    fonte = "ia" if base else "regras"
    if not base:
        base = {"gancho": _gancho_regras(p, canal), "beneficios": _beneficios_regras(p)}
    preco = fala_preco(p)
    falas = [base["gancho"]] + [b if b.endswith(("!", "?", ".")) else b + "." for b in base["beneficios"]]
    falas += [preco, FALA_CTA]
    print(f"[Roteiro] ({fonte}) {' | '.join(falas)}")
    return {"gancho": base["gancho"], "beneficios": base["beneficios"], "preco": preco,
            "falas": falas, "fonte": fonte}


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
        proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy") or None  # aiohttp não lê o proxy sozinho
        asyncio.run(edge_tts.Communicate(texto, VOZ_EDGE, rate="+15%", proxy=proxy).save(destino_mp3))
        saida = subprocess.run([ffmpeg, "-i", destino_mp3], capture_output=True, text=True).stderr
        h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", saida).groups()
        return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception as e:
        print(f"[Voz] edge-tts falhou: {e}")
        return None


def narrar(p: dict, pasta: str, ffmpeg: str, rot: dict | None = None) -> tuple[str, float] | None:
    """(arquivo de áudio, segundos) da narração da oferta, ou None (vídeo sem voz).
    As falas vão separadas por linha em branco: a pausa entre elas marca a troca de cena."""
    rot = rot or roteiro_video(p)
    base = os.path.join(pasta, f"voz-{str(p.get('itemId', 'x')).replace('/', '_')}")
    return falar("\n\n".join(rot["falas"]), base, ffmpeg)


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
