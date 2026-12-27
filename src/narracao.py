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

GANCHO_MAX = 70      # caracteres do gancho (texto de capa, em até 4 linhas)
BENEFICIO_MAX = 24   # caracteres de cada benefício (pílula na tela)

# Modelos de gancho (estilo dos perfis de achadinhos). O código escolhe o modelo, sem repetir
# o do vídeo anterior; o Gemini só adapta as lacunas ao produto. destaque = palavra que vai
# na caixa colorida da capa; nucleo = o que a versão adaptada tem que manter.
MODELOS_GANCHO = [
    {"id": "porcaria", "molde": "Coisas que comprei achando que era porcaria mas me apaixonei",
     "destaque": "porcaria", "nucleo": r"porcaria"},
    {"id": "doido", "molde": "Me chamaram de doido por comprar, agora todo mundo pede o link",
     "destaque": "doido", "nucleo": r"\bdoid[oa]\b"},
    {"id": "presente", "molde": "POV: você encontrou o presente que {pessoa} vai amar",
     "destaque": "presente", "nucleo": r"presente"},
    {"id": "troque", "molde": "Troque {coisa velha}... por isso",
     "destaque": "isso", "nucleo": r"^troque\b.*\bisso\b"},
    {"id": "nao_vejam", "molde": "Que {pessoa} não {veja/vejam} isso 😱",
     "destaque": "isso", "nucleo": r"n[ãa]o vej"},
    {"id": "julguei", "molde": "Julguei antes, mas depois que testei não vivo mais sem",
     "destaque": "julguei", "nucleo": r"julguei"},
]
_MODELO = {m["id"]: m for m in MODELOS_GANCHO}

SISTEMA_ROTEIRO = """Você escreve o roteiro de vídeos curtos (Reels/TikTok) do Fafito Ofertas, um perfil
de achadinhos. Para o produto abaixo, devolva:

GANCHO: use o MODELO DE GANCHO dado, adaptando só as partes entre chaves ao produto
(quem vai amar o presente, o que o produto substitui, quem não pode ver). Mantenha as outras
palavras do modelo. Até 70 caracteres. Nunca ponha preço, desconto ou número no gancho.

BENEFICIOS: 2 ou 3 itens bem curtos (até 24 caracteres cada, 1 a 4 palavras), do mais
forte para o mais fraco ("6 pás", "Silencioso", "Cabe em qualquer canto"). Só o que dá
para saber pelo nome do produto: não invente medida, número, potência, material ou
recurso que não esteja no nome. Todo número que você usar tem que estar no nome.

DESCRICAO: 2 ou 3 frases curtas para a legenda, sobre o produto e o benefício principal,
no tom de amigo que achou uma coisa boa. Sem preço, sem desconto, sem hashtag, até 220 caracteres.

PALAVRAS: 4 a 6 palavras-chave de busca, minúsculas ("achadinhos", "shopee", "presente",
"casa", o tipo do produto).

Regras: português do Brasil, nada de palavrão, política, religião, conteúdo sexual,
promessa de saúde ou exagero ("muda sua vida"). Produto infantil: tom carinhoso.
Responda só com JSON: {"gancho": "...", "beneficios": ["...", "..."], "descricao": "...",
"palavras": ["...", "..."]}"""

# "Troque X… por isso": o que o produto substitui (expressão no nome, coisa velha)
TROCAS = [
    (r"air ?fryer|fritadeira", "a fritura no óleo"),
    (r"\bmop\b|esfreg|rodo", "o pano de chão"),
    (r"aspirador", "a vassoura"),
    (r"organizador|gaveteiro|sapateira|prateleira|cesto", "a bagunça"),
    (r"fone|earbud|\btws\b", "o fone com fio"),
    (r"power ?bank|bateria externa", "a caça por tomada"),
    (r"ventilador|climatizador|circulador", "o calorão"),
    (r"lanterna|lumin[áa]ria|refletor|l[âa]mpada", "a lanterna do celular"),
    (r"garrafa|squeeze|t[ée]rmica", "o copo descartável"),
    (r"panela|frigideira|antiaderente", "a panela que gruda"),
    (r"mouse|teclado", "o mouse velho"),
    (r"smartwatch|rel[óo]gio inteligente|smartband", "o relógio comum"),
    (r"cafeteira", "o café coado na pressa"),
    (r"escova (el[ée]trica|alisadora)|secador|chapinha", "a escova comum"),
    (r"carregador", "o carregador lento"),
]
# quem vai amar o presente / quem não pode ver, por nicho
PESSOA_PRESENTE = {"casa": "sua mãe", "tech": "seu namorado", "beleza": "sua melhor amiga",
                   "moda": "sua irmã", "pet": "todo dono de pet", "fitness": "seu amigo da academia",
                   "baby": "toda mamãe", "livros": "quem ama ler"}
