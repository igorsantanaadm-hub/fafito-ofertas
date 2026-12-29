// @fafitobuscabot — o usuário escreve o que procura e recebe as melhores
// ofertas com link de afiliado (Lomadee e AliExpress). Roda no Cloudflare Workers (plano grátis).
//
// O Telegram chama POST /webhook a cada mensagem (cabeçalho com o segredo
// conferido abaixo). A resposta 200 sai na hora e a busca continua em
// segundo plano (ctx.waitUntil), para o Telegram não reenviar a mensagem.

import { obterOfertas, paginaComLinks, termoNormalizado, POR_PAGINA } from "./busca.js";
import { enviar, editar, tg } from "./telegram.js";
import { html, reais, normalizar, lerTermo } from "./texto.js";
import { guardarMidia, entregarMidia, criarCurto, seguirCurto } from "./midia.js";
import { guardarBio, mostrarBio, mascote } from "./bio.js";
import { politicaPrivacidade, exclusaoDeDados } from "./privacidade.js";
import { postar } from "./postar.js";
import { registrarPost, ligarMidia, verificarWebhook, receberWebhook, buscarComentarios, seguirLinkDoPost } from "./quero.js";
import { contarVisita, irParaCanal, mudancaDeMembro, mostrarEntradas } from "./entradas.js";
import { COMO_PEDIR, lerPedido, criarPedido, listarPedidos, cancelarPedido, cancelarMonitor, receberOfertas } from "./vip.js";

import { acharLink, converterLink, nomeCurto, saberDoItem } from "./colar.js";
import { criarMonitor, conferirMonitores, seguivel } from "./monitor.js";

const LIMITE_EXTERNO = 48;      // plano grátis: 50 chamadas externas por execução
const BUSCAS_POR_HORA = 10;     // por usuário, contra abuso

const BOAS_VINDAS =
  "👋 Oi! Eu sou o <b>Fafito Busca</b>.\n\n" +
  "Me diga o que você procura e eu trago as melhores ofertas com desconto agora.\n\n" +
  "Exemplos:\n• <code>fone bluetooth</code>\n• <code>air fryer</code>\n• <code>ração golden</code>\n\n" +
  "🔗 Achou um produto? Cole o link do anúncio aqui: eu devolvo o link do Fafito e procuro mais barato.\n\n" +
  "🔔 Quer ser avisado quando aparecer? <code>/avisar air fryer até 300</code>\n\n" +
  "/ajuda mostra os comandos.";

const AJUDA =
  "🔎 <b>Como usar</b>\n\n" +
  "Escreva o nome do produto, por exemplo <code>tênis de corrida</code>, ou use <code>/buscar tênis de corrida</code>.\n\n" +
  "Eu mostro até 5 ofertas por vez, da maior para a menor porcentagem de desconto. " +
  "Toque em <b>Ver mais</b> para as próximas.\n\n" +
  "Dica: termos mais específicos trazem resultados melhores (<code>fone jbl</code> em vez de <code>fone</code>).\n\n" +
  "🔗 Cole o link de um anúncio (Amazon, Shopee, AliExpress, Mercado Livre e lojas parceiras) e eu devolvo o link do Fafito.\n\n" +
  "🔔 <code>/avisar fone jbl até 200</code>: eu aviso quando um canal do Fafito postar.\n" +
  "/pedidos mostra e cancela os seus avisos.";

// "oi", "olá!", "bom dia" etc. respondem com as boas-vindas em vez de virar busca
const SAUDACAO = /^(oi+|ola|opa|eai|e ai|hey|hello|hi|bom dia|boa tarde|boa noite|tudo bem|menu|inicio|comecar)[\s!.?,]*$/;

const RODAPE = "\n<i>Preços e estoque podem mudar a qualquer momento. Os links são de afiliado: " +
  "você paga o mesmo e ajuda o Fafito a continuar 💛</i>";

