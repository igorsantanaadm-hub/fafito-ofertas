"""
classificador.py — Decide se cada produto é do nicho do canal. Complementa os
filtros de palavras do config.yml, que não dão conta de nomes ambíguos
("Rejunte Marrom Café" em Bebidas).

Usa o Gemini Flash-Lite do Google, no plano gratuito. Precisa do secret
GEMINI_API_KEY (chave grátis em aistudio.google.com). Uma requisição por
execução avalia a lista inteira de candidatos. Se o Flash-Lite falhar, tenta o
Gemini Flash (mesma chave) e, se existir GROQ_API_KEY, o Groq (ver PROVEDORES).

Testado em 19/11 e descartado: modelo local de embeddings (fastembed,
paraphrase-multilingual-MiniLM), que acertou só 62% da bateria e barrava
até "Ração Golden Cães" no Pet.

Se todos falharem, devolve None e o bot segue só com os filtros de palavras.
Também descartados: GitHub Models (encerrado em 30/07/2026) e modelos grátis do
OpenRouter (50 consultas/dia por conta e a lista de modelos grátis muda sempre).
"""

import json
import os
import re
import time
from pathlib import Path

import requests
import yaml

RAIZ = Path(__file__).parent.parent

# Descrições curtas por canal (o nome e os termos de busca do config.yml completam)
DESCRICAO = {
    "tech": "eletrônicos e tecnologia",
    "pet": "produtos para cachorro, gato, peixes de aquário, pássaros e outros animais de estimação",
    "beleza": "cosméticos, perfumaria, cuidados com pele e cabelo, barbear e depilação "
              "(barbeador, aparador de pelos, depilador)",
    "casa": "utilidades domésticas, cozinha, cama mesa e banho, decoração, jardinagem e área externa "
            "(plantas, mangueira, churrasqueira, iluminação solar), acessórios de bar e café "
            "(taça, copo, abridor, moedor; não a bebida alcoólica em si) e ferramentas "
            "(furadeira, parafusadeira, jogo de chaves); não peças ou acessórios de carro",
    "moda": "roupas, calçados, bolsas, acessórios de vestuário, joias, óculos de sol e de grau "
            "e relógios de pulso (adulto, nada infantil)",
    "bebidas": "bebidas: vinho, cerveja, destilados, café, chá, água e acessórios de bar",
    "fitness": "academia, exercício, esporte, ciclismo (bicicleta adulta, aro 26/29) e suplemento esportivo",
    "livros": "livros, mangás, HQs/quadrinhos, bíblias e leitores digitais (Kindle); "
              "NÃO é do nicho: papelaria (caneta, lápis, caderno, agenda, planner, estojo, marca-texto)",
    "baby": "bebê e infância: fralda, mamadeira, enxoval, brinquedo infantil",
    "automotivo": "carro e moto (acessórios, peças, som, limpeza) e ferramentas elétricas e manuais "
                  "(furadeira, parafusadeira, esmerilhadeira, lixadeira, politriz, jogo de chaves)",
    "oculos": "óculos de sol, óculos de grau, armações e lentes de contato",
    "relogios": "relógios de pulso e smartwatches",
    "jardim": "jardinagem, plantas, piscina, churrasqueira e móveis e itens de área externa e praia",
}


def _canais() -> dict:
    textos = {}
    for canal, desc in DESCRICAO.items():
        p = RAIZ / f"channels/{canal}/config.yml"
        termos = (yaml.safe_load(open(p, encoding="utf-8")) or {}).get("termos") or [] if p.exists() else []
        textos[canal] = f"{desc}: {', '.join(termos[:15])}"
    return textos


# ------------------------------------------------------------------ consulta
# Ordem de tentativa (todas gratuitas). Se uma falhar (erro, limite, resposta
# torta), tenta a próxima; se todas falharem, classificar() devolve None.
#   1. Gemini Flash-Lite  — GEMINI_API_KEY (testado: 97% sozinho na bateria)
#   2. Gemini Flash       — mesma chave, cota separada por modelo
#   3. Groq (GPT-OSS 120B) — só se existir o secret GROQ_API_KEY (console.groq.com,
#                           grátis, sem cartão). Opcional.
GEMINI_MODELO = os.getenv("GEMINI_MODELO", "gemini-flash-lite-latest")
GEMINI_RESERVA = os.getenv("GEMINI_RESERVA", "gemini-flash-latest")
GROQ_MODELO = os.getenv("GROQ_MODELO", "openai/gpt-oss-120b")  # o Llama 3.3 saiu do plano grátis em 16/08/2026


