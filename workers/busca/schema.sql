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