export default {
  /** Crons do wrangler.toml: preços seguidos (de hora em hora) e comentários QUERO (a cada 5 minutos). */
  async scheduled(evento, env, ctx) {
    if (evento.cron === "7 * * * *") {
      ctx.waitUntil(conferirMonitores(env, { restante: LIMITE_EXTERNO }).catch((e) => console.log("[Monitor]", e?.stack || e)));
      return;
    }
    ctx.waitUntil(buscarComentarios(env).catch((e) => console.log("[Meta] busca:", e?.stack || e)));
  },
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method === "POST" && url.pathname === "/vip") return vip(request, env);
    if (request.method === "POST" && url.pathname === "/curto") return criarCurto(request, env);
    if (request.method === "POST" && url.pathname === "/bio") return guardarBio(request, env);
    if (request.method === "GET" && (url.pathname === "/bio" || url.pathname === "/")) {
      contarVisita(request, env, ctx, url);
      return mostrarBio(env, url, request);
    }
    if (request.method === "GET" && url.pathname === "/canal") return irParaCanal(request, env, ctx, url);
    if (request.method === "GET" && url.pathname === "/bio/fafito.webp") return mascote();
    if (request.method === "GET" && url.pathname === "/privacidade") return politicaPrivacidade();
    if (request.method === "GET" && url.pathname === "/exclusao-de-dados") return exclusaoDeDados();
    // "Comenta QUERO": números dos posts e webhook da Meta (quero.js)
    if (request.method === "POST" && url.pathname === "/posts") return registrarPost(request, env);
    const midia = /^\/posts\/(\d+)\/midia$/.exec(url.pathname);
    if (request.method === "POST" && midia) return ligarMidia(request, env, midia[1]);
    if (url.pathname === "/meta") {
      if (request.method === "GET") return verificarWebhook(url, env);
      if (request.method === "POST") return receberWebhook(request, env, ctx);
    }
    const doPost = /^\/p\/(\d{1,7})\/(\d{1,2})$/.exec(url.pathname);
    if (request.method === "GET" && doPost) return seguirLinkDoPost(env, doPost[1], doPost[2]);
    if (url.pathname.startsWith("/ir/")) return seguirCurto(env, url.pathname.slice(4));
    if (url.pathname.startsWith("/midia/")) {
      const nome = url.pathname.slice("/midia/".length);
      if (request.method === "PUT") return guardarMidia(request, env, nome);
      if (request.method === "GET" || request.method === "HEAD") return entregarMidia(request, env, nome);
    }
    if (request.method !== "POST" || url.pathname !== "/webhook") {
      return new Response("Fafito Busca no ar", { status: 200 });
    }
    if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
      return new Response("forbidden", { status: 403 });
    }
    const update = await request.json().catch(() => null);
    if (update) ctx.waitUntil(tratar(update, env).catch((e) => console.log("[Erro]", e?.stack || e)));
    return new Response("ok");
  },
};

/** POST /vip: os bots dos canais mandam as ofertas que acabaram de postar. */
export async function vip(request, env) {
  if (!env.WEBHOOK_SECRET || request.headers.get("X-Fafito-Secret") !== env.WEBHOOK_SECRET) {
    return new Response("forbidden", { status: 403 });
  }
  const corpo = await request.json().catch(() => null);
  if (!Array.isArray(corpo?.ofertas)) return new Response("ofertas?", { status: 400 });
  const r = await receberOfertas(env, { restante: LIMITE_EXTERNO }, corpo.ofertas);
  return Response.json(r);
}