SEM_NICHO = "geral"  # "canal" especial: 1 = não cabe em nenhum nicho (sai direto no Geral)
NICHOS_ATIVOS = ("tech", "pet", "beleza", "casa", "moda", "fitness", "livros", "baby")


def _prompt(canal: str, nomes: list) -> str:
    lista = "\n".join(f"{i + 1}. {n}" for i, n in enumerate(nomes))
    if canal == SEM_NICHO:
        nichos = "\n".join(f"- {DESCRICAO[c]}" for c in NICHOS_ATIVOS)
        return (
            f"Um site de ofertas tem canais destes assuntos:\n{nichos}\n\n"
            "Para cada produto abaixo, responda 1 só se ele NÃO cabe em nenhum desses canais e é uma compra "
            "comum de família (mercado, chocolate, café, limpeza, carro, papelaria, viagem...). Responda 0 se "
            "cabe em algum canal, se é cupom ou lista sem produto definido, ou se é bebida alcoólica, cigarro, "
            "vape, remédio, arma, aposta ou produto adulto.\n\n"
            f"{lista}\n\n"
            f"Responda só com JSON: {{\"respostas\": [{len(nomes)} números 0 ou 1, na mesma ordem]}}"
        )
    return (
        f"Você filtra ofertas para um canal de Telegram de {_canais()[canal]}.\n\n"
        "Para cada produto abaixo, responda 1 se um seguidor desse canal esperaria ver "
        "esse produto ali, ou 0 se é de outro nicho. Cores e sabores não contam "
        "(\"Vestido Vinho\" não é bebida; \"Rejunte Marrom Café\" não é café). Brinquedo "
        "só é do nicho se o canal for de bebê/infância.\n\n"
        f"{lista}\n\n"
        f"Responda só com JSON: {{\"respostas\": [{len(nomes)} números 0 ou 1, na mesma ordem]}}"
    )


def _motivo_429(resp) -> str:
    """Qual limite estourou (por minuto ou por dia), lido do erro do Google."""
    try:
        detalhes = resp.json()["error"].get("details") or []
        cotas = [v.get("quotaId", "") for d in detalhes for v in d.get("violations") or []]
        if cotas:
            return ", ".join(sorted(set(cotas)))
    except Exception:
        pass
    return resp.text[:800]


def _votos(texto: str, n: int, quem: str) -> list | None:
    """Lê {"respostas": [...]} do texto do modelo; None se vier torto."""
    try:
        respostas = json.loads(re.search(r"\{.*\}", texto, re.S).group(0))["respostas"]
    except Exception as e:
        print(f"[Classificador] {quem}: resposta inesperada ({e}): {texto[:300]}")
        return None
    if len(respostas) != n:
        print(f"[Classificador] {quem}: {len(respostas)} respostas para {n} produtos — ignorando")
        return None
    return [str(r).strip() == "1" for r in respostas]


def _anotar_cota(url: str, resp) -> None:
    """Vigia de riscos (10/12/2026): anota o pedido na cota grátis (dados/cotas.json, que a Central lê)."""
    try:
        import cotas
        servico = "groq" if "groq.com" in url else "gemini"
        conta = cotas.apelido(servico, os.getenv("GROQ_API_KEY" if servico == "groq" else "GEMINI_API_KEY", ""))
        if resp.status_code < 400:
            cotas.contar(servico, 1, conta)
        elif resp.status_code == 429:
            texto = (_motivo_429(resp) if servico == "gemini" else "") + " " + resp.text[:500]
            diaria = cotas.eh_cota_diaria_groq if servico == "groq" else cotas.eh_cota_diaria_google
            if diaria(texto):  # só a cota do DIA conta como esgotada; a por minuto passa sozinha
                cotas.esgotou(servico, conta)
    except Exception as e:  # anotar nunca pode atrapalhar o post
        print(f"[Cotas] não anotei o pedido ({e})")


