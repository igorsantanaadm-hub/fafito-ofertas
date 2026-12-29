// Entradas no canal principal (Geral), com a origem de cada uma.
//
//   GET /canal?o=<origem>  botão da /bio: conta o toque e leva ao link de convite daquela origem
//   update chat_member     o Telegram avisa quem entrou (e por qual link) ou saiu do canal
//   /entradas              números de 7 e 30 dias, só para o dono, no privado do bot
//
// O banco guarda só evento, origem e data: nada que identifique a pessoa.
// O @fafitobuscabot precisa ser administrador do canal, com permissão de convidar usuários.

import { enviar, tg } from "./telegram.js";

export const ORIGENS = ["instagram", "tiktok", "youtube", "x", "facebook"];
const DIRETO = "direto";        // página aberta sem ?o= ou com origem desconhecida
const FORA = "fora da página";  // entrou pelo @ do canal, pela busca do Telegram ou por outro link
const DIA = 24 * 3600 * 1000;
const ROBO = /bot|crawl|spider|preview|facebookexternalhit|facebookcatalog|whatsapp|slurp|curl|wget|python|headless/i;

export function lerOrigem(valor) {
  const o = String(valor || "").toLowerCase();
  return ORIGENS.includes(o) ? o : DIRETO;
}

/** Grava um evento. Nunca quebra a página: sem banco ou com erro, só registra no log. */
export async function contar(env, evento, origem) {
  if (!env.DB) return;
  try {
    await env.DB.prepare("INSERT INTO entradas (evento, origem, criado) VALUES (?, ?, ?)")
      .bind(evento, origem, Date.now()).run();
  } catch (e) {
    console.log("[Entradas]", e?.message || e);
  }
}

export const humano = (request) => !ROBO.test(request.headers.get("User-Agent") || "");

/** Visita à /bio. Filtrar ou buscar não conta de novo. */
export function contarVisita(request, env, ctx, url) {
  if (["canal", "ate", "loja", "q", "post"].some((k) => url.searchParams.has(k)) || !humano(request)) return;
  ctx.waitUntil(contar(env, "visita", lerOrigem(url.searchParams.get("o"))));
}

/** Link de convite da origem: criado uma vez e guardado. "" se o Telegram recusar. */
async function linkDaOrigem(env, origem) {
  if (!env.DB || !env.CANAL_PRINCIPAL_ID) return "";
  const ler = () => env.DB.prepare("SELECT link FROM convites WHERE origem = ?").bind(origem).first();
  const salvo = await ler();
  if (salvo) return salvo.link;
  const r = await tg(env, { restante: 1 }, "createChatInviteLink", { chat_id: env.CANAL_PRINCIPAL_ID, name: origem });
  const link = r?.result?.invite_link || "";
  if (!link.startsWith("https://t.me/")) return "";
  // dois toques ao mesmo tempo: vale o primeiro que gravou
  await env.DB.prepare("INSERT OR IGNORE INTO convites (origem, link, criado) VALUES (?, ?, ?)")
    .bind(origem, link, Date.now()).run();
  return (await ler())?.link || link;
}

/** GET /canal: conta o toque e redireciona. Sem link de convite, vai para o endereço público do canal. */
export async function irParaCanal(request, env, ctx, url) {
  const origem = lerOrigem(url.searchParams.get("o"));
  let destino = "";
  if (humano(request)) {
    ctx.waitUntil(contar(env, "toque", origem));
    destino = await linkDaOrigem(env, origem).catch((e) => { console.log("[Entradas] link:", e?.message || e); return ""; });
  }
  return new Response(null, {
    status: 302,
    headers: { Location: destino || env.CANAL_PRINCIPAL_LINK || "https://t.me/fafitoofertas", "Cache-Control": "no-store" },
  });
}

const dentro = (m) => ["creator", "administrator", "member"].includes(m?.status) || (m?.status === "restricted" && m.is_member === true);

/** update chat_member do Telegram: só o canal principal, só quem entrou ou saiu. */
export async function mudancaDeMembro(cm, env) {
  if (!env.CANAL_PRINCIPAL_ID || String(cm?.chat?.id) !== String(env.CANAL_PRINCIPAL_ID)) return;
  if (cm.new_chat_member?.user?.is_bot) return;
  const antes = dentro(cm.old_chat_member);
  const agora = dentro(cm.new_chat_member);
  if (antes === agora) return;
  if (!agora) return contar(env, "saiu", "");
  const nome = cm.invite_link?.name;
  return contar(env, "entrou", ORIGENS.includes(nome) || nome === DIRETO ? nome : FORA);
}

/** /entradas: visitas, toques e entradas por origem, e o total de saídas. */
export async function mostrarEntradas(env, orcamento, chatId, userId) {
  if (!env.DONO_TELEGRAM_ID || String(userId) !== String(env.DONO_TELEGRAM_ID)) {
    return enviar(env, orcamento, chatId, "Esse comando é só do dono do Fafito. Para buscar ofertas, me diga o que você procura.");
  }
  const blocos = [];
  for (const dias of [7, 30]) {
    const { results } = await env.DB.prepare(
      "SELECT origem, evento, COUNT(*) AS n FROM entradas WHERE criado > ? GROUP BY origem, evento",
    ).bind(Date.now() - dias * DIA).all();
    const n = (origem, evento) => results.find((r) => r.origem === origem && r.evento === evento)?.n || 0;
    const total = (evento) => results.filter((r) => r.evento === evento).reduce((s, r) => s + r.n, 0);
    const linhas = [...ORIGENS, DIRETO]
      .filter((o) => results.some((r) => r.origem === o))
      .sort((a, b) => n(b, "entrou") - n(a, "entrou") || n(b, "visita") - n(a, "visita"))
      .map((o) => `• ${o}: ${n(o, "visita")} visitas → ${n(o, "toque")} toques → <b>${n(o, "entrou")} entraram</b>`);
    if (n(FORA, "entrou")) linhas.push(`• ${FORA}: <b>${n(FORA, "entrou")} entraram</b>`);
    blocos.push(`<b>Últimos ${dias} dias</b>\n${linhas.join("\n") || "Nada registrado ainda."}\n` +
      `Total: ${total("entrou")} entraram, ${total("saiu")} saíram`);
  }
  return enviar(env, orcamento, chatId, `📈 <b>Entradas no canal principal</b>\n\n${blocos.join("\n\n")}`);
}
