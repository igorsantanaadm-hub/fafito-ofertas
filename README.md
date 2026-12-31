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
| `busca-link` | link de anúncio colado no @fafitobuscabot |
| `sem-origem` | link antigo, de antes do rastreio |

- **Lomadee**: automático (campo `mdasc` do encurtador).
- **AliExpress**: o link vem pronto da busca. Para separar por canal, crie um tracking ID por canal no portal de afiliados e coloque `aliexpress_tracking_id: <id>` no `config.yml` do canal.
- **Amazon** (quando a Creators API liberar): crie IDs de rastreamento no painel do Associados e coloque `amazon_tag: <id>` no `config.yml`. Sem ele, `fafito-20`.

O log de cada canal também guarda `score_partes`: de onde veio cada ponto da nota (ex.: `desconto 32/40 · avaliação 20/25 · envio nacional 5/15`).

## Histórico de preço (desconto de enfeite)

A loja anuncia "60% OFF" sobre o preço que ela escolhe. Por isso o robô anota, uma vez por dia, o preço dos produtos que as buscas de cada canal trazem (`channels/<canal>/precos.json`, até 1.500 por canal) e compara (`src/historico.py`). Com 3 leituras e 7 dias de observação:

- **Desconto de enfeite** (anuncia 15% ou mais, mas custa o mesmo de sempre): não sai no canal. O log da execução mostra quais foram. Vale também para promoção que já dura semanas: o preço promocional virou o normal.
- **Menor preço**: ganha 15 pontos na nota e a linha "📉 Menor preço que vimos em N dias" no post.

Amazon e Shopee tiradas de canais do Telegram só aparecem em promoção, então nunca são barradas como enfeite. Teste: `python tests/teste_historico.py`.

## Conferência de preço antes do repost no Geral

O Geral reposta o que saiu nos canais de nicho, às vezes horas depois. Imediatamente antes de cada envio (`src/conferir.py`), também nas ofertas sem nicho:

- **AliExpress e Shopee**: o robô pergunta o preço de agora na API oficial. Se acabou, subiu mais de 2% ou perdeu o desconto, não sai e entra o próximo do mesmo canal. Se baixou, sai com o preço novo.
- **Amazon, Mercado Livre, Lomadee ou API fora do ar**: não dá para conferir, então só sai preço visto há até 3 horas (`horas_sem_conferir` em `channels/geral/config.yml`). A idade conta da hora em que o preço foi visto ("Preço de 29/12 às 11:58"), não da hora do post no nicho.
- **Produto trocado**: quando a oferta veio de um canal do Telegram, o nome é comparado com o título da loja (`src/comparar.py`): marca, modelo (3 x 3s), versão (Pro, Plus...) e variante (mm, GB, V, ml, kg, unidades). Se divergir, não sai, e o log diz o motivo. O título vem da API da Shopee, da vitrine do Mercado Livre ou, na Amazon, do cartão que o Telegram mostra no post do nosso canal de nicho (a página da Amazon continua sem ser aberta). Sem título, o log diz "produto não conferido" e vale o limite de 3 horas.

O log da execução mostra cada decisão em `[Conferência]`. Testes: `python tests/teste_conferir.py` e `python tests/teste_geral.py`.

## Ritmo do canal Geral

O cron do GitHub atrasa horas, então o workflow tenta a cada 15 minutos e quem decide é a hora real (`src/ritmo.py`): 1 oferta por rodada, das 8h às 22h de Brasília, com 15 minutos ou mais desde a última e no máximo 24 por dia. Fora disso a rodada termina sem erro e sem postar. Tudo se ajusta em `channels/geral/config.yml`. As ofertas sem nicho, que chamam a IA, têm até 3 rodadas por dia (contadas em `channels/geral/estado.json`).

Para ver o que sairia sem tocar no canal: workflow **Simular canal Geral** (Actions → Run workflow), ou `python src/main.py geral --simular` com `TESTE_CHAT_ID`. Posta só no chat de teste e não salva histórico, bio nem avisos VIP.

## Página "link na bio"

`<endereço do Worker>/bio` (ou só o endereço do Worker) mostra as ofertas das últimas 48 horas de todos os canais, com filtro por canal. Cada execução de canal atualiza a sua parte (`src/bio.py`). **Coloque esse endereço na bio do Instagram, TikTok, YouTube e X**: é para onde o "link na bio" dos vídeos e stories leva.

