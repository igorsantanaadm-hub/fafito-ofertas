// Pedidos VIP: a pessoa pede no privado ("/avisar air fryer até 300") e o bot
// avisa quando um canal do Fafito posta uma oferta que combina.
//
// Os bots dos canais (GitHub Actions) chamam POST /vip depois de postar, com as
// ofertas que saíram e o cabeçalho X-Fafito-Secret (o mesmo segredo do webhook,
// derivado do token do bot: nenhum secret novo).

import { enviar, tg } from "./telegram.js";
import { combina, palavrasDaBusca, html, reais, normalizar } from "./texto.js";

export const MAX_PEDIDOS = 5;          // pedidos ativos por pessoa
export const DIAS_VALIDADE = 30;       // pedido some sozinho depois disso
export const AVISOS_POR_DIA = 5;       // por pessoa, para não virar spam
const DIA = 24 * 3600 * 1000;

export const COMO_PEDIR =
  "🔔 <b>Pedidos VIP</b>\n\n" +
  "Me diga o que você quer e eu aviso quando aparecer oferta nos canais do Fafito:\n\n" +
  "• <code>/avisar air fryer</code>\n" +
  "• <code>/avisar fone jbl até 200</code> (só abaixo desse preço)\n\n" +
  `Até ${MAX_PEDIDOS} pedidos por vez, valem ${DIAS_VALIDADE} dias. /pedidos mostra e cancela.`;

/** "air fryer até 300" → { termo: "air fryer", precoMax: 300 }; "1.299,90" vira 1299.9. */
export function lerPedido(texto) {
  const t = String(texto ?? "").replace(/^\/avisar(@\w+)?/i, "").trim();
  const m = t.match(/^(.*?)\s+(?:at[eé]|por at[eé]|max(?:imo)?|abaixo de|menos de)\s*(?:r\$)?\s*([\d.]+(?:,\d{1,2})?)\s*(?:reais|r\$)?\s*$/i);
  if (!m) return { termo: t.slice(0, 60), precoMax: null };
  const valor = Number(m[2].replace(/\./g, "").replace(",", "."));
  return { termo: m[1].trim().slice(0, 60), precoMax: valor > 0 ? valor : null };
}

import { ativos as monitorAtivo, desde as monitorDesde } from "./monitor.js";

const ativos = "ativo = 1 AND criado > ?";

export async function criarPedido(env, orcamento, chatId, userId, termo, precoMax) {
  const limpo = normalizar(termo).replace(/\s+/g, " ").trim();
  if (palavrasDaBusca(limpo).length === 0 || limpo.length < 2) return enviar(env, orcamento, chatId, COMO_PEDIR);
  const desde = Date.now() - DIAS_VALIDADE * DIA;
  const { n } = await env.DB.prepare(`SELECT COUNT(*) AS n FROM pedidos WHERE user_id = ? AND ${ativos}`)
    .bind(userId, desde).first();
  const igual = await env.DB.prepare(`SELECT id FROM pedidos WHERE user_id = ? AND termo = ? AND ${ativos}`)
    .bind(userId, limpo, desde).first();
  if (igual) {
    await env.DB.prepare("UPDATE pedidos SET preco_max = ?, criado = ? WHERE id = ?")
      .bind(precoMax, Date.now(), igual.id).run();
  } else if (n >= MAX_PEDIDOS) {
    return enviar(env, orcamento, chatId,
      `Você já tem ${MAX_PEDIDOS} pedidos ativos. Cancele um em /pedidos para fazer outro.`);
  } else {
    await env.DB.prepare("INSERT INTO pedidos (user_id, chat_id, termo, preco_max, criado, ativo) VALUES (?, ?, ?, ?, ?, 1)")
      .bind(userId, chatId, limpo, precoMax, Date.now()).run();
  }
  const preco = precoMax ? ` até <b>${reais(precoMax)}</b>` : "";
  return enviar(env, orcamento, chatId,
    `✅ Combinado! Aviso aqui quando aparecer <b>${html(limpo)}</b>${preco} nos canais do Fafito ` +
    `(pelos próximos ${DIAS_VALIDADE} dias).\n\n/pedidos mostra e cancela os seus pedidos.`);
}