NAO_VEJAM = {"baby": "as crianças", "tech": "seu chefe", "pet": "seu cachorro",
             "beleza": "sua irmã", "moda": "sua irmã"}
_INFANTIL = r"infantil|crian[çc]a|brinquedo|beb[êe]|kids|boneca|carrinho de controle"


def _texto_produto(p: dict) -> str:
    return " ".join(str(p.get(k) or "") for k in ("productName", "_nome"))


def _troca(p: dict) -> str | None:
    nome = _texto_produto(p)
    for padrao, velho in TROCAS:
        if re.search(padrao, nome, re.I):
            return velho
    return None


def modelos_possiveis(p: dict) -> list:
    """Modelos que fazem sentido para o produto ("Troque…" só quando sabemos o que ele substitui)."""
    return [m["id"] for m in MODELOS_GANCHO if m["id"] != "troque" or _troca(p)]


def escolher_modelo(p: dict, evitar: str | None = None, rng=None) -> str:
    """Sorteia o modelo de gancho, nunca o mesmo do vídeo anterior (`evitar`)."""
    import random
    rng = rng or random
    opcoes = [m for m in modelos_possiveis(p) if m != evitar] or [m for m in _MODELO if m != evitar]
    return rng.choice(opcoes)


def gancho_regras(p: dict, canal: str | None, modelo: str) -> str:
    """O modelo preenchido sem IA."""
    canal = canal or p.get("_canal")
    if modelo == "presente":
        return f"POV: você encontrou o presente que {PESSOA_PRESENTE.get(canal or '', 'quem você ama')} vai amar"
    if modelo == "troque":
        return f"Troque {_troca(p) or 'o de sempre'}... por isso"
    if modelo == "nao_vejam":
        quem = "as crianças" if re.search(_INFANTIL, _texto_produto(p), re.I) else NAO_VEJAM.get(canal or "", "sua mãe")
        verbo = "vejam" if quem.startswith(("as ", "os ")) else "veja"
        return f"Que {quem} não {verbo} isso 😱"
    return _MODELO[modelo]["molde"]


def destaque_do_gancho(gancho: str, modelo: str | None) -> str:
    """A palavra que vai na caixa colorida: a do modelo; se sumiu, a palavra mais longa."""
    from identidade import sem_emoji
    alvo = _MODELO.get(modelo or "", {}).get("destaque")
    palavras = re.findall(r"[\wÀ-ÿ]+", sem_emoji(gancho))
    if alvo and any(w.lower() == alvo for w in palavras):
        return alvo
    return max(palavras, key=len) if palavras else ""


def fala_do_gancho(gancho: str) -> str:
    """Como o gancho é falado: sem emoji e sem o "POV:" (que a voz lê mal)."""
    from identidade import sem_emoji
    fala = re.sub(r"^\s*POV\s*:\s*", "", sem_emoji(gancho), flags=re.I).strip()
    fala = re.sub(r"\s*(\.\.\.|…)\s*", ", ", fala)
    fala = fala[:1].upper() + fala[1:]
    return fala if fala.endswith(("!", "?", ".")) else fala + "!"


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


LOJAS = {"aliexpress": "aliexpress", "amazon": "amazon", "shopee": "shopee", "lomadee": "lomadee",
         "ml": "mercado livre", "mercadolivre": "mercado livre"}
