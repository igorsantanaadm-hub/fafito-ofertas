// Página "link na bio": as ofertas recentes dos canais, para quem chega pelo TikTok, Instagram,
// YouTube ou X ("link na bio"). Ideia do pega-oferta (github.com/matheusmongarde/pega-oferta, MIT).
//
//   POST /bio {canal, nome_canal, link_canal, ofertas: [...]}  (X-Fafito-Secret) → guarda no KV
//   GET  /bio[?canal=pet][&ate=50][&loja=Amazon][&o=tiktok]       → ofertas (o = de onde a pessoa veio)
//   GET  /bio?q=air fryer[&lojas=1]                               → busca no que já postamos (7 dias) e nas lojas
//   GET  /bio?q=https://...                                       → o mesmo anúncio com o link do Fafito (colar.js)
//   GET  /bio?post=31                                             → links do POST 31 do Instagram
//
// Sem JavaScript: tudo é link e formulário, resolvido aqui.
//
// Cada canal grava UMA chave (bio:<canal>) a cada execução: sem disputa entre canais que rodam
// juntos e poucas gravações no KV grátis (1.000/dia). Os links já vêm prontos do Python, com o
// sub-ID da bio (bio-<canal>) quando a loja aceita. A Amazon vai direto, nunca por redirecionador.

export const HORAS_BIO = 48; // oferta mais velha que isso sai da página (o preço pode ter mudado)
import { MASCOTE_WEBP } from "./mascote.js";
import { lerOrigem, ORIGENS, humano } from "./entradas.js";
import { obterOfertas, paginaComLinks } from "./busca.js";
import { combina, normalizar, palavras, palavrasDaBusca, termoParaStart } from "./texto.js";
import { acharLink, converterLink } from "./colar.js";
import { anotarPrecos, historicoDe } from "./precos.js";
import { seguivel } from "./monitor.js";
import { podeUsar } from "./limite.js";

const DIAS_CHAVE = 3;
const MAX_POR_CANAL = 12;
const MAX_RECEBIDAS = 80;  // por canal, para a busca
const DIAS_BUSCA = 7;
const BOT = "https://t.me/fafitobuscabot?start=";
const HORA = 3600 * 1000;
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
      menor_dias: Math.max(0, Math.min(365, Math.floor(Number(o?.menor_dias) || 0))),
      precos: Array.isArray(o?.precos) ? o.precos.slice(-30) : [],
    }))
    .filter((o) => o.id && o.nome && o.link && o.preco > 0 && !Number.isNaN(Date.parse(o.postado_em)))
    .slice(0, MAX_RECEBIDAS);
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
  const todas = dados.ofertas.map(({ precos, ...o }) => o);
  if (env.DB) await guardarBusca(env, dados.canal, todas, dados.ofertas).catch((e) => console.log("[Bio] busca:", e?.message || e));
  const novas = todas.filter((o) => Date.parse(o.postado_em) >= Date.now() - HORAS_BIO * HORA);
  dados.ofertas = novas.slice(0, MAX_POR_CANAL);
  await env.MIDIA.put("bio:" + dados.canal, JSON.stringify(dados), { expirationTtl: DIAS_CHAVE * 24 * 3600 });
  return Response.json({ ok: true, ofertas: dados.ofertas.length, url: new URL(request.url).origin + "/bio" });
}