export async function tratar(update, env) {
  const orcamento = { restante: LIMITE_EXTERNO };
  if (update.callback_query) return verMais(update.callback_query, env, orcamento);

  if (update.chat_member) return mudancaDeMembro(update.chat_member, env);

  const msg = update.message;
  if (!msg?.text || msg.chat?.type !== "private") return; // só conversa privada
  const texto = msg.text.trim();
  const chatId = msg.chat.id;

  // botões "Me avise" da /bio: t.me/fafitobuscabot?start=p_<produto> ou t_<termo em base64url>
  const inicio = /^\/start\s+([pt])_([A-Za-z0-9_-]{1,62})$/i.exec(texto);
  if (inicio?.[1] === "p") return criarMonitor(env, orcamento, chatId, msg.from?.id ?? chatId, inicio[2]);
  if (inicio?.[1] === "t") {
    const { termo, precoMax } = lerPedido(lerTermo(inicio[2]));
    return criarPedido(env, orcamento, chatId, msg.from?.id ?? chatId, termo, precoMax);
  }
  if (/^\/start\b/i.test(texto) || SAUDACAO.test(normalizar(texto))) return enviar(env, orcamento, chatId, BOAS_VINDAS);
  if (/^\/ajuda\b|^\/help\b/i.test(texto)) return enviar(env, orcamento, chatId, AJUDA);
  const userId = msg.from?.id ?? chatId;
  if (/^\/avisar\b/i.test(texto)) {
    const { termo, precoMax } = lerPedido(texto);
    return termo ? criarPedido(env, orcamento, chatId, userId, termo, precoMax) : enviar(env, orcamento, chatId, COMO_PEDIR);
  }
  if (/^\/pedidos\b/i.test(texto)) return listarPedidos(env, orcamento, chatId, userId);
  if (/^\/postar\b/i.test(texto)) return postar(env, orcamento, chatId, userId, texto); // só o dono (postar.js)

  if (/^\/entradas\b/i.test(texto)) return mostrarEntradas(env, orcamento, chatId, userId); // só o dono

  const termo = /^\/buscar\b/i.test(texto) ? texto.replace(/^\/buscar(@\w+)?/i, "").trim() : texto;
  if (texto.startsWith("/") && !/^\/buscar\b/i.test(texto)) return enviar(env, orcamento, chatId, AJUDA);
  const link = acharLink(termo);
  if (link) return trocarLink(env, orcamento, chatId, userId, link);
  if (termoNormalizado(termo).length < 2) {
    return enviar(env, orcamento, chatId, "Me diga o que você procura, por exemplo: <code>/buscar air fryer</code>");
  }
  return buscar(env, orcamento, chatId, userId, termo);
}

async function passouDoLimite(env, userId) {
  const { n } = await env.DB.prepare("SELECT COUNT(*) AS n FROM buscas WHERE user_id = ? AND criado > ?")
    .bind(userId, Date.now() - 3600 * 1000).first();
  return n >= BUSCAS_POR_HORA;
}

/** Link de anúncio colado na conversa → o mesmo produto com o link do Fafito (colar.js). O link não é guardado. */
async function trocarLink(env, orcamento, chatId, userId, link) {
  if (await passouDoLimite(env, userId)) {
    return enviar(env, orcamento, chatId, "⏳ Você fez muitas buscas na última hora. Tente de novo daqui a pouco.");
  }
  const aviso = await enviar(env, orcamento, chatId, "🔗 Abrindo o link...");
  const { item, erro } = await converterLink(env, orcamento, link, "busca").catch((e) => {
    console.log("[Bot] link:", e?.message || e);
    return { erro: "Não consegui abrir esse link agora. Tente de novo em alguns minutos." };
  });
  const { nosso, historico: h, nome } = item ? await saberDoItem(env, item) : {};
  // conta no limite de buscas; guarda só o começo do nome do produto, para o botão "Procurar parecidos"
  const termo = nomeCurto(nome);
  const registro = await env.DB.prepare("INSERT INTO buscas (user_id, termo, resultados, criado) VALUES (?, ?, 0, ?)")
    .bind(userId, termo || "(link)", Date.now()).run();
  if (!item) return responder(env, orcamento, chatId, aviso?.result?.message_id, `😕 ${html(erro)}`);

  const linhas = [`🔗 <b>${html(nome || "Produto encontrado")}</b> <i>· ${html(item.loja)}</i>`];
  if (item.preco) linhas.push(`Agora: <b>${reais(item.preco)}</b> (sem cupom)`);
  if (item.preco && h) {
    linhas.push(item.preco <= h.menor ? `📉 É o menor preço que vimos em ${h.dias} dias`
      : `📈 Já vimos por <b>${reais(h.menor)}</b> (acompanho há ${h.dias} dias)`);
  } else if (nosso) linhas.push(`🔥 Postamos por <b>${reais(nosso.preco)}</b> nos últimos 7 dias`);
  const botoes = [[{ text: "🛒 Abrir na loja", url: item.link }]];
  if (seguivel(item.id)) botoes.push([{ text: "🔔 Avise se baixar", callback_data: `p:${item.id}` }]);
  if (termo) botoes.push([{ text: "🔎 Procurar parecidos", callback_data: `s:${registro?.meta?.last_row_id}` }]);
  // os links do AliExpress passam de 1.000 caracteres: vão só no botão
  const copiar = item.link.length <= 200 ? `\n\nPara copiar:\n<code>${html(item.link)}</code>` : "";
  return responder(env, orcamento, chatId, aviso?.result?.message_id,
    `${linhas.join("\n")}${copiar}\n${RODAPE}`, botoes);
}

