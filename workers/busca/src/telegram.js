// Chamadas à API do Telegram (cada uma gasta do orçamento da execução).

import { chamar } from "./lomadee.js";

export async function tg(env, orcamento, metodo, corpo) {
  const resp = await chamar(orcamento, `https://api.telegram.org/bot${env.BUSCA_BOT_TOKEN}/${metodo}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
  });
  const dados = await resp.json().catch(() => ({}));
  if (!dados.ok) console.log(`[Telegram] ${metodo} falhou: ${JSON.stringify(dados).slice(0, 300)}`);
  return dados;
}

export function enviar(env, orcamento, chatId, texto, botoes) {
  return tg(env, orcamento, "sendMessage", {
    chat_id: chatId,
    text: texto,
    parse_mode: "HTML",
    link_preview_options: { is_disabled: true },
    ...(botoes ? { reply_markup: { inline_keyboard: botoes } } : {}),
  });
}

export function editar(env, orcamento, chatId, mensagemId, texto, botoes) {
  return tg(env, orcamento, "editMessageText", {
    chat_id: chatId,
    message_id: mensagemId,
    text: texto,
    parse_mode: "HTML",
    link_preview_options: { is_disabled: true },
    ...(botoes ? { reply_markup: { inline_keyboard: botoes } } : {}),
  });
}
