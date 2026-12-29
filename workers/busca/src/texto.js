// Utilitários de texto: normalização (igual ao curator.py), comparação de
// palavras aceitando plural e formatação de preço e HTML para o Telegram.

/** Minúsculas, sem acento, hífen/barra viram espaço e "20mg" vira "20 mg". */
export function normalizar(texto) {
  return String(texto ?? "")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/(\d)([a-z])/g, "$1 $2")
    .replace(/[-_/]+/g, " ");
}

/** Palavras do texto, só letras e números. */
export function palavras(texto) {
  return normalizar(texto).replace(/[^a-z0-9 ]+/g, " ").split(/\s+/).filter(Boolean);
}

// Palavras de ligação que não precisam aparecer no nome do produto
const LIGACOES = new Set(["de", "da", "do", "das", "dos", "com", "e", "para", "p", "em", "a", "o", "pra"]);

/** Palavras que o nome do produto precisa ter para combinar com a busca. */
export function palavrasDaBusca(termo) {
  return palavras(termo).filter((p) => !LIGACOES.has(p));
}

/** Formas singular/plural de uma palavra ("fone" ↔ "fones", "bolsa" ↔ "bolsas", "ração" ↔ "rações"). */
function variantes(p) {
  const v = new Set([p, p + "s", p + "es"]);
  if (p.endsWith("es")) v.add(p.slice(0, -2));
  if (p.endsWith("s")) v.add(p.slice(0, -1));
  if (p.endsWith("oes")) v.add(p.slice(0, -3) + "ao"); // racoes → racao
  if (p.endsWith("ao")) v.add(p.slice(0, -2) + "oes");
  return v;
}

/**
 * O produto combina com a busca se o nome tem todas as palavras buscadas
 * (sem acento, aceitando plural). A busca da Lomadee é solta: "café" devolve
 * "Rejunte Marrom Café", que tem a palavra; isso o classificador dos canais
 * resolve, mas aqui quem escolheu o termo foi o próprio usuário.
 */
export function combina(nome, buscadas) {
  if (!buscadas.length) return false;
  const doNome = new Set(palavras(nome));
  return buscadas.every((b) => [...variantes(b)].some((v) => doNome.has(v)));
}

/** Chave para reconhecer o mesmo produto vendido por lojas diferentes. */
export function chaveProduto(nome) {
  return palavras(nome).join(" ").slice(0, 45);
}

/** 1299.9 → "R$ 1.299,90" */
export function reais(valor) {
  const [inteiro, centavos] = Number(valor).toFixed(2).split(".");
  return `R$ ${inteiro.replace(/\B(?=(\d{3})+(?!\d))/g, ".")},${centavos}`;
}

/** Escapa texto para parse_mode HTML do Telegram. */
export function html(texto) {
  return String(texto ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

/** Termo → parâmetro do t.me/...?start= (só letras sem acento e números; no máximo 64 caracteres com o prefixo). */
export function termoParaStart(termo) {
  let t = palavras(termo).join(" ");
  while (t.length > 45) t = t.includes(" ") ? t.slice(0, t.lastIndexOf(" ")) : t.slice(0, 45);
  return "t_" + btoa(t).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
}

export function lerTermo(codigo) {
  try { return palavras(atob(codigo.replace(/-/g, "+").replace(/_/g, "/"))).join(" "); } catch { return ""; }
}