O que a página faz (`workers/busca/src/bio.js`, sem JavaScript):

- **Melhores de hoje**: até 4 ofertas das últimas 24 h, uma por canal, por desconto crível e menor preço já visto.
- **Filtros** por canal, preço (até R$ 50, até R$ 100) e loja.
- **Busca**: procura no que postamos em 7 dias (com a data do preço). Nas lojas (Lomadee, AliExpress e Shopee) só quando a pessoa toca em "Procurar nas lojas" ou quando não há nada postado.
- **Colar link** (`colar.js`): devolve o mesmo anúncio com o link do Fafito, para Amazon, AliExpress, Shopee, Mercado Livre e lojas da Lomadee, com histórico de preço (quando há) e parecidos mais baratos. Também funciona colando o link na conversa do @fafitobuscabot. A página da Amazon nunca é aberta. Vendas daqui levam os sub-IDs `bio-link` e `bio-busca`.
- **Nº do POST**: mostra os links do post do Instagram (os mesmos do "Comenta QUERO").
- **🔔 Avise se baixar** (`monitor.js`): abre o @fafitobuscabot e segue o preço daquele produto no AliExpress ou na Shopee por 30 dias (até 5 por pessoa, conferidos a cada 6 horas; avisa a partir de 3% de queda). `/pedidos` mostra e cancela.
- **Limite**: 20 buscas em loja ou links por hora por visitante e 150 no total (`limite.js`), sem guardar o IP.

O botão "Receber as ofertas no Telegram" leva ao canal principal. Para saber de onde vem cada pessoa, use um endereço por rede: `/bio?o=instagram`, `/bio?o=tiktok`, `/bio?o=youtube`, `/bio?o=x`, `/bio?o=facebook`. Cada origem tem o seu link de convite do Telegram, criado sozinho no primeiro toque (`workers/busca/src/entradas.js`). No privado do @fafitobuscabot, `/entradas` (só o dono) mostra visitas, toques, entradas e saídas de 7 e 30 dias. O banco guarda só evento, origem e data. O bot precisa ser administrador do canal, com permissão de convidar usuários.

## Vídeos, carrossel e stories (formato de 12/2026)

Identidade única do Fafito em tudo (`src/identidade.py`): paleta fixa tirada do mascote (azul da jaqueta, laranja, amarelo da estrela); o nicho aparece só numa etiqueta pequena. Preço sempre no padrão brasileiro (`R$ 1.197,14`). Acima de 60% de desconto o preço de referência ("Na loja"/"De") não aparece nos vídeos e artes.

| O quê | Arquivo | Quando |
|---|---|---|
| **Achado único** (10 a 14 s): gancho num modelo de achadinhos → 2-3 benefícios → "Na loja" riscado → "Aqui" com efeito sonoro → "Comenta QUERO · ou link na bio" com o Fafito; o fim emenda no começo (loop). Com o **vídeo oficial do anúncio**, a base são trechos dele; sem, a foto | `src/video_oferta.py` + roteiro em `src/narracao.py` | 12h07 e 20h23 (2 por dia) |
| **Top 5 temático** (20 a 30 s): contagem 5→1 com gancho na capa ("5 PRESENTES ATÉ R$ 50") | `src/top5.py` | domingo 19h e quarta 21h41 |
| **Carrossel "Achados do Fafito #N"** no Instagram (4:5): capa com gancho, 8 produtos (1 por slide, frase curta, sem preço), "Comenta QUERO que te mando todos os links" | `src/carrossel.py` (workflow **Carrossel no Instagram**) | seg, qua e sex 18h47 |
| **Story "oferta do dia"** no Instagram e Facebook (automático) | `src/stories.py` + `src/story_arte.py` | 10h30 (1 por dia) |
| **Pacote de stories** para postar à mão: os 5 melhores no chat de alertas (vídeo do anúncio ou arte, frase do topo, link de afiliado), com a figurinha "LINK DE COMPRA AQUI 👈" | `src/stories_pacote.py` (workflow **Pacote de stories**) | 9h13 (todo dia) |

