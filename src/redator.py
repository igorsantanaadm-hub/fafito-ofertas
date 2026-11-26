"""
redator.py — Chamada com personalidade (e sinopse, no canal Livros) escrita por IA.

Uma linha curta e divertida antes do nome do produto, no estilo dos canais
grandes ("ESSE VAI FICAR DE HERANÇA", "AIR FRYER DE 5L CABE TUDO").
No canal Livros, também uma sinopse de 2-3 linhas quando o modelo conhece o livro.

Usa o Gemini do Google no plano gratuito, com a mesma GEMINI_API_KEY do
classificador. Sem a chave, ou se a chamada falhar, devolve {} e o post sai
normal, sem chamada: o redator nunca impede uma oferta de sair.
"""

import json
import os
import re

from classificador import GEMINI_MODELO, _post

SISTEMA = """Você escreve para o Fafito Ofertas, canais de promoções no Telegram.
Para cada produto, escreva uma CHAMADA: uma frase curta (até 45 caracteres), em
MAIÚSCULAS, no tom de um amigo que achou uma promoção boa e quer contar. Pode ter
humor, gíria leve e um emoji no máximo. Exemplos do tom: "ESSE VAI FICAR DE HERANÇA",
"AIR FRYER DE 5L CABE TUDO", "DÊ DESCANSO PRO SEU MONITOR DE 60HZ".

Regras da chamada:
- Fale só do que dá para saber pelo nome do produto. Não invente característica,
  medida, preço, desconto, prazo, estoque ou "menor preço da história".
- Nada de palavrão, conteúdo sexual, política, religião (mesmo para Bíblia: fale do
  produto, não da fé) ou piada com grupos de pessoas.
- Bebida alcoólica: sem incentivar exagero; nada de "beba", "encher a cara".
- Produto infantil: tom carinhoso, sem duplo sentido.

SINOPSE (só quando o pedido disser que é do canal Livros): 2 ou 3 frases, até 280
caracteres, sem spoiler do final, contando do que o livro trata. Só escreva se você
conhece de fato esse livro pelo título e autor; se não tiver certeza de qual livro é,
ou se for livro infantil de atividades/colorir, devolva sinopse vazia. Em qualquer
outro canal, sinopse sempre vazia."""

def ativo() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def escrever(p: dict, canal: str | None) -> dict:
    """{"chamada": "...", "sinopse": "..."} para o produto; {} sem chave ou em erro."""
    if not ativo():
        return {}
    nome = (p.get("productName") or "")[:200]
    pedido = (f"{SISTEMA}\n\nResponda só com JSON no formato "
              f'{{"chamada": "...", "sinopse": "..."}}.\n\nCanal: {canal or "geral"}\nProduto: {nome}')
    resp = _post(
        "Redator Gemini",
        f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODELO}:generateContent",
        {"x-goog-api-key": os.getenv("GEMINI_API_KEY", ""), "Content-Type": "application/json"},
        {"contents": [{"parts": [{"text": pedido}]}],
         "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"}},
        espera_429=False,  # cota por minuto estourada: o post sai sem chamada, sem atrasar
        prazo=60,
    )
    if resp is None:
        return {}
    try:
        texto = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        dados = json.loads(re.search(r"\{.*\}", texto, re.S).group(0))
    except Exception as e:
        print(f"[Redator] Resposta inesperada ({e}) — post sem chamada")
        return {}

    chamada = " ".join(str(dados.get("chamada", "")).split())[:60].upper()
    sinopse = " ".join(str(dados.get("sinopse", "")).split())[:320] if canal == "livros" else ""
    print(f"[Redator] {chamada or '(sem chamada)'} — {nome[:40]}")
    return {k: v for k, v in (("chamada", chamada), ("sinopse", sinopse)) if v}