async function buscar(env, orcamento, chatId, userId, termo) {
  if (await passouDoLimite(env, userId)) {
    return enviar(env, orcamento, chatId, "⏳ Você fez muitas buscas na última hora. Tente de novo daqui a pouco.");
  }

  const aviso = await enviar(env, orcamento, chatId, `🔎 Buscando ofertas de <b>${html(termo)}</b>...`);
  const mensagemId = aviso?.result?.message_id;

  let ofertas;
  try {
    ofertas = await obterOfertas(env, orcamento, termo);
  } catch (e) {
    console.log("[Busca] erro:", e?.message || e);
    return responder(env, orcamento, chatId, mensagemId,
      "😕 Não consegui buscar agora. Tente de novo em alguns minutos.");
  }

  const { itens, proximo } = await paginaComLinks(env, orcamento, ofertas, 0);
  const registro = await env.DB.prepare("INSERT INTO buscas (user_id, termo, resultados, criado) VALUES (?, ?, ?, ?)")
    .bind(userId, termoNormalizado(termo), itens.length, Date.now()).run();
  const buscaId = registro?.meta?.last_row_id;
  // política de privacidade (/privacidade): buscas e avisos com mais de 90 dias são apagados
  const antigo = Date.now() - 90 * 24 * 3600 * 1000;
  await env.DB.prepare("DELETE FROM buscas WHERE criado < ?").bind(antigo).run();
  await env.DB.prepare("DELETE FROM avisos WHERE criado < ?").bind(antigo).run();

  if (!itens.length) {
    const motivo = ofertas.length
      ? `😕 Achei ofertas de <b>${html(termo)}</b>, mas nenhuma de loja parceira disponível agora.`
      : `😕 Não achei ofertas com desconto para <b>${html(termo)}</b> agora.`;
    return responder(env, orcamento, chatId, mensagemId,
      `${motivo}\n\nTente outro termo, mais simples ou com a marca do produto.${await sugestoes(env)}`,
      botaoAvisar(buscaId));
  }
  return responder(env, orcamento, chatId, mensagemId,
    montarLista(`🔎 <b>Ofertas para "${html(termo)}"</b>`, itens, 1), botoesMais(buscaId, proximo));
}

