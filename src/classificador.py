"""
classificador.py — Decide se cada produto é do nicho do canal. Complementa os
filtros de palavras do config.yml, que não dão conta de nomes ambíguos
("Rejunte Marrom Café" em Bebidas).

Usa o Gemini Flash-Lite do Google, no plano gratuito. Precisa do secret
GEMINI_API_KEY (chave grátis em aistudio.google.com). Uma requisição por
execução avalia a lista inteira de candidatos.

Testado em 19/11 e descartado: modelo local de embeddings (fastembed,
paraphrase-multilingual-MiniLM), que acertou só 62% da bateria e barrava
até "Ração Golden Cães" no Pet.

Se der erro, devolve None e o bot segue só com os filtros de palavras.
(O GitHub Models, que seria a opção sem chave, foi encerrado em 30/07/2026.)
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
    "beleza": "cosméticos, perfumaria, cuidados com pele e cabelo",
    "casa": "utilidades domésticas, cozinha, cama mesa e banho, decoração",
    "moda": "roupas, calçados, bolsas e acessórios de vestuário",
    "bebidas": "bebidas: vinho, cerveja, destilados, café, chá, água e acessórios de bar",
    "fitness": "academia, exercício, esporte e suplemento esportivo",
    "livros": "livros, quadrinhos e papelaria",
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


# -------------------------------------------------------------------- gemini
GEMINI_MODELO = os.getenv("GEMINI_MODELO", "gemini-flash-lite-latest")


def _prompt(canal: str, nomes: list) -> str:
    lista = "\n".join(f"{i + 1}. {n}" for i, n in enumerate(nomes))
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


def classificar_gemini(canal: str, nomes: list) -> list | None:
    chave = os.getenv("GEMINI_API_KEY", "")
    if not chave or not nomes:
        return None
    for tentativa in range(2):
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODELO}:generateContent",
                headers={"x-goog-api-key": chave, "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": _prompt(canal, nomes)}]}],
                      "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}},
                timeout=60,
            )
        except Exception as e:
            print(f"[Classificador] Gemini: erro de rede: {e}")
            return None
        if resp.status_code != 429 or tentativa:
            break
        # limite por minuto: espera o tempo que o Google pede (até 60s) e tenta de novo
        espera = re.search(r'"retryDelay":\s*"(\d+)', resp.text)
        espera = min(int(espera.group(1)) + 1 if espera else 30, 60)
        print(f"[Classificador] Gemini pediu para esperar (429): {_motivo_429(resp)} — aguardando {espera}s")
        time.sleep(espera)
    if resp.status_code >= 400:
        motivo = _motivo_429(resp) if resp.status_code == 429 else resp.text[:300]
        print(f"[Classificador] Gemini respondeu {resp.status_code}: {motivo}")
        return None
    try:
        texto = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        respostas = json.loads(re.search(r"\{.*\}", texto, re.S).group(0))["respostas"]
    except Exception as e:
        print(f"[Classificador] Gemini: resposta inesperada ({e}): {resp.text[:300]}")
        return None
    if len(respostas) != len(nomes):
        print(f"[Classificador] Gemini: {len(respostas)} respostas para {len(nomes)} produtos — ignorando")
        return None
    return [str(r).strip() == "1" for r in respostas]