PALAVRAS_NICHO = {"casa": ["casa", "utilidades"], "tech": ["tecnologia", "gadgets"], "beleza": ["beleza", "autocuidado"],
                  "moda": ["moda", "look"], "pet": ["pet", "cachorro"], "fitness": ["fitness", "treino"],
                  "baby": ["bebê", "maternidade"], "livros": ["livros", "leitura"]}


def _tipo_produto(p: dict) -> str:
    """Primeiras palavras do nome ("air fryer", "ventilador"), para a busca."""
    from identidade import sem_emoji
    nome = re.sub(r"[^\wÀ-ÿ ]", " ", sem_emoji(_texto_produto(p))).lower().split()
    genericas = {"mini", "kit", "novo", "nova", "original", "super", "smart", "premium", "conjunto", "par", "jogo"}
    nome = [w for w in nome if not w.isdigit() and w not in _SOLTAS and w not in genericas and len(w) > 2][:1]
    return " ".join(nome)


def palavras_regras(p: dict, canal: str | None) -> list:
    canal = canal or p.get("_canal")
    saida = ["achadinhos"]
    loja = LOJAS.get(str(p.get("fonte") or "").lower()) or str(p.get("_loja") or "").lower()
    if loja:
        saida.append(loja)
    tipo = _tipo_produto(p)
    if tipo:
        saida.append(tipo)
    saida += PALAVRAS_NICHO.get(canal or "", [])
    saida.append("presente")
    vistos, final = set(), []
    for w in saida:
        if w and w not in vistos:
            vistos.add(w)
            final.append(w)
    return final[:6]


def descricao_regras(p: dict, beneficios: list) -> str:
    palavras = []
    for w in (p.get("_nome") or p.get("productName") or "").split():
        if any(c.isdigit() for c in w) or len(palavras) == 6:
            break  # corta na especificação ("40cm", "4L", "5.4")
        palavras.append(w)
    nome = _nome_curto(" ".join(palavras), 6) or "Esse achado"
    bens = [b[:1].lower() + b[1:] for b in beneficios]
    lista = bens[0] if len(bens) == 1 else ", ".join(bens[:-1]) + " e " + bens[-1]
    return f"{nome}: {lista}.\nAchei e precisava te mostrar."


def validar_roteiro_ia(dados: dict, p: dict, modelo: str | None = None) -> dict | None:
    """Confere a resposta do Gemini; None se não servir (aí entra o roteiro por regras).
    O gancho tem que manter o núcleo do modelo pedido; descrição/palavras ruins são trocadas
    pelas de regras (não derrubam o roteiro)."""
    from identidade import sem_emoji
    if not isinstance(dados, dict):
        return None
    gancho = re.sub(r"\s+", " ", str(dados.get("gancho") or "")).strip()
    bens = dados.get("beneficios") or []
    if not sem_emoji(gancho) or len(gancho) > GANCHO_MAX + 6 or not isinstance(bens, list):
        return None
    if re.search(r"\d|r\$|reais|%|desconto", gancho, re.I):
        return None  # preço/número no gancho: o preço vem por último
    if "{" in gancho or "}" in gancho:
        return None  # lacuna do modelo sem preencher
    if modelo and not re.search(_MODELO[modelo]["nucleo"], sem_emoji(gancho), re.I):
        return None  # fugiu do modelo
    permitidos = _numeros(_texto_produto(p))
    limpos = []
    for b in bens:
        b = sem_emoji(str(b)).strip().rstrip(".!")
        if not b or len(b) > BENEFICIO_MAX + 4 or re.search(r"r\$|reais|%|desconto|frete", b, re.I):
            continue
        if not _numeros(b) <= permitidos:
            continue  # número que não está no nome do produto: inventado
        if b.lower() not in {x.lower() for x in limpos}:
            limpos.append(b)
    if len(limpos) < 2:
        return None
    saida = {"gancho": gancho, "beneficios": limpos[:3]}
    desc = re.sub(r"[ \t]+", " ", sem_emoji(str(dados.get("descricao") or ""))).strip()
    if (desc and len(desc) <= 300 and not re.search(r"r\$|reais|%|desconto|#", desc, re.I)
            and _numeros(desc) <= permitidos):
        saida["descricao"] = desc
    pal = dados.get("palavras")
    if isinstance(pal, list):
        pal = [re.sub(r"[^\wÀ-ÿ ]", "", str(w)).strip().lower() for w in pal]
        pal = [w for w in pal if w and len(w) <= 30][:6]
        if len(pal) >= 3:
            saida["palavras"] = pal
    return saida


