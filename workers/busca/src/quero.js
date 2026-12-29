// "Comenta QUERO que te mando o link no direct" (Instagram e Facebook).
//
// 1. Antes de publicar, o robô (Python) registra o post: POST /posts com os links de afiliado
//    → número do post ("POST 123"), que vai na legenda. Depois de publicar, POST /posts/123/midia
//    liga o número aos ids do Instagram/Facebook.
// 2. A Meta chama /meta (webhook do app):
//    - comentário com "quero" (qualquer caixa) num post nosso → resposta privada (direct) com o
//      link daquele post, uma vez por comentário (tabela respostas);
//    - mensagem no direct com "POST 123" → responde com os links do post 123.
//    Além do webhook, buscarComentarios() roda a cada 5 min (cron) e responde os QUERO que a Meta não avisou.
//    O post do comentário sai do id da mídia; se o id ainda não foi ligado, lê a legenda da mídia
//    e procura o "POST 123" nela.
//
// Segredos (opcionais: sem eles /meta responde 503 e o resto do Worker segue igual):
//   META_TOKEN        token da Página (o mesmo dos vídeos) — manda as mensagens
//   META_APP_SECRET   chave secreta do app — confere a assinatura X-Hub-Signature-256
//   META_VERIFY_TOKEN texto combinado na configuração do webhook (verificação GET)
// Opcional: META_RESPOSTA_PUBLICA = "nao" desliga a resposta pública "Te mandei no direct!". META_BUSCA = "nao" desliga a busca.

const GRAPH = "https://graph.facebook.com/v23.0";
const DM_MAX = 950;         // o direct do Instagram corta em 1000 caracteres
const QUERO = /\bquero+\b/i;
const NUMERO_POST = /\bpost\s*(?:n[ºo°.]?\s*)?#?\s*(\d{1,7})\b/i;
const RESPOSTA_PUBLICA = "Te mandei no direct! 🧡";

function autorizado(request, env) {
  return env.WEBHOOK_SECRET && request.headers.get("X-Fafito-Secret") === env.WEBHOOK_SECRET;
}

