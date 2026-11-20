"""
classificador.py — Decide se cada produto é do nicho do canal. Complementa os
filtros de palavras do config.yml, que não dão conta de nomes ambíguos
("Rejunte Marrom Café" em Bebidas). Dois jeitos, ambos gratuitos:

1. embeddings (local): modelo multilíngue pequeno (fastembed, roda na CPU do
   GitHub Actions, sem conta nem chave). Compara o nome do produto com a
   descrição de todos os canais e de alguns nichos "de fora"; aprova se o
   canal certo for o mais parecido.

2. gemini: IA do Google, plano gratuito (Flash-Lite). Precisa do secret
   GEMINI_API_KEY (chave grátis em aistudio.google.com). Uma requisição por
   execução avalia a lista inteira.

Se der erro, devolve None e o bot segue só com os filtros de palavras.
(O GitHub Models, que seria a opção sem chave, foi encerrado em 30/07/2026.)
"""

import json
import os
import re
from pathlib import Path

import requests
import yaml

RAIZ = Path(__file__).parent.parent

# Nichos que não são de nenhum canal, mas aparecem muito na busca solta da Lomadee
NICHOS_DE_FORA = {
    "_construcao": "material de construção e reforma: rejunte, argamassa, tinta de parede, piso, torneira, ferramenta de pedreiro",
    "_farmacia": "remédios e farmácia: comprimido, xarope, suplemento vitamínico, complemento alimentar, pomada",
    "_moveis": "móveis: sofá, cadeira de escritório, guarda-roupa, cama, mesa, estante",
    "_eletro": "eletrodomésticos de cozinha: fogão, cooktop, geladeira, aquecedor de água, purificador",
    "_brinquedo": "brinquedos: boneco, playset, carrinho de brinquedo, pelúcia, blocos de montar",
    "_alimentos": "alimentos e mercearia: grão-de-bico, arroz, feijão, biscoito, chocolate, molho",
}

# Descrições curtas por canal (o nome e os termos de busca do config.yml completam)
DESCRICAO = {
    "tech": "eletrônicos e tecnologia",
    "pet": "produtos para cachorro, gato e animais de estimação",
    "beleza": "cosméticos, perfumaria, cuidados com pele e cabelo",
    "casa": "utilidades domésticas, cozinha, cama mesa e banho, decoração",
    "moda": "roupas, calçados, bolsas e acessórios de vestuário",
    "bebidas": "bebidas: vinho, cerveja, destilados, café, chá, água e acessórios de bar",
    "fitness": "academia, exercício, esporte e suplemento esportivo",
    "livros": "livros, quadrinhos e papelaria",
    "baby": "bebê e infância: fralda, mamadeira, enxoval, brinquedo infantil",
    "automotivo": "acessórios automotivos e ferramentas",
    "oculos": "óculos de sol, óculos de grau, armações e lentes de contato",
    "relogios": "relógios de pulso e smartwatches",
    "jardim": "jardinagem, piscina, churrasqueira e área externa",
}


def _canais() -> dict:
    textos = {}
    for canal, desc in DESCRICAO.items():
        p = RAIZ / f"channels/{canal}/config.yml"
        termos = (yaml.safe_load(open(p, encoding="utf-8")) or {}).get("termos") or [] if p.exists() else []
        textos[canal] = f"{desc}: {', '.join(termos[:15])}"
    return textos


# ---------------------------------------------------------------- embeddings
_modelo = {}


def classificar_embeddings(canal: str, nomes: list) -> list | None:
    try:
        import numpy as np
        from fastembed import TextEmbedding
    except ImportError:
        print("[Classificador] fastembed não instalado (pip install fastembed)")
        return None
    try:
        if "m" not in _modelo:
            _modelo["m"] = TextEmbedding("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
            rotulos = {**_canais(), **NICHOS_DE_FORA}
            _modelo["rotulos"] = list(rotulos)
            _modelo["vet"] = np.array(list(_modelo["m"].embed(list(rotulos.values()))))
        m, rot, vet = _modelo["m"], _modelo["rotulos"], _modelo["vet"]
        prod = np.array(list(m.embed(nomes)))
        sim = (prod / np.linalg.norm(prod, axis=1, keepdims=True)) @ \
              (vet / np.linalg.norm(vet, axis=1, keepdims=True)).T
        aceitos = {canal} | ({"_brinquedo"} if canal == "baby" else set())
        return [rot[i] in aceitos for i in sim.argmax(axis=1)]
    except Exception as e:
        print(f"[Classificador] Erro no modelo local: {e}")
        return None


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


def classificar_gemini(canal: str, nomes: list) -> list | None:
    chave = os.getenv("GEMINI_API_KEY", "")
    if not chave or not nomes:
        return None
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
    if resp.status_code >= 400:
        print(f"[Classificador] Gemini respondeu {resp.status_code}: {resp.text[:300]}")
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
