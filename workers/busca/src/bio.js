// Página "link na bio": as ofertas recentes dos canais, para quem chega pelo TikTok, Instagram,
// YouTube ou X ("link na bio"). Ideia do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT).
//
//   POST /bio {canal, nome_canal, link_canal, ofertas: [...]}  (X-Fafito-Secret) → guarda no KV
//   GET  /bio[?canal=pet][&o=tiktok]                             → página HTML (o = de onde a pessoa veio)
//
// Cada canal grava UMA chave (bio:<canal>) a cada execução: sem disputa entre canais que rodam
// juntos e poucas gravações no KV grátis (1.000/dia). Os links já vêm prontos do Python, com o
// sub-ID da bio (bio-<canal>) quando a loja aceita. A Amazon vai direto, nunca por redirecionador.

export const HORAS_BIO = 48; // oferta mais velha que isso sai da página (o preço pode ter mudado)
import { MASCOTE_WEBP } from "./mascote.js";
import { lerOrigem, ORIGENS } from "./entradas.js";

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

const consulta = (campos) => {
  const q = Object.entries(campos).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&amp;");
  return q ? "?" + q : "";
};

const DESCONTO_MAX_CREDIVEL = 60; // acima disso o "de" é inflado: não mostra (mesma regra dos vídeos)
const HORAS_NOVO = 6;

