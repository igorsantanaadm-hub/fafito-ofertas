// /postar — o dono posta uma oferta da Amazon ou da Shopee pelo celular, no privado do bot.
//
//   /postar <canal> <link> <preço> [preço antigo] <nome do produto>
//   /postar pet https://amzn.to/xxxx 89,90 129,90 Ração Golden Gatos 10kg
//
// O bot só confere os campos e dispara o workflow "Postar oferta manual" no GitHub
// (src/postar_manual.py), que põe a tag fafito-20, escreve a chamada e posta no canal.
// Nada lê o site da Amazon: nome e preço são os que o dono digitou.
//
// Secrets do Worker (gravados pelo deploy): GH_DISPATCH_TOKEN (token do GitHub só com
// "Actions: Read and write" neste repositório), DONO_TELEGRAM_ID (só ele pode usar) e GITHUB_REPO.

import { enviar } from "./telegram.js";
import { html } from "./texto.js";

export const CANAIS = ["tech", "pet", "beleza", "casa", "moda", "fitness", "livros", "baby", "geral"];
const PRECO = /^(?:R\$)?\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?$|^(?:R\$)?\d+(?:[.,]\d{1,2})?$/i;

export const COMO_POSTAR =
  "📝 <b>Como postar</b>\n\n" +
  "<code>/postar canal link preço [preço antigo] nome</code>\n\n" +
  "Exemplo:\n<code>/postar pet https://amzn.to/xxxx 89,90 129,90 Ração Golden Gatos 10kg</code>\n\n" +
  `Canais: ${CANAIS.join(", ")}\n\n` +
  "Amazon: cole o link do produto (a tag fafito-20 entra sozinha).\n" +
  "Shopee: cole o link de afiliado do app (Compartilhar → Copiar link).";

/** Lê o comando. Devolve { canal, link, preco, preco_antigo, nome } ou { erro }. */
export function lerPostar(texto) {
  const partes = String(texto || "").replace(/^\/postar(@\w+)?/i, "").trim().split(/\s+/).filter(Boolean);
  const [canal, link, preco, ...resto] = partes;
  if (!canal || !CANAIS.includes(canal.toLowerCase())) return { erro: "canal" };
  if (!/^https:\/\/\S{6,}$/i.test(link || "")) return { erro: "link" };
  if (!PRECO.test(preco || "")) return { erro: "preço" };
  let preco_antigo = "";
  if (resto.length && PRECO.test(resto[0]) && resto.length > 1) preco_antigo = resto.shift();
  const nome = resto.join(" ").trim();
  if (nome.length < 3 || !/\p{L}/u.test(nome)) return { erro: "nome" }; // "300" sozinho não é nome
  const valor = (t) => Number(t.replace(/R\$/i, "").replace(/\.(?=\d{3}\b)/g, "").replace(",", "."));
  if (preco_antigo && valor(preco_antigo) <= valor(preco)) return { erro: "preço antigo (precisa ser maior que o preço)" };
  return {
    canal: canal.toLowerCase(), link, preco: preco.replace(/R\$/i, ""),
    preco_antigo: preco_antigo.replace(/R\$/i, ""), nome: nome.slice(0, 100),
  };
}

export async function postar(env, orcamento, chatId, userId, texto) {
  if (!env.DONO_TELEGRAM_ID || String(userId) !== String(env.DONO_TELEGRAM_ID)) {
    return enviar(env, orcamento, chatId, "Esse comando é só do dono do Fafito. Para buscar ofertas, me diga o que você procura.");
  }
  if (!env.GH_DISPATCH_TOKEN || !env.GITHUB_REPO) {
    return enviar(env, orcamento, chatId, "⚠️ Falta o secret GH_DISPATCH_TOKEN no GitHub (veja o README).");
  }
  const dados = lerPostar(texto);
  if (dados.erro) return enviar(env, orcamento, chatId, `❌ Confira o ${html(dados.erro)}.\n\n${COMO_POSTAR}`);
  orcamento.restante--;
  const resp = await fetch(
    `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/postar-manual.yml/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "fafito-busca",
      },
      body: JSON.stringify({ ref: "main", inputs: dados }),
    },
  );
  if (resp.status !== 204) {
    const motivo = (await resp.text().catch(() => "")).slice(0, 200);
    return enviar(env, orcamento, chatId, `❌ O GitHub recusou (${resp.status}): ${html(motivo)}`);
  }
  return enviar(env, orcamento, chatId,
    `✅ Enviado para o canal <b>${html(dados.canal)}</b>: ${html(dados.nome)}\n` +
    `Sai em 1 ou 2 minutos. Se der erro, o aviso chega no chat de alertas.\n` +
    `<a href="https://github.com/${html(env.GITHUB_REPO)}/actions/workflows/postar-manual.yml">Acompanhar</a>`);
}