O roteiro do vídeo é escrito pelo Gemini (gancho + benefícios + descrição e palavras-chave da legenda; o preço é montado com os números da loja). O **gancho** segue um de 6 modelos ("Coisas que comprei achando que era porcaria mas me apaixonei", "Me chamaram de doido por comprar, agora todo mundo pede o link", "POV: você encontrou o presente que [pessoa] vai amar", "Troque isso… por isso", "Que [as crianças / sua mãe] não vejam isso 😱", "Julguei antes, mas depois que testei não vivo mais sem"): o código sorteia o modelo, nunca o mesmo do vídeo anterior, e o Gemini só preenche as lacunas. Na tela, o gancho sai em letras grandes e grossas (fonte Anton, licença OFL em `assets/fontes/`) com a palavra-chave numa caixa amarela. Sem `GEMINI_API_KEY` ou com resposta fora das regras (número que não está no nome do produto, preço no gancho, gancho fora do modelo), o mesmo modelo é preenchido por regras. O preço só aparece no fim do vídeo.

**Vídeo do anúncio.** Das APIs que o robô usa, só o **AliExpress** devolve o vídeo do produto (`product_video_url`, em cerca de 0 a 14% dos produtos, conforme a busca; diagnóstico de 17/12/2026). Shopee (`productOfferV2`, 25 campos), Lomadee e Amazon (Creators API) só têm imagens. A URL fica no produto (`p["video"]`) e só é aceita se for dos servidores da própria loja (`aliexpress_fetch.video_oficial`): nunca vídeo de terceiros (TikTok, Reels de outros perfis). O som original do anúncio não é usado.

**Legenda em 3 partes** (`src/legendas.py`), igual no Instagram, Facebook, TikTok e YouTube: 1ª linha com a chamada (`Comenta "QUERO" que te mando o link no direct 🧡` no Instagram/Facebook; `🔗 Link na bio` no TikTok/YouTube), 2-3 linhas sobre o produto, 1 linha de palavras-chave de busca e o fim `#publi · link de afiliado`.

**Música de fundo** (`src/audio.py`): faixas que você baixa à mão do Pixabay Music ou da Biblioteca de Áudio do YouTube (só sem atribuição) e coloca em `assets/musica/`, com uma linha em `assets/musica/CREDITOS.md` (faixa fora da lista não toca). Uma faixa sorteada por vídeo, começo aleatório, fade de 0,5 s, -20 dB sob a voz e -10 dB sem narração. Pasta vazia: o vídeo sai só com a voz e um aviso no log.

Para renderizar exemplos sem publicar: `python src/exemplos.py <pasta>` (ou o workflow **Vídeos** com `publicar = nao`).

**Piloto de piada com IA (custo zero, não publica).** Workflow manual **Piloto de piada com IA** (`src/piada.py`): "Amor, para de comprar besteira" / "Eu:" e 4 cenas com um produto real do canal pet. O modo `roteiro` manda no chat de alertas o ensaio, a foto e o texto pronto; você faz as cenas num app grátis (Google Vids ou Flow) e põe no Google Drive; o modo `montar` junta tudo pelo link. Nenhum gerador de vídeo da API do Gemini é grátis, por isso o robô não chama nenhum. Testes: `python tests/teste_piada.py`.

Testes sem internet: `python tests/teste_roteiro.py`, `python tests/teste_audio.py` e `python tests/teste_formato.py`.

### Comenta "QUERO" → link no direct

Cada post do Instagram/Facebook ganha um número (`📌 POST 123` na legenda). Antes de publicar, o robô registra no Worker (`POST /posts`, tabela `posts` do D1) o número e os links de afiliado; depois, liga o número aos ids publicados. O Worker recebe o webhook da Meta em `/meta` (`workers/busca/src/quero.js`):
- comentário com "quero" (maiúscula ou minúscula) num post do Fafito → **resposta privada** no direct com o link daquele post (uma vez por comentário) e uma resposta pública "Te mandei no direct! 🧡" (desliga com `META_RESPOSTA_PUBLICA=nao`);
- além do webhook, o Worker **busca os comentários a cada 5 minutos** (cron, `buscarComentarios`): o aviso automático da Meta só vai para apps com Acesso Avançado, e assim o QUERO não depende dele (desliga com `META_BUSCA=nao`);
- quem manda `POST 123` no direct recebe os links do post 123.