def _roteiro_ia(p: dict, canal: str | None, modelo: str) -> dict | None:
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if not chave:
        return None
    from classificador import GEMINI_MODELO, GEMINI_RESERVA, _post
    import json
    nome = (p.get("productName") or "")[:200]
    pedido = (f"{SISTEMA_ROTEIRO}\n\nMODELO DE GANCHO: {_MODELO[modelo]['molde']}\n"
              f"Nicho: {canal or 'geral'}\nProduto: {nome}")
    if p.get("_chamada"):
        pedido += f"\nChamada do redator (pode inspirar o benefício): {p['_chamada']}"
    for m in (GEMINI_MODELO, GEMINI_RESERVA):
        resp = _post(f"Roteiro Gemini ({m})",
                     f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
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
        ok = validar_roteiro_ia(dados, p, modelo)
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


FALA_CTA = "Comenta quero que eu te mando o link!"


def roteiro_video(p: dict, canal: str | None = None, usar_ia: bool = True,
                  evitar_modelo: str | None = None, modelo: str | None = None, rng=None) -> dict:
    """{gancho, destaque, modelo, beneficios[2-3], preco (fala), falas[...], descricao, palavras,
    fonte: 'ia'|'regras'}.
    falas = gancho, um benefício por fala, preço e chamada final (uma cena cada).
    modelo: um de MODELOS_GANCHO; se não vier, sorteia um diferente de `evitar_modelo`."""
    canal = canal or p.get("_canal")
    modelo = modelo if modelo in _MODELO else escolher_modelo(p, evitar_modelo, rng)
    base = _roteiro_ia(p, canal, modelo) if usar_ia else None
    fonte = "ia" if base else "regras"
    if not base:
        base = {"gancho": gancho_regras(p, canal, modelo), "beneficios": _beneficios_regras(p)}
    base.setdefault("descricao", descricao_regras(p, base["beneficios"]))
    base.setdefault("palavras", palavras_regras(p, canal))
    preco = fala_preco(p)
    falas = [fala_do_gancho(base["gancho"])]
    falas += [b if b.endswith(("!", "?", ".")) else b + "." for b in base["beneficios"]]
    falas += [preco, FALA_CTA]
    print(f"[Roteiro] ({fonte}, modelo {modelo}) {' | '.join(falas)}")
    return {"gancho": base["gancho"], "destaque": destaque_do_gancho(base["gancho"], modelo),
            "modelo": modelo, "beneficios": base["beneficios"], "preco": preco, "falas": falas,
            "descricao": base["descricao"], "palavras": base["palavras"], "fonte": fonte}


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


def _gemini(texto: str, destino: str, estilo: str | None = None) -> float | None:
    chave = os.getenv("GEMINI_API_KEY", "").strip()
    if not chave:
        return None
    corpo = {"contents": [{"parts": [{"text": f"{estilo or ESTILO} Leia exatamente o texto abaixo, sem acrescentar "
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


def falar(texto: str, base: str, ffmpeg: str, estilo: str | None = None) -> tuple[str, float] | None:
    """Narra qualquer texto (Gemini, reserva edge-tts). base: caminho sem extensão.
    estilo: como a voz do Gemini deve soar (padrão: o das ofertas)."""
    seg = _gemini(texto, base + ".wav", estilo)
    if seg:
        print(f"[Voz] Gemini ({VOZ_GEMINI}) {seg:.1f}s: {texto}")
        return base + ".wav", seg
    seg = _edge(texto, base + ".mp3", ffmpeg)
    if seg:
        print(f"[Voz] edge-tts {seg:.1f}s: {texto}")
        return base + ".mp3", seg
    return None
