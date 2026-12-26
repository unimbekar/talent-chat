import { BACKDROPS, BANNER_SPEED_MAX, BANNER_SPEED_MIN, DEFAULT_BRAND, THEMES, type Brand } from "@/lib/brand-defaults";

const api = process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";

export async function loadBrand(): Promise<Brand> {
  try {
    const response = await fetch(`${api}/public/config`, { cache: "no-store" });
    if (!response.ok) return DEFAULT_BRAND;
    const data = (await response.json()) as Partial<Brand>;
    const brand = {
      ...DEFAULT_BRAND,
      ...Object.fromEntries(
        Object.entries(data).filter(([key, value]) => {
          if (key === "banner_text") return typeof value === "string";
          return value != null && value !== "";
        }),
      ),
    };
    if (!THEMES.includes(brand.theme)) brand.theme = "dark";
    if (!BACKDROPS.includes(brand.backdrop)) brand.backdrop = "operations";
    brand.careers_pay = data.careers_pay !== false;
    brand.banner_enabled = data.banner_enabled !== false;
    const speed = Number(data.banner_speed);
    brand.banner_speed =
      Number.isInteger(speed) && speed >= BANNER_SPEED_MIN && speed <= BANNER_SPEED_MAX ? speed : DEFAULT_BRAND.banner_speed;
    if (typeof data.banner_text === "string") brand.banner_text = data.banner_text;
    return brand;
  } catch {
    return DEFAULT_BRAND;
  }
}

function rgb(hex: string): [number, number, number] | null {
  const match = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!match) return null;
  const value = parseInt(match[1], 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

function mix(color: [number, number, number], target: number, amount: number): string {
  return color.map((channel) => Math.round(channel + (target - channel) * amount)).join(" ");
}

export function brandStyle(accent: string): Record<string, string> {
  const color = rgb(accent) || rgb(DEFAULT_BRAND.accent)!;
  return {
    "--brand": color.join(" "),
    "--brand-deep": mix(color, 0, 0.22),
    "--brand-soft": mix(color, 255, 0.45),
  };
}
