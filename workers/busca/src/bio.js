// Página "link na bio": as ofertas recentes dos canais, para quem chega pelo TikTok, Instagram,
// YouTube ou X ("link na bio"). Ideia do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT).
//
//   POST /bio {canal, nome_canal, link_canal, ofertas: [...]}  (X-Fafito-Secret) → guarda no KV
//   GET  /bio[?canal=pet]                                        → página HTML
//
// Cada canal grava UMA chave (bio:<canal>) a cada execução: sem disputa entre canais que rodam
// juntos e poucas gravações no KV grátis (1.000/dia). Os links já vêm prontos do Python, com o
// sub-ID da bio (bio-<canal>) quando a loja aceita. A Amazon vai direto, nunca por redirecionador.

export const HORAS_BIO = 48; // oferta mais velha que isso sai da página (o preço pode ter mudado)
const DIAS_CHAVE = 3;
const MAX_POR_CANAL = 12;
const CANAL_VALIDO = /^[a-z0-9]{1,20}$/;

const esc = (t) =>
  String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const https = (u) => (/^https:\/\/[^\s"'<>]{4,2000}$/.test(String(u || "")) ? String(u) : "");
const reais = (v) => "R$ " + Number(v).toFixed(2).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, ".");

/** Confere e limpa o que o Python mandou. null se não der para usar. */
export function limparEntrada(corpo) {
  const canal = String(corpo?.canal || "");
  if (!CANAL_VALIDO.test(canal) || !Array.isArray(corpo?.ofertas)) return null;
  const ofertas = corpo.ofertas
    .map((o) => ({
      id: String(o?.id || "").slice(0, 60),
      nome: String(o?.nome || "").slice(0, 140),
      preco: Number(o?.preco) || 0,
      original: Number(o?.original) || 0,
      link: https(o?.link),
      imagem: https(o?.imagem),
      loja: String(o?.loja || "").slice(0, 40),
      postado_em: String(o?.postado_em || ""),
    }))
    .filter((o) => o.id && o.nome && o.link && o.preco > 0 && !Number.isNaN(Date.parse(o.postado_em)))
    .slice(0, MAX_POR_CANAL);
  return {
    canal,
    nome_canal: String(corpo.nome_canal || canal).slice(0, 40),
    link_canal: /^https:\/\/t\.me\/[A-Za-z0-9_+/-]{2,80}$/.test(String(corpo.link_canal || "")) ? corpo.link_canal : "",
    ofertas,
  };
}

export async function guardarBio(request, env) {
  if (!env.MIDIA) return new Response("sem KV", { status: 503 });
  if (!env.WEBHOOK_SECRET || request.headers.get("X-Fafito-Secret") !== env.WEBHOOK_SECRET) {
    return new Response("forbidden", { status: 403 });
  }
  const dados = limparEntrada(await request.json().catch(() => null));
  if (!dados) return new Response("dados inválidos", { status: 400 });
  await env.MIDIA.put("bio:" + dados.canal, JSON.stringify(dados), { expirationTtl: DIAS_CHAVE * 24 * 3600 });
  return Response.json({ ok: true, ofertas: dados.ofertas.length, url: new URL(request.url).origin + "/bio" });
}

/** Ofertas de todos os canais, mais novas primeiro, só as das últimas HORAS_BIO horas. */
export function juntar(canais, agora = Date.now()) {
  const limite = agora - HORAS_BIO * 3600 * 1000;
  const vistos = new Set();
  const lista = [];
  for (const c of canais) {
    for (const o of c.ofertas || []) {
      if (vistos.has(o.id) || Date.parse(o.postado_em) < limite) continue;
      vistos.add(o.id);
      lista.push({ ...o, canal: c.canal, nome_canal: c.nome_canal });
    }
  }
  return lista.sort((a, b) => Date.parse(b.postado_em) - Date.parse(a.postado_em));
}

export function paginaBio(canais, filtro = "", agora = Date.now()) {
  const todas = juntar(canais, agora);
  const ofertas = filtro ? todas.filter((o) => o.canal === filtro) : todas;
  const comOferta = canais.filter((c) => todas.some((o) => o.canal === c.canal));
  const chip = (rotulo, valor) =>
    `<a class="chip${filtro === valor ? " ativo" : ""}" href="/bio${valor ? "?canal=" + esc(valor) : ""}">${esc(rotulo)}</a>`;
  const cards = ofertas
    .map((o) => {
      const desc = o.original > o.preco ? Math.round((1 - o.preco / o.original) * 100) : 0;
      return `<a class="card" href="${esc(o.link)}" rel="nofollow sponsored noopener" target="_blank">
  ${o.imagem ? `<img src="${esc(o.imagem)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<div class="semfoto">🛒</div>`}
  <div class="info">
    <span class="nome">${esc(o.nome)}</span>
    ${desc ? `<span class="de">${reais(o.original)}</span>` : ""}
    <span class="preco">${reais(o.preco)}${desc ? ` <b>-${desc}%</b>` : ""}</span>
    <span class="meta">${esc([o.loja, o.nome_canal].filter(Boolean).join(" · "))}</span>
  </div>
</a>`;
    })
    .join("\n");
  const telegram = comOferta
    .filter((c) => c.link_canal)
    .map((c) => `<a href="${esc(c.link_canal)}" rel="noopener" target="_blank">${esc(c.nome_canal)}</a>`)
    .join(" · ");
  return `<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fafito Ofertas · achados de hoje</title>
<meta name="description" content="As ofertas mais recentes dos canais do Fafito.">
<style>
:root{color-scheme:light dark;--fundo:#fff7ed;--card:#fff;--texto:#1c1917;--apagado:#78716c;--cor:#c2410c}
@media (prefers-color-scheme:dark){:root{--fundo:#1c1917;--card:#292524;--texto:#fafaf9;--apagado:#a8a29e;--cor:#fb923c}}
*{box-sizing:border-box}body{margin:0;font:16px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--fundo);color:var(--texto)}
main{max-width:560px;margin:0 auto;padding:20px 14px 40px}h1{font-size:1.5rem;margin:.2em 0}p{margin:.3em 0;color:var(--apagado)}
.chips{display:flex;gap:8px;overflow-x:auto;padding:12px 0}.chip{flex:none;padding:6px 14px;border-radius:99px;background:var(--card);color:var(--texto);text-decoration:none;font-size:.9rem}
.chip.ativo{background:var(--cor);color:#fff}
.card{display:flex;gap:12px;background:var(--card);border-radius:14px;padding:10px;margin:10px 0;color:inherit;text-decoration:none}
.card img,.semfoto{width:96px;height:96px;flex:none;border-radius:10px;object-fit:contain;background:#fff;display:grid;place-items:center;font-size:2rem}
.info{display:flex;flex-direction:column;min-width:0}.nome{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-weight:600}
.de{color:var(--apagado);text-decoration:line-through;font-size:.85rem;margin-top:4px}.preco{font-size:1.25rem;font-weight:800;color:var(--cor)}
.preco b{font-size:.85rem;background:var(--cor);color:#fff;border-radius:6px;padding:1px 6px;vertical-align:middle}
.meta{color:var(--apagado);font-size:.8rem;margin-top:auto}footer{color:var(--apagado);font-size:.8rem;margin-top:24px}footer a{color:var(--cor)}
</style></head><body><main>
<h1>🔥 Achados do Fafito</h1>
<p>As ofertas que saíram nos canais nas últimas ${HORAS_BIO} horas. Toque para ir à loja.</p>
<nav class="chips">${chip("Todas", "")}${comOferta.map((c) => chip(c.nome_canal, c.canal)).join("")}</nav>
${cards || "<p>Nenhuma oferta nas últimas horas. Volte daqui a pouco!</p>"}
<footer>
${telegram ? `<p>Ofertas todo dia no Telegram: ${telegram}</p>` : ""}
<p>Preços e estoque podem mudar a qualquer momento: confira na loja antes de comprar. Os links são de afiliado: você paga o mesmo e o Fafito recebe uma comissão.</p>
</footer></main></body></html>`;
}

export async function mostrarBio(env, url) {
  if (!env.MIDIA) return new Response("sem KV", { status: 503 });
  const chaves = (await env.MIDIA.list({ prefix: "bio:" })).keys || [];
  const canais = (await Promise.all(chaves.map((k) => env.MIDIA.get(k.name, { type: "json" })))).filter(Boolean);
  const filtro = CANAL_VALIDO.test(url.searchParams.get("canal") || "") ? url.searchParams.get("canal") : "";
  return new Response(paginaBio(canais, filtro), {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "public, max-age=300",
      "Content-Security-Policy": "default-src 'none'; img-src https:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'",
      "Referrer-Policy": "no-referrer-when-downgrade",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