export async function listarPedidos(env, orcamento, chatId, userId) {
  const { results } = await env.DB.prepare(
    `SELECT id, termo, preco_max FROM pedidos WHERE user_id = ? AND ${ativos} ORDER BY criado`,
  ).bind(userId, Date.now() - DIAS_VALIDADE * DIA).all();
  const { results: seguidos } = await env.DB.prepare(
    `SELECT id, nome, preco FROM monitores WHERE user_id = ? AND ${monitorAtivo} ORDER BY criado`,
  ).bind(userId, monitorDesde()).all();
  if (!results?.length && !seguidos?.length) return enviar(env, orcamento, chatId, "Você não tem pedidos ativos.\n\n" + COMO_PEDIR);
  const linhas = results.map((p, k) =>
    `<b>${k + 1}.</b> ${html(p.termo)}${p.preco_max ? ` (até ${reais(p.preco_max)})` : ""}`);
  const botoes = results.map((p, k) => [{ text: `❌ Cancelar ${k + 1}. ${p.termo.slice(0, 30)}`, callback_data: `x:${p.id}` }]);
  const partes = linhas.length ? [`🔔 <b>Seus pedidos</b>\n\n${linhas.join("\n")}`] : [];
  if (seguidos.length) {
    partes.push("📉 <b>Preços que estou seguindo</b>\n\n" + seguidos.map((p, k) =>
      `<b>${results.length + k + 1}.</b> ${html(p.nome.slice(0, 70))} (${reais(p.preco)})`).join("\n"));
    botoes.push(...seguidos.map((p, k) => [{
      text: `❌ Cancelar ${results.length + k + 1}. ${p.nome.slice(0, 30)}`, callback_data: `y:${p.id}` }]));
  }
  return enviar(env, orcamento, chatId, partes.join("\n\n"), botoes);
}

export async function cancelarMonitor(env, orcamento, chatId, userId, id) {
  await env.DB.prepare("UPDATE monitores SET ativo = 0 WHERE id = ? AND user_id = ?").bind(id, userId).run();
  return listarPedidos(env, orcamento, chatId, userId);
}

export async function cancelarPedido(env, orcamento, chatId, userId, pedidoId) {
  await env.DB.prepare("UPDATE pedidos SET ativo = 0 WHERE id = ? AND user_id = ?").bind(pedidoId, userId).run();
  return listarPedidos(env, orcamento, chatId, userId);
}

/**
 * Ofertas postadas pelos canais → avisos no privado.
 * ofertas: [{ id, nome, preco, original, link, loja, canal_nome, canal_link }]
 */
export async function receberOfertas(env, orcamento, ofertas) {
  const agora = Date.now();
  const { results: pedidos } = await env.DB.prepare(
    `SELECT id, user_id, chat_id, termo, preco_max FROM pedidos WHERE ${ativos}`,
  ).bind(agora - DIAS_VALIDADE * DIA).all();
  let enviados = 0;
  if (!pedidos?.length) return { pedidos: 0, enviados };
  const bloqueados = new Set();

  for (const o of ofertas.slice(0, 20)) {
    if (!o?.id || !o?.nome || !o?.link) continue;
    for (const p of pedidos) {
      if (bloqueados.has(p.user_id)) continue;
      if (!combina(o.nome, palavrasDaBusca(p.termo))) continue;
      if (p.preco_max && !(Number(o.preco) <= p.preco_max)) continue;
      const ja = await env.DB.prepare("SELECT 1 AS x FROM avisos WHERE pedido_id = ? AND item_id = ?")
        .bind(p.id, String(o.id)).first();
      if (ja) continue;
      const { n } = await env.DB.prepare("SELECT COUNT(*) AS n FROM avisos WHERE user_id = ? AND criado > ?")
        .bind(p.user_id, agora - DIA).first();
      if (n >= AVISOS_POR_DIA) continue;
      if (orcamento.restante < 2) return { pedidos: pedidos.length, enviados };

      const r = await enviar(env, orcamento, p.chat_id, textoAviso(p, o));
      if (r?.ok) {
        enviados++;
        await env.DB.prepare("INSERT INTO avisos (pedido_id, item_id, user_id, criado) VALUES (?, ?, ?, ?)")
          .bind(p.id, String(o.id), p.user_id, agora).run();
      } else if (r?.error_code === 403) {
        // a pessoa bloqueou o bot: desliga os pedidos dela
        bloqueados.add(p.user_id);
        await env.DB.prepare("UPDATE pedidos SET ativo = 0 WHERE user_id = ?").bind(p.user_id).run();
      }
    }
  }
  return { pedidos: pedidos.length, enviados };
}

export function textoAviso(p, o) {
  const preco = Number(o.preco);
  const original = Number(o.original);
  const pct = original > preco ? Math.round((1 - preco / original) * 100) : 0;
  const precos = pct > 0 ? `<s>${reais(original)}</s> → <b>${reais(preco)}</b> (-${pct}%)` : `<b>${reais(preco)}</b>`;
  const loja = o.loja ? ` <i>· ${html(o.loja)}</i>` : "";
  const canal = o.canal_link
    ? `\n\n📢 Saiu agora no <a href="${html(o.canal_link)}">${html(o.canal_nome || "canal do Fafito")}</a>`
    : "";
  return `🔔 <b>Achei o que você pediu: "${html(p.termo)}"</b>\n\n` +
    `${html(String(o.nome).slice(0, 100))}${loja}\n${precos}\n🛒 <a href="${html(o.link)}">Ver oferta</a>` +
    `${canal}\n\n<i>Preço pode mudar a qualquer momento. /pedidos mostra e cancela os seus pedidos.</i>`;
}

export { tg };