/** Guarda as ofertas dos últimos 7 dias (busca) e as leituras de preço. Só grava o que é novo ou mudou. */
async function guardarBusca(env, canal, ofertas, comPrecos) {
  await env.DB.prepare(
    "INSERT INTO ofertas (id, canal, busca, dados, postado) SELECT json_extract(value,'$[0]'), ?, json_extract(value,'$[1]'), " +
    "json_extract(value,'$[2]'), json_extract(value,'$[3]') FROM json_each(?) WHERE true ON CONFLICT (id) DO UPDATE SET " +
    "canal = excluded.canal, busca = excluded.busca, dados = excluded.dados, postado = excluded.postado WHERE excluded.postado > ofertas.postado",
  ).bind(canal, JSON.stringify(ofertas.map((o) => [o.id, palavras(o.nome).join(" "), JSON.stringify(o), Date.parse(o.postado_em)]))).run();
  await env.DB.prepare("DELETE FROM ofertas WHERE postado < ?").bind(Date.now() - DIAS_BUSCA * 24 * HORA).run();
  await anotarPrecos(env, comPrecos.flatMap((o) => o.precos.filter(Array.isArray).map(([d, c]) => [o.id, String(d), Number(c)])));
}

/** Busca no que já postamos: todas as palavras no nome, da mais nova para a mais velha. */
export async function buscarPostadas(env, termo, agora = Date.now()) {
  const buscadas = palavrasDaBusca(termo);
  if (!env.DB || !buscadas.length) return [];
  // o banco filtra pelo começo da palavra mais longa (cobre o plural); combina() confere o resto
  const maior = [...buscadas].sort((a, b) => b.length - a.length)[0];
  const raiz = maior.length > 5 ? maior.slice(0, -3) : maior.length > 3 ? maior.slice(0, -1) : maior;
  const { results } = await env.DB.prepare(
    "SELECT dados FROM ofertas WHERE postado >= ? AND busca LIKE ? ORDER BY postado DESC LIMIT 150",
  ).bind(agora - DIAS_BUSCA * 24 * HORA, `%${raiz}%`).all();
  return results.map((x) => JSON.parse(x.dados)).filter((o) => combina(o.nome, buscadas)).slice(0, 24);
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
const FAIXAS = [50, 100];          // filtros "Até R$"
const MELHORES = 4;
const LOJAS_NO_FILTRO = 6;

const descontoDe = (o) => {
  const pct = o.original > o.preco ? Math.round((1 - o.preco / o.original) * 100) : 0;
  return pct >= 5 && pct <= DESCONTO_MAX_CREDIVEL ? pct : 0;
};
const dia = (iso) => new Date(Date.parse(iso) - 3 * HORA).toISOString().slice(5, 10).split("-").reverse().join("/");

/** As melhores das últimas 24 h: desconto crível, menor preço já visto e foto. Uma por canal. */
export function melhores(lista, agora = Date.now()) {
  const nota = (o) => descontoDe(o) + (o.menor_dias ? 25 : 0);
  const canais = new Set();
  return lista
    .filter((o) => o.imagem && nota(o) >= 20 && agora - Date.parse(o.postado_em) < 24 * HORA)
    .sort((a, b) => nota(b) - nota(a))
    .filter((o) => !canais.has(o.canal) && canais.add(o.canal))
    .slice(0, MELHORES);
}

/** Card de oferta. data = mostra o dia do preço (resultados de busca). */
function card(o, agora, { data = false } = {}) {
  const desc = descontoDe(o);
  const novo = o.postado_em && agora - Date.parse(o.postado_em) < HORAS_NOVO * HORA;
  const velha = data && o.postado_em && !novo;
  return `<article class="card"><a class="oferta" href="${esc(o.link)}" rel="nofollow sponsored noopener" target="_blank">
  <div class="foto">${https(o.imagem) ? `<img src="${esc(o.imagem)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span>🛒</span>`}
    ${desc ? `<b class="selo">-${desc}%</b>` : ""}${novo ? `<b class="novo">NOVO</b>` : ""}</div>
  <div class="info">
    <span class="meta">${esc([o.loja, o.nome_canal].filter(Boolean).join(" · "))}</span>
    <span class="nome">${esc(o.nome)}</span>
    ${o.preco > 0 ? `<span class="de">${desc ? reais(o.original) : "&nbsp;"}</span>
    <span class="preco">${reais(o.preco)}</span>` : ""}
    ${o.menor_dias ? `<span class="menor">📉 Menor preço em ${o.menor_dias} dias</span>` : ""}
    ${velha ? `<span class="data">preço de ${dia(o.postado_em)}</span>` : ""}
    <span class="botao">Ver oferta →</span>
  </div></a>${seguivel(o.id) ? `<a class="avise" href="${BOT}p_${esc(o.id)}" rel="noopener" target="_blank">🔔 Avise se baixar</a>` : ""}
</article>`;
}

const grade = (lista, agora, op) => `<section class="grade">${lista.map((o) => card(o, agora, op)).join("\n")}</section>`;

const ESTILO = `:root{color-scheme:light;--azul:#1D3FBF;--noite:#0B1640;--laranja:#F97316;--amarelo:#FACC15;--creme:#FFF4E0;--vermelho:#DC2626;--texto:#0B1640;--apagado:#5b6270}
*{box-sizing:border-box}html{background:var(--creme)}
body{margin:0;padding-bottom:calc(84px + env(safe-area-inset-bottom));font:15px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--texto)}
a:focus-visible,input:focus-visible,button:focus-visible{outline:3px solid var(--laranja);outline-offset:2px}
header{background:radial-gradient(120% 140% at 0% 0%,#2f56e0 0%,var(--azul) 45%,var(--noite) 100%);color:#fff;padding:12px 14px 16px;border-radius:0 0 22px 22px}
.dentro{max-width:760px;margin:0 auto}
.topo{display:flex;align-items:center;gap:10px;color:#fff;text-decoration:none}
.topo img{width:46px;height:auto;flex:none}
h1{margin:0;font-size:1.25rem;line-height:1.1;font-weight:900;letter-spacing:-.01em}
h1 em{font-style:normal;background:var(--amarelo);color:var(--noite);padding:0 6px;border-radius:6px}
.conta{font-size:.8rem;opacity:.9}
form{display:flex;gap:8px;margin:12px 0 0}
input{min-width:0;flex:1;border:0;border-radius:12px;padding:13px 14px;font:inherit;font-size:16px;color:var(--noite);background:#fff}
button{border:0;border-radius:12px;padding:0 18px;min-height:46px;font:inherit;font-weight:900;background:var(--laranja);color:#fff;cursor:pointer}
.dica{margin:8px 2px 0;font-size:.82rem;opacity:.92}
.numero{align-items:center;font-size:.86rem;font-weight:700;margin-top:10px}
.numero input{flex:none;width:92px;padding:8px 10px}
.numero button{min-height:38px;background:rgba(255,255,255,.18);padding:0 14px}
main{max-width:760px;margin:0 auto;padding:0 12px 24px}
h2{font-size:1.1rem;font-weight:900;margin:20px 2px 10px}
.chips{display:flex;gap:8px;overflow-x:auto;padding:4px 2px 8px;scrollbar-width:none}
.chips::-webkit-scrollbar{display:none}
.canais{position:sticky;top:0;z-index:2;background:var(--creme);padding-top:12px}
.chip{flex:none;padding:8px 14px;border-radius:99px;background:#fff;color:var(--noite);text-decoration:none;font-weight:700;font-size:.88rem;box-shadow:0 1px 3px rgba(11,22,64,.12)}
.chip.ativo{background:var(--laranja);color:#fff}
.filtros{display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:2px 2px 10px}
.filtros b{flex:none;width:44px;font-size:.85rem}
.filtros .apagado{color:var(--apagado);opacity:.6}
.filtros .chip{padding:6px 12px;font-size:.8rem;background:transparent;box-shadow:inset 0 0 0 1.5px rgba(11,22,64,.25)}
.filtros .chip.ativo{background:var(--azul);box-shadow:none}
.grade{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
@media (min-width:640px){.grade{grid-template-columns:repeat(3,minmax(0,1fr))}}
.melhores{display:flex;gap:12px;overflow-x:auto;scroll-snap-type:x mandatory;padding:2px 2px 10px;scrollbar-width:none}
.melhores::-webkit-scrollbar{display:none}
.melhores .foto{aspect-ratio:4/3}
.melhores .card{flex:0 0 62%;max-width:240px;scroll-snap-align:start;box-shadow:0 0 0 2px var(--amarelo),0 2px 10px rgba(11,22,64,.12)}
.card{display:flex;flex-direction:column;background:#fff;border-radius:18px;overflow:hidden;box-shadow:0 2px 10px rgba(11,22,64,.10)}
.oferta{display:flex;flex-direction:column;flex:1;color:inherit;text-decoration:none}
.foto{position:relative;aspect-ratio:1;background:#fff;display:grid;place-items:center;font-size:2.4rem}
.foto img{width:100%;height:100%;object-fit:contain;padding:8px;position:absolute;inset:0}
.selo{position:absolute;top:8px;left:8px;background:var(--vermelho);color:#fff;font-size:.85rem;padding:3px 8px;border-radius:99px;font-weight:900}
.novo{position:absolute;top:8px;right:8px;background:var(--amarelo);color:var(--noite);font-size:.7rem;padding:3px 7px;border-radius:99px;font-weight:900;letter-spacing:.04em}
.info{display:flex;flex-direction:column;padding:8px 10px 10px;flex:1}
.meta{color:var(--azul);font-size:.72rem;font-weight:800;text-transform:uppercase;letter-spacing:.03em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nome{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-weight:600;font-size:.92rem;margin-top:3px;min-height:2.5em}
.de{color:var(--apagado);text-decoration:line-through;font-size:.8rem;margin-top:6px}
.preco{font-size:1.3rem;font-weight:900;letter-spacing:-.01em}
.menor{color:#15803D;font-size:.78rem;font-weight:800}
.data{color:var(--apagado);font-size:.76rem}
.botao{margin-top:auto;background:var(--laranja);color:#fff;text-align:center;font-weight:800;border-radius:12px;padding:9px 6px;font-size:.9rem}
.info .preco,.info .menor,.info .data{margin-bottom:6px}.info .menor,.info .data{margin-top:-4px}
.avise{display:block;text-align:center;padding:0 6px 11px;color:var(--azul);font-weight:700;font-size:.82rem;text-decoration:none}
.aviso{background:#fff;border-radius:16px;padding:16px;margin:14px 0;box-shadow:0 2px 10px rgba(11,22,64,.08)}
.aviso p{margin:0 0 10px}.aviso p:last-child{margin:0}
.acao{display:inline-block;background:var(--azul);color:#fff;text-decoration:none;font-weight:800;border-radius:12px;padding:11px 16px;margin:4px 6px 4px 0}
.acao.compra{background:var(--laranja)}
.achado{display:grid;grid-template-columns:110px 1fr;gap:14px;align-items:start}
.achado img{width:110px;height:110px;object-fit:contain}
.achado.sem{grid-template-columns:1fr}
.copia{display:block;user-select:all;-webkit-user-select:all;overflow-wrap:anywhere;background:var(--creme);border-radius:10px;padding:10px;font-size:.85rem;margin:4px 0 10px}
.vazio{text-align:center;color:var(--apagado);padding:34px 0}
footer{margin-top:24px;text-align:center;color:var(--apagado);font-size:.8rem}
footer a{color:inherit}
.fixo{position:fixed;left:0;right:0;bottom:0;z-index:3;padding:10px 12px calc(10px + env(safe-area-inset-bottom));background:linear-gradient(to top,var(--creme) 70%,rgba(255,244,224,0))}
.entrar{display:block;max-width:736px;margin:0 auto;text-align:center;background:var(--amarelo);color:var(--noite);text-decoration:none;font-weight:900;font-size:1.05rem;padding:14px 12px;border-radius:14px;box-shadow:0 4px 14px rgba(11,22,64,.25)}`;

/** Moldura comum: cabeçalho com a busca, conteúdo e o botão do Telegram fixo embaixo. */
function moldura({ corpo, origem = "", termo = "", post = "", conta = "", titulo = "Achados do Fafito · ofertas de hoje", indexar = false }) {
  const o = ORIGENS.includes(origem) ? origem : "";
  const manter = o ? `<input type="hidden" name="o" value="${o}">` : "";
  return `<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#1D3FBF">${indexar ? "" : `<meta name="robots" content="noindex">`}
<title>${esc(titulo)}</title>
<meta name="description" content="Os achados mais recentes do Fafito Ofertas, com o link direto da loja.">
<link rel="icon" href="/bio/fafito.webp">
<style>
${ESTILO}
</style></head><body>
<header><div class="dentro">
<a class="topo" href="/bio${consulta({ o })}"><img src="/bio/fafito.webp" alt="" width="46" height="53">
<div><h1>Achados do <em>Fafito</em></h1><span class="conta">@fafitoofertas${conta ? " · " + conta : ""}</span></div></a>
<form action="/bio" method="get" role="search">${manter}
<input type="search" name="q" value="${esc(termo)}" maxlength="1500" required placeholder="Busque ou cole um link" aria-label="Buscar um produto ou colar o link de um anúncio">
<button>Buscar</button></form>
<p class="dica">Colou um link? Eu procuro se tem mais barato.</p>
<form class="numero" action="/bio" method="get">${manter}<label for="post">Veio do Instagram? Nº do POST</label>
<input id="post" name="post" inputmode="numeric" pattern="[0-9]{1,7}" maxlength="7" required value="${esc(post)}" placeholder="31"><button>Ir</button></form>
</div></header>
<main>
${corpo}
<footer>
<p>Preços e estoque podem mudar a qualquer momento: confira na loja antes de comprar.</p>
<p>#publi · links de afiliado: você paga o mesmo e o Fafito ganha uma comissão 🧡</p>
<p><a href="/privacidade">Privacidade</a></p>
</footer></main>
<div class="fixo"><a class="entrar" href="/canal${consulta({ o })}">Receber as ofertas no Telegram</a></div>
</body></html>`;
}

export function paginaBio(canais, filtro = "", agora = Date.now(), origem = "", { ate = 0, loja = "" } = {}) {
  const o = ORIGENS.includes(origem) ? origem : ""; // segue nos filtros e no botão do canal
  const todas = juntar(canais, agora);
  const doCanal = filtro ? todas.filter((x) => x.canal === filtro) : todas;
  const ofertas = doCanal.filter((x) => (!ate || x.preco <= ate) && (!loja || x.loja === loja));
  const comOferta = canais.filter((c) => todas.some((x) => x.canal === c.canal));
  const link = (muda) => `/bio${consulta({ canal: filtro, ate, loja, o, ...muda })}`;
  const chip = (rotulo, ativo, muda) => `<a class="chip${ativo ? " ativo" : ""}" href="${link(muda)}">${esc(rotulo)}</a>`;

  const porLoja = new Map();
  for (const x of todas) if (x.loja) porLoja.set(x.loja, (porLoja.get(x.loja) || 0) + 1);
  const lojas = [...porLoja].sort((a, b) => b[1] - a[1]).slice(0, LOJAS_NO_FILTRO).map(([n]) => n);
  if (loja && !lojas.includes(loja) && porLoja.has(loja)) lojas.push(loja);

  // Todas as lojas ficam na lista, com quantas ofertas têm na categoria e no preço escolhidos: a que
  // não tem nenhuma aparece apagada, em vez de sumir. Tocar de novo num filtro ligado desliga.
  const quantas = (n) => doCanal.filter((x) => x.loja === n && (!ate || x.preco <= ate)).length;
  const precos = FAIXAS.map((v) => chip(`Até R$ ${v}`, ate === v, { ate: ate === v ? 0 : v })).join("");
  const chipsLoja = lojas.map((n) => (quantas(n) || loja === n
    ? chip(`${n} (${quantas(n)})`, loja === n, { loja: loja === n ? "" : n })
    : `<span class="chip apagado">${esc(n)} (0)</span>`)).join("");
  const topo = filtro || ate || loja ? [] : melhores(todas, agora);
  const resto = ofertas.filter((x) => !topo.includes(x));
  return moldura({
    origem: o, indexar: true, conta: `${todas.length} achado${todas.length === 1 ? "" : "s"} em ${HORAS_BIO} h`,
    corpo: `${topo.length ? `<h2>🏆 Melhores de hoje</h2><section class="melhores">${topo.map((x) => card(x, agora)).join("\n")}</section>` : ""}
<nav class="chips canais" aria-label="Categorias">${chip("Todas", !filtro, { canal: "" })}${comOferta.map((c) => chip(c.nome_canal, filtro === c.canal, { canal: c.canal })).join("")}</nav>
<nav class="filtros" aria-label="Filtrar por preço"><b>Preço</b>${precos}</nav>
${lojas.length ? `<nav class="filtros" aria-label="Filtrar por loja"><b>Loja</b>${chipsLoja}</nav>` : ""}
${resto.length ? grade(resto, agora) : topo.length ? "" : `<p class="vazio">Nenhum achado ${ate || loja ? "com esse filtro" : "nas últimas horas"}. ${ate || loja ? `<a href="/bio${consulta({ canal: filtro, o })}">Tirar filtros</a>` : "Volte daqui a pouco!"}</p>`}`,
  });
}

const botaoAvise = (termo) =>
  `<a class="acao" href="${BOT}${termoParaStart(termo)}" rel="noopener" target="_blank">🔔 Me avise quando aparecer</a>`;
const MUITOS = `<div class="aviso"><p>⏳ Muita gente buscando agora. Tente de novo daqui a pouco.</p></div>`;

async function resultadoBusca(env, request, termo, nasLojas, o, agora) {
  const achadas = await buscarPostadas(env, termo, agora).catch((e) => { console.log("[Bio] busca:", e?.message || e); return []; });
  let corpo = achadas.length
    ? `<h2>Já passou por aqui (últimos ${DIAS_BUSCA} dias)</h2>${grade(achadas, agora, { data: true })}` : "";
  // busca nas lojas gasta API: só a pedido, ou quando não temos nada para mostrar
  if (nasLojas || !achadas.length) {
    let lojas = [], motivo = "";
    if (!humano(request) || !(await podeUsar(request, env, agora))) motivo = MUITOS;
    else {
      try {
        const orcamento = { restante: 45 };
        const { itens } = await paginaComLinks(env, orcamento, await obterOfertas(env, orcamento, termo), 0, "bio-busca");
        lojas = itens.filter((x) => !achadas.some((a) => a.id === x.id));
      } catch (e) {
        console.log("[Bio] lojas:", e?.message || e);
        motivo = `<div class="aviso"><p>😕 As lojas não responderam agora. Tente de novo em alguns minutos.</p></div>`;
      }
    }
    corpo = (lojas.length ? `<h2>Nas lojas agora</h2>${grade(lojas, agora)}` : motivo ||
      `<div class="aviso"><p>😕 Não achei ofertas com desconto para <b>${esc(termo)}</b> nas lojas parceiras agora.</p></div>`) + corpo;
  } else {
    corpo += `<div class="aviso"><p>Não era isso?</p><a class="acao compra" href="/bio${consulta({ q: termo, lojas: 1, o })}">🔎 Procurar nas lojas agora</a></div>`;
  }
  return corpo + `<div class="aviso"><p>Quer que eu avise no Telegram quando sair oferta de <b>${esc(termo)}</b>?</p>${botaoAvise(termo)}</div>`;
}

/** Começo do nome, para procurar parecidos ("Fone JBL Tune 510BT Preto Bluetooth 40h" → "fone jbl tune"). */
const nomeCurto = (nome) => palavrasDaBusca(nome).filter((p) => p.length > 1 || /\d/.test(p)).slice(0, 3).join(" ");

async function resultadoLink(env, request, colado, o, agora) {
  if (!humano(request) || !(await podeUsar(request, env, agora))) return MUITOS;
  const orcamento = { restante: 45 };
  const { item, erro } = await converterLink(env, orcamento, colado).catch((e) => {
    console.log("[Bio] colar:", e?.message || e);
    return { erro: "Não consegui abrir esse link agora. Tente de novo em alguns minutos." };
  });
  if (!item || !https(item.link)) return `<div class="aviso"><p>😕 ${esc(erro || "Não reconheci esse link.")}</p></div>`;

  // o que já sabemos do produto pelos nossos posts (a Amazon e o Mercado Livre não informam preço)
  const linha = item.id && await env.DB.prepare("SELECT dados FROM ofertas WHERE id = ?").bind(item.id).first();
  const nosso = linha ? JSON.parse(linha.dados) : null;
  const nome = item.nome || nosso?.nome || "";
  const imagem = https(item.imagem || nosso?.imagem);
  const h = item.id ? await historicoDe(env, item.id, agora) : null;
  const linhas = [];
  if (item.preco) linhas.push(`<p><span class="preco">${reais(item.preco)}</span> <span class="data">agora, sem cupom</span></p>`);
  if (h && item.preco) {
    linhas.push(item.preco <= h.menor
      ? `<p class="menor">📉 É o menor preço que vimos em ${h.dias} dias</p>`
      : `<p>📈 Já vimos por <b>${reais(h.menor)}</b> em ${dia(h.dia + "T12:00:00Z")} (acompanho há ${h.dias} dias)</p>`);
  } else if (nosso) linhas.push(`<p>🔥 Postamos por <b>${reais(nosso.preco)}</b> em ${dia(nosso.postado_em)}</p>`);

  let corpo = `<h2>Seu link do Fafito</h2><div class="aviso achado${imagem ? "" : " sem"}">
${imagem ? `<img src="${esc(imagem)}" alt="" referrerpolicy="no-referrer">` : ""}<div>
<span class="meta">${esc(item.loja)}</span><p><b>${esc(nome || "Produto encontrado")}</b></p>${linhas.join("")}
<a class="acao compra" href="${esc(item.link)}" rel="nofollow sponsored noopener" target="_blank">Abrir na loja →</a>
${seguivel(item.id) ? `<a class="acao" href="${BOT}p_${esc(item.id)}" rel="noopener" target="_blank">🔔 Avise se baixar</a>` : ""}
<p class="data">Para mandar a alguém, copie:</p><span class="copia">${esc(item.link)}</span></div></div>`;

  const termo = nomeCurto(nome);
  if (!termo) return corpo;
  const teto = item.preco || nosso?.preco || Infinity;
  const [postadas, lojas] = await Promise.all([
    buscarPostadas(env, termo, agora).catch(() => []),
    obterOfertas(env, orcamento, termo)
      .then((l) => paginaComLinks(env, orcamento, l.filter((x) => x.preco < teto).sort((a, b) => a.preco - b.preco), 0, "bio-busca"))
      .then((r) => r.itens)
      .catch((e) => { console.log("[Bio] parecidos:", e?.message || e); return []; }),
  ]);
  const ids = new Set([item.id]);
  const parecidos = [...postadas, ...lojas]
    .filter((x) => x.preco < teto && !ids.has(x.id) && ids.add(x.id)).sort((a, b) => a.preco - b.preco).slice(0, 8);
  corpo += parecidos.length
    ? `<h2>${teto === Infinity ? "Parecidos" : "Parecidos mais baratos"}</h2><p class="data">Procurei por “${esc(termo)}”: confira modelo e tamanho.</p>${grade(parecidos, agora, { data: true })}`
    : `<div class="aviso"><p>Não achei nada parecido${teto === Infinity ? "" : " mais barato"} nas lojas parceiras agora.</p></div>`;
  return corpo + `<div class="aviso"><p>Quer que eu avise quando sair oferta de <b>${esc(termo)}</b>?</p>${botaoAvise(termo)}</div>`;
}

async function resultadoPost(env, numero, agora) {
  const p = await env.DB.prepare("SELECT numero, titulo, links FROM posts WHERE numero = ?").bind(Number(numero)).first();
  const links = (p ? JSON.parse(p.links) : []).filter((l) => https(l.link));
  if (!links.length) {
    return `<div class="aviso"><p>😕 Não achei o POST ${esc(numero)}. O número aparece na legenda do post: confira e tente de novo.</p></div>`;
  }
  return `<h2>POST ${p.numero}</h2>${p.titulo ? `<p>${esc(p.titulo)}</p>` : ""}${grade(links.map((l) => ({ nome: l.nome || "Oferta", link: l.link })), agora)}`;
}

/** GET /bio/fafito.webp: o mascote da página (embutido no Worker, sem KV). */
export function mascote() {
  const bytes = Uint8Array.from(atob(MASCOTE_WEBP), (c) => c.charCodeAt(0));
  return new Response(bytes, { headers: { "Content-Type": "image/webp", "Cache-Control": "public, max-age=604800" } });
}

const CABECALHOS = {
  "Content-Type": "text/html; charset=utf-8",
  "Content-Security-Policy": "default-src 'none'; img-src 'self' https:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'",
  // a loja vê só o endereço do site, nunca o que a pessoa buscou ou colou
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "X-Content-Type-Options": "nosniff",
};

export async function mostrarBio(env, url, request) {
  if (!env.MIDIA) return new Response("sem KV", { status: 503 });
  const agora = Date.now();
  const p = url.searchParams;
  const origem = lerOrigem(p.get("o"));
  const o = ORIGENS.includes(origem) ? origem : "";
  const q = (p.get("q") || "").replace(/\s+/g, " ").trim().slice(0, 1500);
  // "post 31" digitado na busca também vale
  const numero = /^\d{1,7}$/.exec((p.get("post") || "").trim())?.[0] || /^post\s*(?:n[ºo°.]?\s*)?#?\s*(\d{1,7})$/i.exec(q)?.[1] || "";
  if (q || numero) {
    const colado = numero ? null : acharLink(q);
    const termo = colado ? q : q.slice(0, 60);
    let corpo;
    if (!env.DB) corpo = `<div class="aviso"><p>😕 A busca está fora do ar agora.</p></div>`;
    else if (numero) corpo = await resultadoPost(env, numero, agora);
    else if (colado) corpo = await resultadoLink(env, request, colado, o, agora);
    else if (normalizar(termo).trim().length < 2 || !palavrasDaBusca(termo).length) corpo = `<div class="aviso"><p>Escreva o nome do produto, por exemplo: air fryer.</p></div>`;
    else corpo = await resultadoBusca(env, request, termo, p.has("lojas"), o, agora);
    return new Response(moldura({ corpo, origem: o, termo: numero ? "" : termo, post: numero, titulo: "Busca · Achados do Fafito" }),
      { headers: { ...CABECALHOS, "Cache-Control": "private, no-store" } });
  }
  const chaves = (await env.MIDIA.list({ prefix: "bio:" })).keys || [];
  const canais = (await Promise.all(chaves.map((k) => env.MIDIA.get(k.name, { type: "json" })))).filter(Boolean);
  const filtro = CANAL_VALIDO.test(p.get("canal") || "") ? p.get("canal") : "";
  const ate = FAIXAS.includes(Number(p.get("ate"))) ? Number(p.get("ate")) : 0;
  return new Response(paginaBio(canais, filtro, agora, origem, { ate, loja: (p.get("loja") || "").slice(0, 40) }),
    { headers: { ...CABECALHOS, "Cache-Control": "public, max-age=300" } });
}