**O que a Meta exige** (app em developers.facebook.com, o mesmo do `META_TOKEN`):
1. Permissões: `instagram_basic`, `instagram_manage_comments`, `instagram_manage_messages`, `pages_show_list`, `pages_read_engagement`, `pages_manage_metadata` e, para o Facebook, `pages_messaging` e `pages_manage_engagement` (resposta pública). Gere o token da Página de novo depois de adicionar as permissões e atualize o secret `META_TOKEN`.
2. No Instagram do Fafito: Configurações → Mensagens e respostas → Ferramentas conectadas → ligar **Permitir acesso às mensagens**.
3. Webhooks do app: produto **Instagram**, campos `comments` e `messages`; produto **Página**, campos `feed` e `messages`. URL de callback: `https://<seu worker>/meta`; token de verificação: o mesmo texto do secret `META_VERIFY_TOKEN`. Assine a Página no app (Webhooks → Página → Assinar).
4. Secrets no GitHub: `META_APP_SECRET` (Configurações do app → Básico → Chave secreta do app) e `META_VERIFY_TOKEN` (um texto que você inventa). Rode o workflow **Deploy do bot de busca (Cloudflare)**.
5. **Publicar o app** (modo ao vivo / Live). Em desenvolvimento a Meta conta o comentário dos seguidores, mas devolve a lista vazia ao robô. O painel pede a política de privacidade (`https://<seu worker>/privacidade`) e a exclusão de dados (`https://<seu worker>/exclusao-de-dados`).
6. **Análise do app (App Review)**: com o app em modo de desenvolvimento, só quem tem função no app (você) recebe a resposta. Para responder a qualquer seguidor, o app precisa de **Acesso Avançado** a `instagram_manage_messages`, `instagram_manage_comments` e `pages_messaging`, o que pede a análise da Meta (vídeo mostrando o fluxo, política de privacidade publicada) e, em geral, a **verificação da empresa** no Business Manager. Leva de alguns dias a algumas semanas.
7. Limites da Meta: 1 resposta privada por comentário, até 7 dias depois dele; mensagens seguintes só se a pessoa responder, dentro de 24 h.

**Enquanto a análise não sai: ManyChat.** O ManyChat já é parceiro aprovado da Meta e faz o mesmo fluxo sem App Review: conecte o Instagram, crie uma automação "Comentário no post → palavra-chave QUERO → enviar DM" com o link da oferta (o link de cada post fica no log do vídeo/carrossel e na página da bio). O plano grátis cobre o básico; o Pro (pago) libera a automação em todos os posts. Nesse caso, deixe `META_APP_SECRET` sem preencher: o `/meta` do Worker fica desligado e nada responde em dobro.

**Conferir se está tudo ligado:** o workflow **Diagnóstico: perfis e QUERO (só leitura)** mostra a bio e o link do Instagram, do Facebook e do YouTube, as permissões do token, quantos "quero" chegaram e o que a Meta entregou ao webhook nos últimos 7 dias. O log é público, por isso não mostra quem comentou.

Testes sem internet: `python tests/teste_novidades.py`, `python tests/teste_perfis.py` e, no Worker, `npm test`.

Rastreio por sub-ID, histórico de preço, página da bio, texto no limite do X e arte de story foram inspirados no [pega-oferta](https://github.com/matheusmongarde/pega-oferta) (MIT).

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
max_vitrines_ml: 10    # links meli.la abertos por execução para achar o produto
max_links_curtos: 30   # encurtadores desconhecidos (tecno.click...) desdobrados por execução
```

Lojas aceitas: Amazon, AliExpress, Shopee e Mercado Livre. Post sem o preço "De" também entra, no máximo 1 por execução (`max_sem_desconto` no `config.yml` do canal), e mostra só o preço.

O que **não cabe em nenhum nicho** (café, chocolate, limpeza...) sai direto no Geral: até `max_sem_nicho` por rodada, com `min_desconto_sem_nicho` (%) ou sem preço "De", nas últimas `telegram_horas` (`channels/geral/config.yml`). Quem decide é a IA; se ela não responder, nada sai. `max_sem_nicho: 0` desliga. Para ver o que está entrando e o que fica de fora: workflow "Testar classificador", lote `nichos`.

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