export function paginaBio(canais, filtro = "", agora = Date.now(), origem = "") {
  const o = ORIGENS.includes(origem) ? origem : ""; // segue nos filtros e no botão do canal
  const todas = juntar(canais, agora);
  const ofertas = filtro ? todas.filter((o) => o.canal === filtro) : todas;
  const comOferta = canais.filter((c) => todas.some((o) => o.canal === c.canal));
  const chip = (rotulo, valor) =>
    `<a class="chip${filtro === valor ? " ativo" : ""}" href="/bio${consulta({ canal: valor, o })}">${esc(rotulo)}</a>`;
  const cards = ofertas
    .map((o) => {
      const pct = o.original > o.preco ? Math.round((1 - o.preco / o.original) * 100) : 0;
      const desc = pct >= 5 && pct <= DESCONTO_MAX_CREDIVEL ? pct : 0;
      const novo = agora - Date.parse(o.postado_em) < HORAS_NOVO * 3600 * 1000;
      return `<a class="card" href="${esc(o.link)}" rel="nofollow sponsored noopener" target="_blank">
  <div class="foto">${o.imagem ? `<img src="${esc(o.imagem)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span>🛒</span>`}
    ${desc ? `<b class="selo">-${desc}%</b>` : ""}${novo ? `<b class="novo">NOVO</b>` : ""}</div>
  <div class="info">
    <span class="meta">${esc([o.loja, o.nome_canal].filter(Boolean).join(" · "))}</span>
    <span class="nome">${esc(o.nome)}</span>
    <span class="de">${desc ? reais(o.original) : "&nbsp;"}</span>
    <span class="preco">${reais(o.preco)}</span>
    <span class="botao">Ver oferta →</span>
  </div>
</a>`;
    })
    .join("\n");
  const entrar = `<a class="entrar" href="/canal${consulta({ o })}">Receber as ofertas no Telegram</a>`;
  return `<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#1D3FBF">
<title>Achados do Fafito · ofertas de hoje</title>
<meta name="description" content="Os achados mais recentes do Fafito Ofertas, com o link direto da loja.">
<link rel="icon" href="/bio/fafito.webp">
<style>
:root{color-scheme:light;--azul:#1D3FBF;--noite:#0B1640;--laranja:#F97316;--amarelo:#FACC15;--creme:#FFF4E0;--vermelho:#DC2626;--texto:#0B1640;--apagado:#6b7280}
*{box-sizing:border-box}html{background:var(--creme)}
body{margin:0;font:15px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--texto)}
header{background:radial-gradient(120% 140% at 0% 0%,#2f56e0 0%,var(--azul) 45%,var(--noite) 100%);color:#fff;padding:22px 16px 26px;border-radius:0 0 28px 28px}
.topo{max-width:760px;margin:0 auto;display:flex;align-items:center;gap:14px}
.topo img{width:92px;height:auto;flex:none;filter:drop-shadow(0 6px 10px rgba(0,0,0,.35))}
h1{margin:0;font-size:1.75rem;line-height:1.05;font-weight:900;letter-spacing:-.02em;text-transform:uppercase}
h1 em{font-style:normal;background:var(--amarelo);color:var(--noite);padding:0 8px;border-radius:8px;display:inline-block;transform:rotate(-2deg)}
.arroba{margin:6px 0 0;font-weight:700;opacity:.9}
.conta{display:inline-block;margin-top:10px;background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.25);padding:4px 12px;border-radius:99px;font-size:.85rem;font-weight:600}
main{max-width:760px;margin:0 auto;padding:0 12px 40px}
.chips{position:sticky;top:0;z-index:2;display:flex;gap:8px;overflow-x:auto;padding:14px 2px;background:var(--creme);scrollbar-width:none}
.chips::-webkit-scrollbar{display:none}
.chip{flex:none;padding:8px 16px;border-radius:99px;background:#fff;color:var(--noite);text-decoration:none;font-weight:700;font-size:.9rem;box-shadow:0 1px 3px rgba(11,22,64,.12)}
.chip.ativo{background:var(--laranja);color:#fff}
.grade{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
@media (min-width:640px){.grade{grid-template-columns:repeat(3,minmax(0,1fr))}}
.card{display:flex;flex-direction:column;background:#fff;border-radius:18px;overflow:hidden;color:inherit;text-decoration:none;box-shadow:0 2px 10px rgba(11,22,64,.10);transition:transform .15s}
.card:active{transform:scale(.98)}
.foto{position:relative;aspect-ratio:1;background:#fff;display:grid;place-items:center;font-size:2.4rem}
.foto img{width:100%;height:100%;object-fit:contain;padding:8px}
.selo{position:absolute;top:8px;left:8px;background:var(--vermelho);color:#fff;font-size:.85rem;padding:3px 8px;border-radius:99px;font-weight:900}
.novo{position:absolute;top:8px;right:8px;background:var(--amarelo);color:var(--noite);font-size:.7rem;padding:3px 7px;border-radius:99px;font-weight:900;letter-spacing:.04em}
.info{display:flex;flex-direction:column;padding:8px 10px 10px;flex:1}
.meta{color:var(--azul);font-size:.72rem;font-weight:800;text-transform:uppercase;letter-spacing:.03em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nome{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-weight:600;font-size:.92rem;margin-top:3px;min-height:2.5em}
.de{color:var(--apagado);text-decoration:line-through;font-size:.8rem;margin-top:6px}
.preco{font-size:1.3rem;font-weight:900;color:var(--noite);letter-spacing:-.01em}
.botao{margin-top:8px;background:var(--laranja);color:#fff;text-align:center;font-weight:800;border-radius:12px;padding:9px 6px;font-size:.9rem}
.vazio{text-align:center;color:var(--apagado);padding:40px 0}
footer{margin-top:28px;text-align:center;color:var(--apagado);font-size:.8rem}
.convite{max-width:760px;margin:18px auto 0;text-align:center}
.convite p{margin:0 0 10px;font-size:1.05rem;font-weight:800;line-height:1.25}
.convite small{display:block;margin-top:8px;font-size:.85rem;opacity:.9}
.entrar{display:block;background:var(--amarelo);color:var(--noite);text-decoration:none;font-weight:900;font-size:1.1rem;padding:15px 12px;border-radius:14px}
.entrar:active{transform:scale(.98)}
footer .convite{margin:0 auto 18px;color:var(--noite)}
</style></head><body>
<header><div class="topo">
<img src="/bio/fafito.webp" alt="Fafito" width="92" height="106">
<div><h1>Achados do <em>Fafito</em></h1>
<p class="arroba">@fafitoofertas</p>
<span class="conta">🔥 ${todas.length} achado${todas.length === 1 ? "" : "s"} nas últimas ${HORAS_BIO} h</span></div>
</div>
<div class="convite"><p>As melhores ofertas de tudo num canal só</p>${entrar}<small>Grátis, saia quando quiser</small></div>
</header>
<main>
<nav class="chips">${chip("Todas", "")}${comOferta.map((c) => chip(c.nome_canal, c.canal)).join("")}</nav>
${cards ? `<section class="grade">${cards}</section>` : `<p class="vazio">Nenhum achado nas últimas horas. Volte daqui a pouco!</p>`}
<footer>
<div class="convite"><p>Ofertas o dia todo no Telegram</p>${entrar}</div>
<p>Preços e estoque podem mudar a qualquer momento: confira na loja antes de comprar.</p>
<p>#publi · links de afiliado: você paga o mesmo e o Fafito ganha uma comissão 🧡</p>
</footer></main></body></html>`;
}

/** GET /bio/fafito.webp: o mascote da página (embutido no Worker, sem KV). */
export function mascote() {
  const bytes = Uint8Array.from(atob(MASCOTE_WEBP), (c) => c.charCodeAt(0));
  return new Response(bytes, { headers: { "Content-Type": "image/webp", "Cache-Control": "public, max-age=604800" } });
}

export async function mostrarBio(env, url) {
  if (!env.MIDIA) return new Response("sem KV", { status: 503 });
  const chaves = (await env.MIDIA.list({ prefix: "bio:" })).keys || [];
  const canais = (await Promise.all(chaves.map((k) => env.MIDIA.get(k.name, { type: "json" })))).filter(Boolean);
  const filtro = CANAL_VALIDO.test(url.searchParams.get("canal") || "") ? url.searchParams.get("canal") : "";
  return new Response(paginaBio(canais, filtro, Date.now(), lerOrigem(url.searchParams.get("o"))), {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "public, max-age=300",
      "Content-Security-Policy": "default-src 'none'; img-src 'self' https:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'",
      "Referrer-Policy": "no-referrer-when-downgrade",
      "X-Content-Type-Options": "nosniff",
    },
  });
}
