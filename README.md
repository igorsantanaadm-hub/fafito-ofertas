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
