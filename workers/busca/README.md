# @fafitobuscabot

Bot de busca do Fafito: o usuário escreve o que procura e recebe as melhores
ofertas da Lomadee e do AliExpress com link de afiliado. Roda no Cloudflare
Workers (plano grátis) com banco D1.

- `src/index.js` — webhook do Telegram, comandos, "Ver mais"
- `src/busca.js` — ofertas do termo (cache de 2 h; Lomadee e AliExpress intercalados) e página de 5 com link
- `src/lomadee.js` — busca, loja ativa, página do produto e encurtador (mesma lógica de `src/lomadee_fetch.py`)
- `src/aliexpress.js` — busca do AliExpress (1 chamada, link já vem pronto; mesma lógica de `src/aliexpress_fetch.py`).
  Só roda com os secrets `ALIEXPRESS_APP_KEY`, `ALIEXPRESS_APP_SECRET` e `ALIEXPRESS_TRACKING_ID`.
- `schema.sql` — tabelas do D1
- `test/` — `npm test` (D1 falso em SQLite e fetch simulado; nada sai para a rede)

Deploy: automático pelo workflow `.github/workflows/deploy-busca.yml` quando esta
pasta muda na `main` (ou Actions → "Deploy do bot de busca" → Run workflow).

Limite do plano grátis: 50 chamadas externas por mensagem. Cada busca usa ~2 da
Lomadee + até 3 por produto testado (loja, página, encurtador) + 2–3 do Telegram;
lojas e links ficam em cache no D1 para as próximas buscas gastarem menos.