def _post(quem: str, url: str, headers: dict, corpo: dict, espera_429: bool, prazo: int = 60):
    """POST com uma nova tentativa no 429 por minuto e no 500/503 (sobrecarga). Devolve a resposta ou None."""
    for tentativa in range(2):
        try:
            resp = requests.post(url, headers=headers, json=corpo, timeout=prazo)
        except Exception as e:
            print(f"[Classificador] {quem}: erro de rede: {e}")
            return None
        if tentativa:
            break
        if resp.status_code in (500, 503):
            # "high demand": pico passageiro no Google, costuma passar em segundos
            print(f"[Classificador] {quem} respondeu {resp.status_code} (sobrecarga) — tentando de novo em 10s")
            time.sleep(10)
            continue
        if resp.status_code != 429 or not espera_429:
            break
        motivo = _motivo_429(resp)
        if "PerDay" in motivo:  # cota diária: esperar não adianta, passa para a reserva
            break
        espera = re.search(r'"retryDelay":\s*"(\d+)', resp.text)
        espera = min(int(espera.group(1)) + 1 if espera else 30, 60)
        print(f"[Classificador] {quem} pediu para esperar (429): {motivo} — aguardando {espera}s")
        time.sleep(espera)
    _anotar_cota(url, resp)
    if resp.status_code >= 400:
        motivo = _motivo_429(resp) if resp.status_code == 429 else resp.text[:300]
        print(f"[Classificador] {quem} respondeu {resp.status_code}: {motivo}")
        return None
    return resp


def classificar_gemini(canal: str, nomes: list, modelo: str = GEMINI_MODELO) -> list | None:
    chave = os.getenv("GEMINI_API_KEY", "")
    if not chave or not nomes:
        return None
    quem = f"Gemini ({modelo})"
    resp = _post(
        quem,
        f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
        {"x-goog-api-key": chave, "Content-Type": "application/json"},
        {"contents": [{"parts": [{"text": _prompt(canal, nomes)}]}],
         "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}},
        espera_429=True,
        prazo=60 if "lite" in modelo else 120,  # o Flash "pensa" antes e demora mais
    )
    if resp is None:
        return None
    try:
        texto = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception as e:
        print(f"[Classificador] {quem}: resposta inesperada ({e}): {resp.text[:300]}")
        return None
    return _votos(texto, len(nomes), quem)


def classificar_gemini_reserva(canal: str, nomes: list) -> list | None:
    return classificar_gemini(canal, nomes, GEMINI_RESERVA)


def classificar_groq(canal: str, nomes: list) -> list | None:
    chave = os.getenv("GROQ_API_KEY", "")
    if not chave or not nomes:
        return None
    quem = f"Groq ({GROQ_MODELO})"
    resp = _post(
        quem,
        "https://api.groq.com/openai/v1/chat/completions",
        {"Authorization": f"Bearer {chave}", "Content-Type": "application/json"},
        {"model": GROQ_MODELO, "temperature": 0,
         # o gpt-oss "pensa" antes de responder: pouco basta para um 0 ou 1, e gasta menos cota
         **({"reasoning_effort": "low"} if "gpt-oss" in GROQ_MODELO else {}),
         "response_format": {"type": "json_object"},
         "messages": [{"role": "user", "content": _prompt(canal, nomes)}]},
        espera_429=False,
    )
    if resp is None:
        return None
    try:
        texto = resp.json()["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"[Classificador] {quem}: resposta inesperada ({e}): {resp.text[:300]}")
        return None
    return _votos(texto, len(nomes), quem)


PROVEDORES = [
    (f"Gemini {GEMINI_MODELO}", "GEMINI_API_KEY", classificar_gemini),
    (f"Gemini {GEMINI_RESERVA}", "GEMINI_API_KEY", classificar_gemini_reserva),
    (f"Groq {GROQ_MODELO}", "GROQ_API_KEY", classificar_groq),
]


def classificar(canal: str, nomes: list) -> tuple[list | None, str]:
    """
    Vota 1/0 em cada nome tentando os provedores na ordem. Devolve (votos, provedor)
    ou (None, "") se nenhum respondeu — aí o bot segue só com os filtros de palavras.
    """
    if (canal not in DESCRICAO and canal != SEM_NICHO) or not nomes:
        return None, ""
    for nome, var, fn in PROVEDORES:
        if not os.getenv(var, ""):
            continue
        votos = fn(canal, nomes)
        if votos is not None:
            return votos, nome
    return None, ""