/** POST /posts {tipo, titulo, links: [{nome, link}]} → {numero}. */
export async function registrarPost(request, env) {
  if (!autorizado(request, env)) return new Response("forbidden", { status: 403 });
  const corpo = await request.json().catch(() => null);
  const links = (Array.isArray(corpo?.links) ? corpo.links : [])
    .map((x) => ({ nome: String(x?.nome || "").slice(0, 80), link: String(x?.link || "") }))
    .filter((x) => /^https:\/\//.test(x.link))
    .slice(0, 20);
  if (!links.length) return new Response("links?", { status: 400 });
  const linha = await env.DB.prepare(
    "INSERT INTO posts (tipo, titulo, links, criado) VALUES (?, ?, ?, ?) RETURNING numero")
    .bind(String(corpo.tipo || "video").slice(0, 20), String(corpo.titulo || "").slice(0, 120),
      JSON.stringify(links), Date.now())
    .first();
  return Response.json({ numero: linha.numero });
}

/** POST /posts/123/midia {ig, fb}: liga o número aos ids publicados. */
export async function ligarMidia(request, env, numero) {
  if (!autorizado(request, env)) return new Response("forbidden", { status: 403 });
  const corpo = await request.json().catch(() => ({}));
  const ig = corpo?.ig ? String(corpo.ig) : null;
  const fb = corpo?.fb ? String(corpo.fb) : null;
  await env.DB.prepare("UPDATE posts SET ig = COALESCE(?, ig), fb = COALESCE(?, fb) WHERE numero = ?")
    .bind(ig, fb, Number(numero)).run();
  return Response.json({ ok: true });
}

/** GET /meta: verificação do webhook (hub.challenge). */
export function verificarWebhook(url, env) {
  const ok = env.META_VERIFY_TOKEN && url.searchParams.get("hub.mode") === "subscribe" &&
    url.searchParams.get("hub.verify_token") === env.META_VERIFY_TOKEN;
  return ok ? new Response(url.searchParams.get("hub.challenge") || "", { status: 200 })
    : new Response("forbidden", { status: 403 });
}

async function hmacHex(segredo, corpo) {
  const chave = await crypto.subtle.importKey("raw", new TextEncoder().encode(segredo),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const assinatura = await crypto.subtle.sign("HMAC", chave, new TextEncoder().encode(corpo));
  return [...new Uint8Array(assinatura)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function iguais(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

/**
 * Diário do webhook (KV "meta:diario", últimos 30 registros, 7 dias): quando chegou, o resultado e o
 * tipo do evento ou o erro da Graph API. Sem texto de comentário nem id de pessoa. Serve para o
 * workflow "Meta: diagnóstico do QUERO" mostrar se a Meta está entregando os eventos.
 */
export async function anotar(env, registro) {
  if (!env.MIDIA) return;
  try {
    const lista = JSON.parse((await env.MIDIA.get("meta:diario")) || "[]");
    lista.unshift({ quando: new Date().toISOString(), ...registro });
    await env.MIDIA.put("meta:diario", JSON.stringify(lista.slice(0, 30)), { expirationTtl: 7 * 24 * 3600 });
  } catch (e) {
    console.log("[Meta] diário:", e?.message || e);
  }
}

function resumo(dados) {
  const campos = (dados?.entry || []).flatMap((e) => [
    ...(e.changes || []).map((m) => m.field),
    ...(e.messaging || []).map(() => "messaging"),
  ]);
  return { objeto: dados?.object || null, campos: [...new Set(campos)] };
}

/** POST /meta: eventos da Meta. Responde 200 na hora e trata em segundo plano. */
export async function receberWebhook(request, env, ctx) {
  if (!env.META_APP_SECRET || !env.META_TOKEN) return new Response("meta desligada", { status: 503 });
  const corpo = await request.text();
  const recebida = (request.headers.get("X-Hub-Signature-256") || "").replace(/^sha256=/, "");
  if (!recebida || !iguais(recebida, await hmacHex(env.META_APP_SECRET, corpo))) {
    ctx.waitUntil(anotar(env, { resultado: recebida ? "assinatura inválida" : "sem assinatura" }));
    return new Response("assinatura", { status: 403 });
  }
  let dados;
  try { dados = JSON.parse(corpo); } catch { return new Response("json?", { status: 400 }); }
  ctx.waitUntil(anotar(env, { resultado: "recebido", ...resumo(dados) }));
  ctx.waitUntil(tratarMeta(dados, env).catch((e) => console.log("[Meta] erro:", e?.stack || e)));
  return new Response("ok");
}

async function graph(env, caminho, metodo = "GET", corpo = null) {
  const url = `${GRAPH}/${caminho}${caminho.includes("?") ? "&" : "?"}access_token=${encodeURIComponent(env.META_TOKEN)}`;
  const resp = await fetch(url, metodo === "GET" ? {} : {
    method: metodo, headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo),
  });
  const json = await resp.json().catch(() => ({}));
  if (!resp.ok || json.error) {
    const erro = `${metodo} ${caminho.split("?")[0].replace(/\d{6,}/g, "<id>")}: ${resp.status} ${json.error?.message || ""}`;
    console.log(`[Meta] ${erro}`);
    await anotar(env, { resultado: "erro na Graph API", erro: erro.slice(0, 300) });
  }
  return resp.ok ? json : null;
}

async function postPorNumero(env, numero) {
  return env.DB.prepare("SELECT numero, links FROM posts WHERE numero = ?").bind(Number(numero)).first();
}

/** Post do Fafito a que a mídia pertence: pelo id ligado ou pelo "POST 123" da legenda. */
async function postDaMidia(env, rede, midiaId) {
  if (!midiaId) return null;
  const coluna = rede === "instagram" ? "ig" : "fb";
  const ligado = await env.DB.prepare(`SELECT numero, links FROM posts WHERE ${coluna} = ?`).bind(String(midiaId)).first();
  if (ligado) return ligado;
  const campo = rede === "instagram" ? "caption" : "message";
  const m = await graph(env, `${midiaId}?fields=${campo}`);
  const achado = NUMERO_POST.exec(m?.[campo] || "");
  return achado ? postPorNumero(env, achado[1]) : null;
}

const LINK_LONGO = 200; // os links do AliExpress passam de 1.000 caracteres e não cabem no direct

/** Link que cabe no direct: os longos viram <worker>/p/<post>/<posição>. A Amazon nunca passa por redirecionador. */
function linkCurto(base, numero, i, link) {
  if (!base || link.length <= LINK_LONGO || /^https:\/\/([\w-]+\.)*(amazon\.com\.br|amzn\.to)\//i.test(link)) return link;
  return `${base}/p/${numero}/${i + 1}`;
}

/** GET /p/31/1: leva ao 1º link do POST 31. */
export async function seguirLinkDoPost(env, numero, posicao) {
  const post = await postPorNumero(env, numero);
  const link = JSON.parse(post?.links || "[]")[Number(posicao) - 1]?.link;
  if (!link || !/^https:\/\//.test(link)) return new Response("não encontrado", { status: 404 });
  return new Response(null, { status: 302, headers: { Location: link, "Cache-Control": "no-store" } });
}

export function textoLinks(post, base = "") {
  const links = JSON.parse(post.links || "[]").map((x, i) => ({ ...x, link: linkCurto(base, post.numero, i, x.link) }));
  const cabeca = `Oi! Aqui está o que você pediu (POST ${post.numero}) 🧡\n`;
  const pe = "\n#publi · link de afiliado";
  const resto = base ? `\n\nTodos os links: ${base}/bio?post=${post.numero}` : "";
  let corpo = "", cortou = false;
  for (const [i, x] of links.entries()) {
    const linha = links.length > 1 ? `\n${i + 1}. ${x.nome ? x.nome + ": " : ""}${x.link}` : `\n${x.nome ? x.nome + "\n" : ""}👉 ${x.link}`;
    if ((cabeca + corpo + linha + resto + pe).length > DM_MAX) { cortou = true; break; }
    corpo += linha;
  }
  return cabeca + corpo + (cortou ? resto : "") + "\n" + pe;
}

/** Marca o evento como respondido; false se já tinha sido (a Meta reenvia eventos). */
async function primeiraVez(env, id, numero) {
  const r = await env.DB.prepare(
    "INSERT INTO respostas (id, numero, criado) VALUES (?, ?, ?) ON CONFLICT(id) DO NOTHING RETURNING id")
    .bind(String(id), numero ?? null, Date.now()).first();
  return Boolean(r);
}

async function responderComentario(env, rede, contaId, comentarioId, autorId, texto, midiaId) {
  if (!comentarioId || !QUERO.test(texto || "")) return;
  if (autorId && String(autorId) === String(contaId)) return; // o próprio perfil
  const post = await postDaMidia(env, rede, midiaId);
  if (!post) return anotar(env, { resultado: "comentário QUERO num post sem número", rede });
  if (!(await primeiraVez(env, `c:${comentarioId}`, post.numero))) return;
  await anotar(env, { resultado: "respondendo QUERO", rede, post: post.numero });
  // resposta privada: 1 mensagem por comentário, até 7 dias depois dele
  const dm = { recipient: { comment_id: comentarioId }, message: { text: textoLinks(post, env.ENDERECO) } };
  const foi = (await graph(env, `${contaId}/messages`, "POST", dm)) ||
    // a documentação da Meta cita os dois endereços: o do Instagram e o da Página (dona do token)
    (rede === "instagram" ? await graph(env, "me/messages", "POST", dm) : null);
  if (!foi) return; // sem direct, não promete "te mandei no direct"
  if (env.META_RESPOSTA_PUBLICA !== "nao") {
    const caminho = rede === "instagram" ? `${comentarioId}/replies` : `${comentarioId}/comments`;
    await graph(env, caminho, "POST", { message: RESPOSTA_PUBLICA });
  }
}

const CHAVE_BUSCA = "meta:busca";
const DIAS_RESPOSTA = 7;   // a Meta aceita a resposta privada até 7 dias depois do comentário
const POSTS_POR_BUSCA = 25;
const RESPOSTAS_POR_BUSCA = 6; // cada resposta usa até 4 chamadas externas (plano grátis: 50 por execução)

/**
 * A cada 5 minutos (cron do wrangler.toml): lê os comentários dos últimos posts do Instagram e responde
 * os QUERO novos. Existe porque a Meta só AVISA dos comentários (webhook) apps com Acesso Avançado; aqui
 * o robô pergunta. Uma chamada por busca. Se o webhook também avisar, a tabela respostas evita repetir.
 * Guarda no KV só números ("meta:busca"), para o workflow de diagnóstico.
 */
export async function buscarComentarios(env, agora = Date.now()) {
  if (!env.META_TOKEN || !env.DB || env.META_BUSCA === "nao") return null;
  const salvo = JSON.parse((await env.MIDIA?.get(CHAVE_BUSCA)) || "{}");
  let ig = salvo.ig;
  if (!ig) ig = (await graph(env, "me?fields=instagram_business_account"))?.instagram_business_account?.id;
  const dados = ig && await graph(env,
    `${ig}/media?fields=id,comments_count,comments.limit(50){id,text,timestamp,from}&limit=${POSTS_POR_BUSCA}`);
  const r = { ig, ok: Boolean(dados), posts: 0, contados: 0, visiveis: 0, quero: 0 };
  let respondidos = 0;
  for (const m of dados?.data || []) {
    r.posts++;
    r.contados += m.comments_count || 0;
    for (const c of m.comments?.data || []) {
      r.visiveis++;
      if (!QUERO.test(c.text || "") || agora - Date.parse(c.timestamp) > DIAS_RESPOSTA * 24 * 3600 * 1000) continue;
      r.quero++;
      if (respondidos >= RESPOSTAS_POR_BUSCA) continue; // o resto sai na próxima busca
      const ja = await env.DB.prepare("SELECT 1 AS x FROM respostas WHERE id = ?").bind(`c:${c.id}`).first();
      if (ja) continue;
      respondidos++;
      await responderComentario(env, "instagram", ig, c.id, c.from?.id, c.text, m.id);
    }
  }
  // grava quando algum número muda ou de hora em hora (o KV grátis tem 1.000 gravações por dia)
  const mudou = Object.keys(r).some((k) => r[k] !== salvo[k]);
  if (env.MIDIA && (mudou || agora - (salvo.quando || 0) > 3600 * 1000)) {
    await env.MIDIA.put(CHAVE_BUSCA, JSON.stringify({ ...r, quando: agora }));
  }
  return { ...r, respondidos };
}

async function responderMensagem(env, contaId, ev) {
  const texto = ev.message?.text || "";
  if (ev.message?.is_echo || !ev.sender?.id || String(ev.sender.id) === String(contaId)) return;
  const achado = NUMERO_POST.exec(texto);
  if (!achado) return;
  const post = await postPorNumero(env, achado[1]);
  if (!post) return;
  if (!(await primeiraVez(env, `m:${ev.message.mid || `${ev.sender.id}:${ev.timestamp}`}`, post.numero))) return;
  await graph(env, `${contaId}/messages`, "POST", {
    recipient: { id: ev.sender.id }, messaging_type: "RESPONSE", message: { text: textoLinks(post, env.ENDERECO) },
  });
}

const RETENCAO_MS = 90 * 24 * 3600 * 1000; // política de privacidade (/privacidade): até 90 dias

export async function tratarMeta(dados, env) {
  await env.DB.prepare("DELETE FROM respostas WHERE criado < ?").bind(Date.now() - RETENCAO_MS).run();
  const rede = dados?.object === "instagram" ? "instagram" : dados?.object === "page" ? "facebook" : null;
  if (!rede) return;
  for (const entrada of dados.entry || []) {
    const conta = entrada.id;
    for (const mudanca of entrada.changes || []) {
      const v = mudanca.value || {};
      if (rede === "instagram" && mudanca.field === "comments") {
        await responderComentario(env, rede, conta, v.id, v.from?.id, v.text, v.media?.id);
      } else if (rede === "facebook" && mudanca.field === "feed" && v.item === "comment" && v.verb === "add") {
        await responderComentario(env, rede, conta, v.comment_id, v.from?.id, v.message, v.post_id);
      }
    }
    for (const ev of entrada.messaging || []) await responderMensagem(env, conta, ev);
  }
}
