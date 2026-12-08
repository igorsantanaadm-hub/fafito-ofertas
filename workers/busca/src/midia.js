// Vídeos das ofertas com link público, para o Buffer baixar (ele não aceita upload),
// e a arte dos stories (.jpg), que o Instagram também só aceita por link público.
//
//   PUT /midia/<nome>.mp4|.jpg  (cabeçalho X-Fafito-Secret)  → guarda no KV por 7 dias
//   GET /midia/<nome>.mp4|.jpg                                → entrega o arquivo (aceita Range)
//
// Workers KV grátis: 1 GB guardado, 1.000 gravações/dia, valor até 25 MB (cada vídeo tem ~0,5-1 MB).

export const DIAS_MIDIA = 7;
const LIMITE = 25 * 1024 * 1024;
const NOME_VALIDO = /^[a-z0-9][a-z0-9._-]{0,120}\.(mp4|jpg)$/;
const TIPOS = { mp4: "video/mp4", jpg: "image/jpeg" };

export async function guardarMidia(request, env, nome) {
  if (!env.MIDIA) return new Response("sem KV", { status: 503 });
  if (!env.WEBHOOK_SECRET || request.headers.get("X-Fafito-Secret") !== env.WEBHOOK_SECRET) {
    return new Response("forbidden", { status: 403 });
  }
  if (!NOME_VALIDO.test(nome)) return new Response("nome inválido", { status: 400 });
  const dados = await request.arrayBuffer();
  if (!dados.byteLength || dados.byteLength > LIMITE) return new Response("tamanho inválido", { status: 413 });
  const tipo = TIPOS[nome.split(".").pop()];
  await env.MIDIA.put(nome, dados, { expirationTtl: DIAS_MIDIA * 24 * 3600, metadata: { tipo } });
  const url = new URL(request.url);
  return Response.json({ url: `${url.origin}/midia/${nome}`, bytes: dados.byteLength });
}

export async function entregarMidia(request, env, nome) {
  if (!env.MIDIA || !NOME_VALIDO.test(nome)) return new Response("não encontrado", { status: 404 });
  const { value, metadata } = await env.MIDIA.getWithMetadata(nome, { type: "arrayBuffer" });
  if (!value) return new Response("não encontrado", { status: 404 });
  const total = value.byteLength;
  const base = {
    "Content-Type": metadata?.tipo || "video/mp4",
    "Accept-Ranges": "bytes",
    "Cache-Control": "public, max-age=86400",
  };
  const range = /^bytes=(\d*)-(\d*)$/.exec(request.headers.get("Range") || "");
  if (range && (range[1] || range[2])) {
    let ini = range[1] ? Number(range[1]) : total - Number(range[2]);
    let fim = range[1] && range[2] ? Number(range[2]) : total - 1;
    ini = Math.max(0, ini);
    fim = Math.min(fim, total - 1);
    if (ini > fim) return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${total}` } });
    return new Response(request.method === "HEAD" ? null : value.slice(ini, fim + 1), {
      status: 206, headers: { ...base, "Content-Range": `bytes ${ini}-${fim}/${total}`, "Content-Length": String(fim - ini + 1) },
    });
  }
  return new Response(request.method === "HEAD" ? null : value, { headers: { ...base, "Content-Length": String(total) } });
}

// Link curto para redes que cortam o texto (X: 280 caracteres; o link do AliExpress tem 300+).
//   POST /curto {url}  (X-Fafito-Secret) → { url: "https://.../ir/ab12cd34" }   (vale 30 dias)
//   GET  /ir/<código>                    → 302 para a oferta
const DIAS_CURTO = 30;

export async function criarCurto(request, env) {
  if (!env.MIDIA) return new Response("sem KV", { status: 503 });
  if (!env.WEBHOOK_SECRET || request.headers.get("X-Fafito-Secret") !== env.WEBHOOK_SECRET) {
    return new Response("forbidden", { status: 403 });
  }
  const destino = String((await request.json().catch(() => ({}))).url || "");
  if (!/^https:\/\/[^\s]{4,2000}$/.test(destino)) return new Response("url inválida", { status: 400 });
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(destino));
  const codigo = [...new Uint8Array(hash)].slice(0, 5).map((b) => b.toString(16).padStart(2, "0")).join("");
  await env.MIDIA.put("ir:" + codigo, destino, { expirationTtl: DIAS_CURTO * 24 * 3600 });
  return Response.json({ url: `${new URL(request.url).origin}/ir/${codigo}` });
}

export async function seguirCurto(env, codigo) {
  const destino = /^[0-9a-f]{10}$/.test(codigo) && env.MIDIA ? await env.MIDIA.get("ir:" + codigo) : null;
  if (!destino) return new Response("link expirado", { status: 404 });
  return Response.redirect(destino, 302);
}
