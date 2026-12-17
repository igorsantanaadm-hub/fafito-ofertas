# Canal de Ofertas

Ecossistema de canais Telegram que posta automaticamente ofertas com links de afiliado da Shopee.

## Estrutura

```
canal-ofertas/
├── .github/workflows/
│   └── tech.yml          # GitHub Actions: roda 2x/dia
├── channels/
│   └── tech/
│       ├── config.yml    # config do canal Tech & Gadgets
│       └── posts_log.json
├── src/
│   ├── main.py           # orquestrador
│   ├── shopee_fetch.py   # busca produtos na API
│   ├── curator.py        # score + seleção
│   ├── publisher.py      # formata e posta no Telegram
│   └── utils.py          # autenticação HMAC
└── requirements.txt
```

## Configuração

### Secrets necessários no GitHub Actions

| Secret | Descrição |
|---|---|
| `SHOPEE_APP_ID` | App ID da conta de afiliado Shopee |
| `SHOPEE_APP_SECRET` | App Secret da conta de afiliado Shopee |
| `TELEGRAM_BOT_TOKEN` | Token do bot criado via @BotFather |

A Shopee busca pelos `termos` de cada canal (ou `termos_shopee`, se existir; `shopee: false` desliga no canal), e o link de cada oferta postada sai com os sub-IDs do canal. `shopee_category_id` não é mais usado: a busca por categoria responde "System Error" no Brasil.

Depois de cadastrar as chaves da Shopee, rode **Diagnóstico Shopee (não posta)** em Actions: ele confere a busca de produtos, o link com sub-ID e o relatório de conversões, sem mostrar as chaves.

Configure em: **Settings → Secrets and variables → Actions**

## Testar localmente

```bash
# Com dados mockados (sem precisar da API Shopee aprovada)
cd src
python main.py tech --mock

# Com API real (requer secrets nas variáveis de ambiente)
export SHOPEE_APP_ID=seu_app_id
export SHOPEE_APP_SECRET=seu_secret
export TELEGRAM_BOT_TOKEN=seu_token
python main.py tech
```

## Adicionar novo nicho

1. Crie a pasta `channels/<nicho>/`
2. Copie e ajuste o `config.yml` com a categoria e critérios do nicho
3. Crie `posts_log.json` com conteúdo `[]`
4. Copie `.github/workflows/tech.yml` para `<nicho>.yml` e ajuste o canal

## Documentação

Arquitetura completa: https://claude.ai/artifact/Wt5Lm5bNm4N7ee4v86AJBZ

## Métricas (só leitura)

O workflow **Métricas (só lê números)** roda todo dia às 23h37 (Brasília) e grava em `dados/`:

| Arquivo | O que tem |
|---|---|
| `seguidores.jsonl` | uma linha por rede e por dia: Telegram (soma dos 10 canais, com cada canal em `canais`), YouTube (secret opcional `YOUTUBE_API_KEY`) e Instagram (secrets opcionais `IG_TOKEN` + `IG_USER_ID`, ou `META_TOKEN`) |
| `metricas.jsonl` | visualizações, curtidas, comentários e compartilhamentos dos vídeos no TikTok, X e YouTube (pelo Buffer) e no Instagram e Facebook (pela Meta, desde 07/12/2026) |
| `afiliados.jsonl` | pedidos e comissão dos últimos 30 dias na Lomadee, Shopee e AliExpress |

Quando uma fonte não responde, a linha sai com o campo `erro` explicando o motivo. Testes: `python tests/teste_metricas.py`.

## De onde vem cada venda (sub-ID)

Cada link sai marcado com a origem do clique (`src/rastreio.py`), e a métrica diária soma a comissão por origem no campo `por_origem` do `dados/afiliados.jsonl`:

| Sub-ID | Origem |
|---|---|
| `tg-<canal>` | post no canal do Telegram (ex.: `tg-pet`) |
| `tg-geral` | repost no canal Geral |
| `bio-<canal>` | página "link na bio" |
| `video-<canal>` | vídeo no X/TikTok/YouTube/Instagram/Facebook |
| `busca-bot` | @fafitobuscabot |
| `sem-origem` | link antigo, de antes do rastreio |

- **Lomadee**: automático (campo `mdasc` do encurtador).
- **AliExpress**: o link vem pronto da busca. Para separar por canal, crie um tracking ID por canal no portal de afiliados e coloque `aliexpress_tracking_id: <id>` no `config.yml` do canal.
- **Amazon** (quando a Creators API liberar): crie IDs de rastreamento no painel do Associados e coloque `amazon_tag: <id>` no `config.yml`. Sem ele, `fafito-20`.

O log de cada canal também guarda `score_partes`: de onde veio cada ponto da nota (ex.: `desconto 32/40 · avaliação 20/25 · envio nacional 5/15`).

## Página "link na bio"

`<endereço do Worker>/bio` (ou só o endereço do Worker) mostra as ofertas das últimas 48 horas de todos os canais, com filtro por canal. Cada execução de canal atualiza a sua parte (`src/bio.py`). **Coloque esse endereço na bio do Instagram, TikTok, YouTube e X**: é para onde o "link na bio" dos vídeos e stories leva.

## Vídeos, carrossel e stories (formato de 12/2026)

Identidade única do Fafito em tudo (`src/identidade.py`): paleta fixa tirada do mascote (azul da jaqueta, laranja, amarelo da estrela); o nicho aparece só numa etiqueta pequena. Preço sempre no padrão brasileiro (`R$ 1.197,14`). Acima de 60% de desconto o preço de referência ("Na loja"/"De") não aparece nos vídeos e artes.

