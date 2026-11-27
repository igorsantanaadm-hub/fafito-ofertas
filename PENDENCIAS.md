# Pendências (próximas correções)

## Canal livros
- [x] Postar **só livros** (físicos, e-books, mangás, HQs). Hoje entram itens de papelaria,
      como canetas, marca-textos, agendas, planners, estojos e lápis de cor: barrar no
      `recusados` de `channels/livros/config.yml` e ajustar o classificador e os casos de
      teste (`tests/controle_nicho.py` hoje marca "Marca Texto Stabilo", "Agenda 2027",
      "Planner", "Lápis de Cor" e "Estojo" como do nicho).
- [x] Incluir a **sinopse** do livro nos posts do canal livros (curta, 2-3 linhas,
      abaixo do nome do livro).

## Redator (chamada e sinopse com IA)
- [x] Usa o Gemini grátis (mesma GEMINI_API_KEY do classificador). Sem a chave,
      os posts saem normais, sem chamada nem sinopse.

## Mercado Livre (busca automática)
- [x] Link de afiliado com a etiqueta fafito (`matt_word=fafito&matt_tool=65165545`), clique conferido no painel em 27/11.
- [ ] App no developers.mercadolivre.com.br: em 27/11 a conta não tinha permissão para criar
      aplicações ("No tenés permiso para crear aplicaciones. Contactá al equipo de OpenPlatform").
      Pedido enviado pelo formulário. Quando liberar: busca dos mais vendidos com desconto
      (/highlights + /products), token renovado guardado no D1 do Cloudflare.