async function verMais(cq, env, orcamento) {
  const [tipo, buscaId, inicio] = String(cq.data || "").split(":");
  await tg(env, orcamento, "answerCallbackQuery", { callback_query_id: cq.id });
  const chatId = cq.message?.chat?.id;
  if (!chatId) return;
  if (tipo === "y") return cancelarMonitor(env, orcamento, chatId, cq.from.id, Number(buscaId));
  if (tipo === "x") return cancelarPedido(env, orcamento, chatId, cq.from.id, Number(buscaId));
  if (tipo === "p") return criarMonitor(env, orcamento, chatId, cq.from.id, buscaId);
  if (tipo === "s") {
    const b = await env.DB.prepare("SELECT termo FROM buscas WHERE id = ? AND user_id = ?")
      .bind(Number(buscaId), cq.from.id).first();
    return b ? buscar(env, orcamento, chatId, cq.from.id, b.termo) : undefined;
  }
  if (tipo === "v") {
    // "🔔 Me avise": o termo da busca vira pedido
    const b = await env.DB.prepare("SELECT termo FROM buscas WHERE id = ? AND user_id = ?")
      .bind(Number(buscaId), cq.from.id).first();
    if (b) await criarPedido(env, orcamento, chatId, cq.from.id, b.termo, null);
    return;
  }
  if (tipo !== "m") return;
  const busca = await env.DB.prepare("SELECT termo FROM buscas WHERE id = ? AND user_id = ?")
    .bind(Number(buscaId), cq.from.id).first();
  if (!busca || !chatId) return;

  const ofertas = await obterOfertas(env, orcamento, busca.termo);
  const pos = Number(inicio) || 0;
  const { itens, proximo } = await paginaComLinks(env, orcamento, ofertas, pos);
  if (!itens.length) return enviar(env, orcamento, chatId, `Essas eram todas as ofertas de <b>${html(busca.termo)}</b> por agora.`);
  // tira o botão da mensagem anterior, para não ficar dois "Ver mais"
  await tg(env, orcamento, "editMessageReplyMarkup", { chat_id: chatId, message_id: cq.message.message_id });
  return enviar(env, orcamento, chatId,
    montarLista(`🔎 <b>Mais ofertas de "${html(busca.termo)}"</b>`, itens, 1), botoesMais(Number(buscaId), proximo));
}

/** Termos que deram resultado nos últimos 3 dias, para o usuário não ficar sem saída. */
async function sugestoes(env) {
  const { results } = await env.DB.prepare(
    "SELECT termo, COUNT(*) AS n FROM buscas WHERE resultados > 0 AND criado > ? GROUP BY termo ORDER BY n DESC, MAX(criado) DESC LIMIT 4",
  ).bind(Date.now() - 3 * 24 * 3600 * 1000).all();
  if (!results?.length) return "";
  return "\n\n💡 Outras pessoas acharam ofertas com: " + results.map((r) => `<code>${html(r.termo)}</code>`).join(", ");
}

function responder(env, orcamento, chatId, mensagemId, texto, botoes) {
  return mensagemId
    ? editar(env, orcamento, chatId, mensagemId, texto, botoes)
    : enviar(env, orcamento, chatId, texto, botoes);
}

export function montarLista(titulo, itens, primeiro = 1) {
  const linhas = itens.map((p, k) => {
    const pct = Math.round(p.desconto * 100);
    const loja = p.loja ? ` <i>· ${html(p.loja)}</i>` : "";
    return `<b>${primeiro + k}.</b> ${html(p.nome.slice(0, 80))}${loja}\n` +
      `<s>${reais(p.original)}</s> → <b>${reais(p.preco)}</b> (-${pct}%)\n` +
      `🛒 <a href="${html(p.link)}">Ver oferta</a>`;
  });
  return `${titulo}\n\n${linhas.join("\n\n")}\n${RODAPE}`;
}

function botoesMais(buscaId, proximo) {
  if (!buscaId) return undefined;
  const linhas = proximo === null || proximo === undefined
    ? [] : [[{ text: `Ver mais ▶`, callback_data: `m:${buscaId}:${proximo}` }]];
  return [...linhas, ...botaoAvisar(buscaId)];
}

function botaoAvisar(buscaId) {
  return buscaId ? [[{ text: "🔔 Me avise de novas ofertas", callback_data: `v:${buscaId}` }]] : undefined;
}

export { POR_PAGINA };
