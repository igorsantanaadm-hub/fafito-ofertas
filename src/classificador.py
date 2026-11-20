"""
classificador.py — Pergunta a uma IA (GitHub Models, gratuito) se cada produto
é do nicho do canal. Complementa os filtros de palavras do config.yml, que não
dão conta de nomes ambíguos ("Rejunte Marrom Café" em Bebidas).

Uma única requisição por execução avalia a lista inteira de nomes, para caber
no limite gratuito (modelos "low": 150 requisições/dia por conta).

No GitHub Actions, o workflow precisa de `permissions: models: read`; o
GITHUB_TOKEN do próprio workflow é usado, sem secret novo.

Se a IA falhar (limite, rede, resposta estranha), devolve None e o bot segue
só com os filtros de palavras.
"""

import json
import os
import re

import requests

API_URL = "https://models.github.ai/inference/chat/completions"
MODELO = os.getenv("CLASSIFICADOR_MODELO", "openai/gpt-4o-mini")


def _prompt(canal_nome: str, termos: list, nomes: list) -> str:
    lista = "\n".join(f"{i + 1}. {n}" for i, n in enumerate(nomes))
    exemplos = ", ".join(termos[:15]) if termos else ""
    return (
        f"Você filtra ofertas para o canal de Telegram \"{canal_nome}\".\n"
        f"Produtos típicos do canal: {exemplos}.\n\n"
        "Para cada produto abaixo, responda 1 se um seguidor desse canal esperaria "
        "ver esse produto ali, ou 0 se é de outro nicho. Atenção: cores e sabores "
        "não contam (\"Vestido Vinho\" não é bebida; \"Rejunte Marrom Café\" não é café), "
        "e brinquedos não são do nicho a menos que o canal seja infantil.\n\n"
        f"{lista}\n\n"
        f"Responda só com um JSON: {{\"respostas\": [{len(nomes)} números 0 ou 1, na mesma ordem]}}"
    )


def classificar(canal_nome: str, termos: list, nomes: list, timeout: int = 60) -> list | None:
    """Lista de True/False (é do nicho?) na ordem de `nomes`, ou None se não deu."""
    token = os.getenv("GITHUB_TOKEN", "")
    if not token or not nomes:
        return None
    try:
        resp = requests.post(
            API_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
            },
            json={
                "model": MODELO,
                "temperature": 0,
                "messages": [{"role": "user", "content": _prompt(canal_nome, termos, nomes)}],
            },
            timeout=timeout,
        )
    except Exception as e:
        print(f"[Classificador] Erro de rede: {e}")
        return None
    if resp.status_code >= 400:
        print(f"[Classificador] GitHub Models respondeu {resp.status_code}: {resp.text[:300]}")
        return None
    try:
        texto = resp.json()["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", texto, re.S)
        respostas = json.loads(m.group(0))["respostas"]
    except Exception as e:
        print(f"[Classificador] Resposta inesperada ({e}): {resp.text[:300]}")
        return None
    if len(respostas) != len(nomes):
        print(f"[Classificador] Veio {len(respostas)} respostas para {len(nomes)} produtos — ignorando")
        return None
    return [str(r).strip() == "1" for r in respostas]
