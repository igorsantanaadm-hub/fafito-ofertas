// Limite de uso do que gasta API na /bio (busca nas lojas e colar link). Não guarda o IP: só um
// código embaralhado com o segredo e a data, que muda todo dia e é apagado depois de 1 hora.

const HORA = 3600 * 1000;
export const POR_VISITANTE = 20; // por hora
export const TOTAL_HORA = 150;   // de todo mundo junto: protege as cotas das lojas

export async function podeUsar(request, env, agora = Date.now()) {
  if (!env.DB || !env.WEBHOOK_SECRET) return false;
  const ip = request.headers.get("CF-Connecting-IP") || "";
  const dia = new Date(agora).toISOString().slice(0, 10);
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${env.WEBHOOK_SECRET}|${dia}|${ip}`));
  const quem = [...new Uint8Array(h)].slice(0, 8).map((b) => b.toString(16).padStart(2, "0")).join("");
  await env.DB.prepare("DELETE FROM usos WHERE criado < ?").bind(agora - HORA).run();
  const { n, meus } = await env.DB.prepare(
    "SELECT COUNT(*) AS n, COALESCE(SUM(quem = ?), 0) AS meus FROM usos").bind(quem).first();
  if (n >= TOTAL_HORA || meus >= POR_VISITANTE) return false;
  await env.DB.prepare("INSERT INTO usos (quem, criado) VALUES (?, ?)").bind(quem, agora).run();
  return true;
}
