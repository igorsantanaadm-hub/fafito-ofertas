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
- [ ] Criar o secret `ANTHROPIC_API_KEY` no GitHub (Settings → Secrets and variables → Actions).
      Sem ele os posts saem normais, sem chamada nem sinopse.
