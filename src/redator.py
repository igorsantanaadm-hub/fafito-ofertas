"""
redator.py — Chamada com personalidade (e sinopse, no canal Livros) escrita pelo Claude.

Uma linha curta e divertida antes do nome do produto, no estilo dos canais
grandes ("ESSE VAI FICAR DE HERANÇA", "AIR FRYER DE 5L CABE TUDO").
No canal Livros, também uma sinopse de 2-3 linhas quando o modelo conhece o livro.

Precisa do secret ANTHROPIC_API_KEY. Sem ele, ou se a chamada falhar, devolve {}
e o post sai normal, sem chamada: o redator nunca impede uma oferta de sair.
"""

import json
import os

MODELO = "claude-opus-5-5"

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

FORMATO = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "chamada": {"type": "string"},
            "sinopse": {"type": "string"},
        },
        "required": ["chamada", "sinopse"],
        "additionalProperties": False,
    },
}


def ativo() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY", "").strip())


def escrever(p: dict, canal: str | None) -> dict:
    """{"chamada": "...", "sinopse": "..."} para o produto; {} sem chave ou em erro."""
    if not ativo():
        return {}
    try:
        import anthropic
    except ImportError:
        print("[Redator] pacote anthropic não instalado — post sem chamada")
        return {}

    nome = (p.get("productName") or "")[:200]
    pedido = f"Canal: {canal or 'geral'}\nProduto: {nome}"
    try:
        client = anthropic.Anthropic(max_retries=2, timeout=60)
        resp = client.beta.messages.create(
            model=MODELO,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": FORMATO},
            system=SISTEMA,
            messages=[{"role": "user", "content": pedido}],
        )
    except anthropic.APIError as e:
        print(f"[Redator] Erro na API, post sai sem chamada: {e}")
        return {}

    if resp.stop_reason != "end_turn":
        print(f"[Redator] Sem chamada ({resp.stop_reason}): {nome[:50]}")
        return {}
    texto = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        dados = json.loads(texto)
    except ValueError:
        return {}

    chamada = " ".join(str(dados.get("chamada", "")).split())[:60].upper()
    sinopse = " ".join(str(dados.get("sinopse", "")).split())[:320] if canal == "livros" else ""
    print(f"[Redator] {chamada or '(sem chamada)'} — {nome[:40]}")
    return {k: v for k, v in (("chamada", chamada), ("sinopse", sinopse)) if v}
