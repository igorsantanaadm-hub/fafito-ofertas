-- Banco D1 do @fafitobuscabot. Idempotente: o deploy roda este arquivo toda vez.

-- Buscas feitas (limite por usuário, "Ver mais" e termos mais procurados)
CREATE TABLE IF NOT EXISTS buscas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  termo TEXT NOT NULL,
  resultados INTEGER NOT NULL DEFAULT 0,
  criado INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_buscas_user ON buscas (user_id, criado);

-- Resultado da Lomadee por termo (2 h): a mesma busca não gasta a API de novo
CREATE TABLE IF NOT EXISTS cache_busca (
  termo TEXT PRIMARY KEY,
  produtos TEXT NOT NULL,
  criado INTEGER NOT NULL
);

-- Link de afiliado por produto (7 dias); link vazio = sem link (tenta de novo em 1 dia)
CREATE TABLE IF NOT EXISTS links (
  produto_id TEXT PRIMARY KEY,
  link TEXT NOT NULL,
  criado INTEGER NOT NULL
);

-- Situação da loja na Lomadee (1 dia); ativa NULL = não deu para saber
CREATE TABLE IF NOT EXISTS lojas (
  org TEXT PRIMARY KEY,
  ativa INTEGER,
  nome TEXT,
  criado INTEGER NOT NULL
);

-- Pedidos VIP: "/avisar air fryer até 300" (vale 30 dias; ativo = 0 quando cancela)
CREATE TABLE IF NOT EXISTS pedidos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  chat_id INTEGER NOT NULL,
  termo TEXT NOT NULL,
  preco_max REAL,
  criado INTEGER NOT NULL,
  ativo INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_pedidos_user ON pedidos (user_id, ativo);

-- Avisos já mandados (o mesmo produto não avisa duas vezes o mesmo pedido)
CREATE TABLE IF NOT EXISTS avisos (
  pedido_id INTEGER NOT NULL,
  item_id TEXT NOT NULL,
  user_id INTEGER NOT NULL,
  criado INTEGER NOT NULL,
  PRIMARY KEY (pedido_id, item_id)
);
CREATE INDEX IF NOT EXISTS idx_avisos_user ON avisos (user_id, criado);

-- "Comenta QUERO": cada post do Instagram/Facebook tem um número ("POST 123") e os links dele.
-- ig/fb = ids publicados (ligados depois de publicar). links = JSON [{nome, link}]
CREATE TABLE IF NOT EXISTS posts (
  numero INTEGER PRIMARY KEY AUTOINCREMENT,
  tipo TEXT NOT NULL DEFAULT 'video',
  titulo TEXT,
  links TEXT NOT NULL,
  ig TEXT,
  fb TEXT,
  criado INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_posts_ig ON posts (ig);
CREATE INDEX IF NOT EXISTS idx_posts_fb ON posts (fb);

-- Comentários/mensagens já respondidos (a Meta reenvia eventos; cada um responde uma vez)
CREATE TABLE IF NOT EXISTS respostas (
  id TEXT PRIMARY KEY,
  numero INTEGER,
  criado INTEGER NOT NULL
);

-- Entradas no canal principal: evento = visita | toque | entrou | saiu. Sem nada que identifique a pessoa.
CREATE TABLE IF NOT EXISTS entradas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  evento TEXT NOT NULL,
  origem TEXT NOT NULL,
  criado INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entradas_criado ON entradas (criado);

-- Link de convite do Telegram de cada origem (Instagram, TikTok...), criado no primeiro toque
CREATE TABLE IF NOT EXISTS convites (
  origem TEXT PRIMARY KEY,
  link TEXT NOT NULL,
  criado INTEGER NOT NULL
);

-- Ofertas postadas nos últimos 7 dias (busca da /bio). busca = nome sem acento, em minúsculas
CREATE TABLE IF NOT EXISTS ofertas (
  id TEXT PRIMARY KEY,
  canal TEXT NOT NULL,
  busca TEXT NOT NULL,
  dados TEXT NOT NULL,
  postado INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ofertas_postado ON ofertas (postado);

-- Menor preço visto por dia de cada produto (120 dias): "menor preço que vimos"
CREATE TABLE IF NOT EXISTS precos (
  item TEXT NOT NULL,
  dia TEXT NOT NULL,
  centavos INTEGER NOT NULL,
  PRIMARY KEY (item, dia)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_precos_dia ON precos (dia);

-- "Me avise se baixar": preço de um produto exato (AliExpress e Shopee), 30 dias
CREATE TABLE IF NOT EXISTS monitores (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  chat_id INTEGER NOT NULL,
  item TEXT NOT NULL,
  nome TEXT NOT NULL,
  preco REAL NOT NULL,
  criado INTEGER NOT NULL,
  conferido INTEGER NOT NULL,
  ativo INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_monitores_user ON monitores (user_id, ativo);
CREATE INDEX IF NOT EXISTS idx_monitores_conferido ON monitores (ativo, conferido);

-- Sites das lojas da Lomadee (colar link na /bio); renovada uma vez por dia
CREATE TABLE IF NOT EXISTS dominios (
  dominio TEXT PRIMARY KEY,
  org TEXT NOT NULL,
  nome TEXT NOT NULL,
  criado INTEGER NOT NULL
);

-- Limite de uso da busca da /bio. quem = código embaralhado que muda todo dia (não dá para voltar ao IP)
CREATE TABLE IF NOT EXISTS usos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quem TEXT NOT NULL,
  criado INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usos_criado ON usos (criado);
