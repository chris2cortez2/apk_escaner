// Port de backend/domain/quantities.py para avisar en pantalla (el servidor vuelve a comprobar).
export function parseNum(text: string | null | undefined): number | null {
  if (text == null) return null;
  const t = text.trim().replace(/\s/g, "");
  if (!/^[+-]?\d+([.,]\d+)?$/.test(t)) return null;
  return Number(t.replace(",", "."));
}

export function parseBath(text: string | null | undefined): number | null {
  const v = parseNum(text);
  if (v == null || text == null) return null;
  const m = text.trim().match(/^(\d{1,3})[.,](\d{3})$/);
  return m && v < 10 ? Number(m[1] + m[2]) : v;
}

export function expectedPlant(lab: number | null, unit: string | null, kg: number | null, bath: number | null) {
  if (lab == null) return null;
  if (unit === "g_l") return bath == null ? null : (lab * bath) / 1000;
  if (unit === "percent") return kg == null ? null : (lab * kg) / 100;
  return null;
}

export function checkPlant(lab: number | null, unit: string | null, plant: number | null,
                           kg: number | null, bath: number | null): "ok" | "mismatch" | "no_data" {
  const exp = expectedPlant(lab, unit, kg, bath);
  if (exp == null || plant == null) return "no_data";
  return Math.abs(plant - exp) <= Math.max(0.002, exp * 0.02) ? "ok" : "mismatch";
}