| O quê | Arquivo | Quando |
|---|---|---|
| **Achado único** (10 a 14 s): gancho com o problema → 2-3 benefícios → "Na loja" riscado → "Aqui" com efeito sonoro → "Salva pra não perder · link na bio" com o Fafito; o fim emenda no começo (loop) | `src/video_oferta.py` + roteiro em `src/narracao.py` | 12h07 e 20h23 (2 por dia) |
| **Top 5 temático** (20 a 30 s): contagem 5→1 com gancho na capa ("5 PRESENTES ATÉ R$ 50") | `src/top5.py` | domingo 19h e quarta 21h41 |
| **Carrossel** no Instagram (4:5, 1080x1350): capa, 1 produto por slide, "salva + link na bio" | `src/carrossel.py` (workflow **Carrossel no Instagram**) | seg, qua e sex 18h47 |
| **Story "oferta do dia"** no Instagram e Facebook | `src/stories.py` + `src/story_arte.py` | 10h30 (1 por dia) |

O roteiro do vídeo é escrito pelo Gemini (gancho + benefícios; o preço é montado com os números da loja). Sem `GEMINI_API_KEY` ou com resposta fora das regras (número que não está no nome do produto, preço no gancho), entra um roteiro por regras.

**Música de fundo** (`src/audio.py`): faixas que você baixa à mão do Pixabay Music ou da Biblioteca de Áudio do YouTube (só sem atribuição) e coloca em `assets/musica/`, com uma linha em `assets/musica/CREDITOS.md` (faixa fora da lista não toca). Uma faixa sorteada por vídeo, começo aleatório, fade de 0,5 s, -20 dB sob a voz e -10 dB sem narração. Pasta vazia: o vídeo sai só com a voz e um aviso no log.

Para renderizar exemplos sem publicar: `python src/exemplos.py <pasta>` (ou o workflow **Vídeos** com `publicar = nao`).

Testes sem internet: `python tests/teste_roteiro.py` e `python tests/teste_audio.py`.

Testes sem internet: `python tests/teste_novidades.py` e, no Worker, `npm test`.

Rastreio por sub-ID, página da bio, texto no limite do X e arte de story foram inspirados no [pega-oferta](https://github.com/matheusmongarde/pega-oferta) (MIT).

## Postar pelo celular: `/postar` no @fafitobuscabot

No privado do bot, só você (o dono) pode usar:

```
/postar <canal> <link> <preço> [preço antigo] <nome do produto>
/postar pet https://amzn.to/xxxx 89,90 129,90 Ração Golden Gatos 10kg
```

O bot dispara o workflow **Postar oferta manual**: a tag `fafito-20` entra sozinha no link da Amazon, e o resultado chega no chat de alertas. Para a Shopee, cole o link de afiliado do app (Compartilhar → Copiar link). Nada lê o site da Amazon: nome e preço são os que você digitou.

Para ligar (uma vez):
1. **Token do GitHub**: Settings → Developer settings → Fine-grained tokens → Generate new token. Em *Repository access* escolha só **fafito-ofertas**; em *Permissions → Actions* escolha **Read and write**. Salve como secret `GH_DISPATCH_TOKEN` no repositório.
2. **Seu ID do Telegram**: mande qualquer mensagem para o @userinfobot e copie o número. Salve como secret `DONO_TELEGRAM_ID`.
3. Rode o workflow **Deploy do bot de busca (Cloudflare)** à mão (Actions → Run workflow).

## Ofertas de canais públicos do Telegram

A lista que vale para **todos** os nichos fica em `channels/fontes_telegram.yml` (a IA de nicho de cada canal separa o que é dele):

```yaml
canais: [fansdepromo, urubupromo, sdmlinks, achadosdotb, pobres]
horas: 3               # só posts das últimas 3 horas
max_links_curtos: 30   # encurtadores desconhecidos (tecno.click...) desdobrados por execução
```

No `config.yml` de um canal dá para somar canais do nicho ou recusar a lista comum:

```yaml
fontes_telegram:            # @nome, nome ou https://t.me/nome
  - nomedocanal
telegram_horas: 3
fontes_telegram_comuns: false   # padrão: true
```

A cada execução, o robô lê a prévia pública de cada canal (`t.me/s/<canal>`), sem login nem número de telefone, e tira só os fatos da oferta (`src/telegram_fontes.py`):

- **Amazon**: o código do produto vira o link com a **sua** tag. O post sai com "Preço de <hora do post original>" e a prévia do link (a foto vem da própria Amazon pelo Telegram).
- **AliExpress**: nome, preço, foto e link vêm da API oficial, com o seu tracking ID.
- **Shopee**: só quando a Open API for liberada (`SHOPEE_APP_ID`/`SHOPEE_APP_SECRET`).
- Links curtos (amzn.to, link.amazon, s.click, encurtadores dos canais) são desdobrados só pelos endereços de redirecionamento; a página da loja nunca é aberta. Link do Mercado Livre é ignorado.
- Cupom com código aparece no post (`🏷️ Cupom`); condições do preço (cupom para ativar na página, Programe e Poupe, app, Prime) aparecem como aviso ⚠️.
- Post com cupom sem código (a menos que o cupom se ative na própria página), preço "a partir de", de outra loja, ou mais velho que o limite de horas fica de fora.
- A mesma oferta não sai em dois canais do Fafito em 48 h.

O texto e a foto do outro canal nunca são copiados, e o link dele nunca é usado. As ofertas passam pelos mesmos filtros do canal (desconto mínimo, termos recusados e IA de nicho). Reaproveitar oferta de canal de outra pessoa é responsabilidade sua: confira as regras do canal antes de colocá-lo na lista.
