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

from classificador import GEMINI_MODELO, GEMINI_RESERVA, _post

SISTEMA = """Você escreve para o Fafito Ofertas, canais de promoções no Telegram.
Para cada produto, escreva uma CHAMADA: uma frase curta (até 45 caracteres), em
MAIÚSCULAS, no tom de um amigo que achou uma promoção boa e quer contar. Gíria leve
e no máximo um emoji.

A chamada precisa fazer sentido na primeira leitura. Escolha UM caminho:
- o benefício real que o nome do produto mostra ("CANCELA O BARULHO DO ÔNIBUS" para
  fone com ANC; "AIR FRYER DE 5L CABE TUDO");
- para quem ou quando serve ("PRA QUEM PASSA O DIA NO PC");
- um elogio simples e direto ("ESSE VAI FICAR DE HERANÇA" para panela de inox).
Humor só se for óbvio e ligado ao uso real do produto. Sem trocadilho forçado, sem
exagero que não acontece de verdade (um fone não "cala a vizinhança"; um travesseiro
não "muda sua vida"). Na dúvida, prefira uma frase simples e útil a uma engraçada.

Exemplos ruins (não faça): "FONE NOVO PRA CALAR A VIZINHANÇA", "CANETA CHIQUE PARA
SUA MESA", "PRODUTO INCRÍVEL", "OFERTA IMPERDÍVEL" (genérico, sem sentido ou vazio).

Emoji: só um que combine com o produto e com o uso dele (abridor de lata → 🥫, não 🍻;
bandeja de banheiro → 🛁, não 🛋️). Não troque o cômodo, o uso ou o público do produto
(bandeja de banheiro não vira "penteadeira"). Se nenhum emoji combinar, não use emoji.

Regras da chamada:
- Fale só do que dá para saber pelo nome do produto. Não invente característica,
  medida, preço, desconto, prazo, estoque ou "menor preço da história".
- Nada de palavrão, conteúdo sexual, política, religião (mesmo para Bíblia: fale do
  produto, não da fé) ou piada com grupos de pessoas.
- Produto infantil: tom carinhoso, sem duplo sentido.
- Sem piada com bebida alcoólica, ressaca ou remédio (nada de 🍻 fora de produto de bar).

NOME: o nome do produto reescrito em português claro, até 55 caracteres, como numa
vitrine de loja brasileira ("Abridor de Latas de Inox", "Bandeja de Silicone para
Banheiro", "Fone Bluetooth QCY MeloBuds Pro com ANC"). Mantenha marca, modelo e medidas
que estiverem no nome original; corte palavras repetidas, frases de anúncio e
especificações longas. Não invente nada que não esteja no nome original.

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
              f'{{"nome": "...", "chamada": "...", "sinopse": "..."}}.\n\nCanal: {canal or "geral"}\nProduto: {nome}')
    resp = None
    # Modelo reserva (mesma chave, cota separada) quando o principal está sobrecarregado
    for modelo in (GEMINI_MODELO, GEMINI_RESERVA):
        resp = _post(
            f"Redator Gemini ({modelo})",
            f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
            {"x-goog-api-key": os.getenv("GEMINI_API_KEY", ""), "Content-Type": "application/json"},
            {"contents": [{"parts": [{"text": pedido}]}],
             "generationConfig": {"temperature": 0.6, "responseMimeType": "application/json"}},
            espera_429=False,  # cota por minuto estourada: tenta a reserva, sem atrasar
            prazo=60 if "lite" in modelo else 120,
        )
        if resp is not None:
            break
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
    nome_limpo = " ".join(str(dados.get("nome", "")).split())[:60]
    print(f"[Redator] {chamada or '(sem chamada)'} | {nome_limpo or '(nome original)'} — {nome[:40]}")
    return {k: v for k, v in (("chamada", chamada), ("sinopse", sinopse), ("nome", nome_limpo)) if v}


def aplicar(p: dict, canal: str | None) -> None:
    """Escreve chamada/sinopse/nome limpo no produto (campos _chamada, _sinopse, _nome)."""
    texto_ia = escrever(p, canal)
    # Nome reescrito só no AliExpress (título traduzido por máquina); as lojas
    # nacionais e o posta-manual já mandam nomes bons
    if p.get("fonte") != "aliexpress":
        texto_ia.pop("nome", None)
    for chave in ("chamada", "sinopse", "nome"):
        if texto_ia.get(chave):
            p["_" + chave] = texto_ia[chave]
