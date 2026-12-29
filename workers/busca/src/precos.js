// Histórico de preço por dia (tabela precos): vem dos canais (POST /bio) e do que o Worker confere.

const DIA = 24 * 3600 * 1000;
export const diaBrt = (t = Date.now()) => new Date(t - 3 * 3600 * 1000).toISOString().slice(0, 10);

/** leituras: [[item, "2026-12-29", centavos], ...]. Fica o menor do dia. */
export async function anotarPrecos(env, leituras) {
  const boas = leituras.filter(([i, d, c]) => i && /^\d{4}-\d\d-\d\d$/.test(d) && Number.isInteger(c) && c > 0);
  if (!env.DB || !boas.length) return;
  await env.DB.prepare(
    "INSERT INTO precos (item, dia, centavos) SELECT json_extract(value,'$[0]'), json_extract(value,'$[1]'), " +
    "json_extract(value,'$[2]') FROM json_each(?) WHERE true " +
    "ON CONFLICT (item, dia) DO UPDATE SET centavos = excluded.centavos WHERE excluded.centavos < precos.centavos",
  ).bind(JSON.stringify(boas)).run();
}

/** { menor, dia, dias, vezes } antes de hoje, ou null se vimos o preço em menos de 3 dias. */
export async function historicoDe(env, item, agora = Date.now()) {
  if (!env.DB) return null;
  const { results } = await env.DB.prepare(
    "SELECT dia, centavos FROM precos WHERE item = ? AND dia >= ? AND dia < ? ORDER BY dia",
  ).bind(item, diaBrt(agora - 120 * DIA), diaBrt(agora)).all();
  if (!results || results.length < 3) return null;
  const menor = results.reduce((a, b) => (b.centavos <= a.centavos ? b : a));
  return {
    menor: menor.centavos / 100, dia: menor.dia, vezes: results.length,
    dias: Math.round((Date.parse(diaBrt(agora)) - Date.parse(results[0].dia)) / DIA),
  };
}
