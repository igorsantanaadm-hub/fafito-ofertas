// "Me avise se baixar": segue o preço de um produto exato do AliExpress ou da Shopee e avisa no
// privado do @fafitobuscabot. Quem confere é o cron de hora em hora (wrangler.toml).
// A Amazon não entra: só a Creators API pode informar preço, e ela ainda não foi liberada.

import { enviar } from "./telegram.js";
import { html, reais } from "./texto.js";
import { detalharAliExpress, detalharVarios } from "./aliexpress.js";
import { detalharShopee } from "./shopee.js";
import { anotarPrecos, diaBrt } from "./precos.js";

const HORA = 3600 * 1000;
export const MAX_MONITORES = 5;
export const DIAS_MONITOR = 30;
const INTERVALO = 6 * HORA;      // cada produto é conferido 4 vezes por dia
const QUEDA_MINIMA = 0.03;       // avisa a partir de 3% abaixo do último preço avisado
const POR_RODADA = { ali: 60, shp: 15 };

export const seguivel = (id) => /^(ali|shp)-\d{1,20}$/.test(String(id || ""));
export const ativos = "ativo = 1 AND criado > ?";
export const desde = (agora = Date.now()) => agora - DIAS_MONITOR * 24 * HORA;

export async function criarMonitor(env, orcamento, chatId, userId, item, agora = Date.now()) {
  const falhou = (t) => enviar(env, orcamento, chatId, t);
  if (!seguivel(item)) return falhou("Não consigo seguir o preço desse produto.");
  const igual = await env.DB.prepare(`SELECT id FROM monitores WHERE user_id = ? AND item = ? AND ${ativos}`)
    .bind(userId, item, desde(agora)).first();
  const { n } = await env.DB.prepare(`SELECT COUNT(*) AS n FROM monitores WHERE user_id = ? AND ${ativos}`)
    .bind(userId, desde(agora)).first();
  if (!igual && n >= MAX_MONITORES) {
    return falhou(`Você já segue ${MAX_MONITORES} produtos. Cancele um em /pedidos para seguir outro.`);
  }
  const codigo = item.slice(4);
  let p;
  try {
    p = await (item.startsWith("ali-") ? detalharAliExpress : detalharShopee)(env, orcamento, codigo);
  } catch (e) {
    console.log("[Monitor]", e?.message || e);
    return falhou("😕 A loja não respondeu agora. Toque no botão de novo em alguns minutos.");
  }
  if (!p) return falhou("😕 Esse produto não está mais à venda (ou saiu do programa da loja).");
  await anotarPrecos(env, [[item, diaBrt(agora), Math.round(p.preco * 100)]]);
  if (igual) {
    await env.DB.prepare("UPDATE monitores SET preco = ?, criado = ?, conferido = ? WHERE id = ?")
      .bind(p.preco, agora, agora, igual.id).run();
  } else {
    await env.DB.prepare("INSERT INTO monitores (user_id, chat_id, item, nome, preco, criado, conferido, ativo) VALUES (?, ?, ?, ?, ?, ?, ?, 1)")
      .bind(userId, chatId, item, p.nome, p.preco, agora, agora).run();
  }
  return enviar(env, orcamento, chatId,
    `✅ Combinado! Estou de olho em:\n\n<b>${html(p.nome)}</b> <i>· ${p.loja}</i>\nAgora: <b>${reais(p.preco)}</b>\n\n` +
    `Aviso aqui se o preço cair (pelos próximos ${DIAS_MONITOR} dias). O preço pode mudar conforme cor, tamanho e cupom.\n` +
    `🛒 <a href="${html(p.link)}">Ver na loja</a>\n\n/pedidos mostra e cancela os seus avisos.\n<i>Link de afiliado.</i>`);
}

/** Cron: confere os produtos parados há mais tempo e avisa quem segue os que baixaram. */
export async function conferirMonitores(env, orcamento, agora = Date.now()) {
  if (!env.DB) return null;
  // política de privacidade: o que venceu há mais de 60 dias é apagado (90 no total)
  await env.DB.prepare("DELETE FROM monitores WHERE criado < ?").bind(agora - 90 * 24 * HORA).run();
  await env.DB.prepare("DELETE FROM precos WHERE dia < ?").bind(diaBrt(agora - 120 * 24 * HORA)).run();
  const vez = async (prefixo, limite) => (await env.DB.prepare(
    `SELECT item FROM monitores WHERE ${ativos} AND conferido < ? AND item LIKE ? GROUP BY item ORDER BY MIN(conferido) LIMIT ?`,
  ).bind(desde(agora), agora - INTERVALO + 60 * 1000, prefixo + "-%", limite).all()).results.map((r) => r.item);

  const vistos = [], produtos = new Map();
  const ali = await vez("ali", POR_RODADA.ali);
  for (let i = 0; i < ali.length; i += 20) {
    const lote = ali.slice(i, i + 20);
    try {
      for (const p of await detalharVarios(env, orcamento, lote.map((x) => x.slice(4)))) produtos.set(p.id, p);
      vistos.push(...lote);
    } catch (e) { console.log("[Monitor] AliExpress:", e?.message || e); break; }
  }
  for (const item of await vez("shp", POR_RODADA.shp)) {
    try {
      const p = await detalharShopee(env, orcamento, item.slice(4));
      if (p) produtos.set(item, p);
      vistos.push(item);
    } catch (e) { console.log("[Monitor] Shopee:", e?.message || e); break; }
  }
  await anotarPrecos(env, [...produtos.values()].map((p) => [p.id, diaBrt(agora), Math.round(p.preco * 100)]));

  let avisos = 0;
  for (const item of vistos) {
    const p = produtos.get(item);
    const { results } = await env.DB.prepare(`SELECT id, user_id, chat_id, preco FROM monitores WHERE item = ? AND ${ativos}`)
      .bind(item, desde(agora)).all();
    let faltou = false;
    for (const m of results) {
      if (!p || p.preco > m.preco * (1 - QUEDA_MINIMA)) continue;
      if (orcamento.restante < 1) { faltou = true; break; } // fica para a próxima rodada
      const r = await enviar(env, orcamento, m.chat_id,
        `📉 <b>Baixou!</b>\n\n${html(p.nome)} <i>· ${p.loja}</i>\n<s>${reais(m.preco)}</s> → <b>${reais(p.preco)}</b>\n` +
        `🛒 <a href="${html(p.link)}">Ver oferta</a>\n\n<i>Preço pode mudar a qualquer momento. Link de afiliado. /pedidos cancela o aviso.</i>`);
      if (r?.ok) {
        avisos++;
        await env.DB.prepare("UPDATE monitores SET preco = ? WHERE id = ?").bind(p.preco, m.id).run();
      } else if (r?.error_code === 403) {
        await env.DB.prepare("UPDATE monitores SET ativo = 0 WHERE user_id = ?").bind(m.user_id).run();
      }
    }
    if (!faltou) await env.DB.prepare("UPDATE monitores SET conferido = ? WHERE item = ?").bind(agora, item).run();
  }
  return { conferidos: vistos.length, avisos };
}
