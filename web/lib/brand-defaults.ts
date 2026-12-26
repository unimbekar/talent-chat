export type Brand = {
  company_name: string;
  careers_url: string;
  tagline: string;
  accent: string;
  logo_url: string;
  hero_url: string;
  footer: string;
  examples: string[];
  theme: "dark" | "light" | "mist" | "sand" | "dusk";
  backdrop: "plain" | "operations" | "datacenter" | "network" | "circuit" | "workstation";
  careers_pay: boolean;
  banner_text: string;
  banner_speed: number;
  banner_enabled: boolean;
};

export const BANNER_TEXT_DEFAULT =
  "Janus Soft pays 100% of the employee medical, dental, and vision premium  ·  Unlimited paid time off  ·  401(k) match of 10% of the employee contribution  ·  Referral bonus up to $10,000  ·  Company-paid life insurance and short-term disability  ·  Up to $3,000 a year for training and tuition";
export const BANNER_SPEED_DEFAULT = 40;
export const BANNER_SPEED_MIN = 16;
export const BANNER_SPEED_MAX = 80;

export const BACKDROPS = ["plain", "operations", "datacenter", "network", "circuit", "workstation"] as const;
export const THEMES = ["dark", "light", "mist", "sand", "dusk"] as const;

export const DEFAULT_BRAND: Brand = {
  company_name: "Janus Soft Inc.",
  careers_url: "https://www.janus-soft.com/career",
  tagline: "Find the role that fits you",
  accent: "#857251",
  logo_url: "/brand/mark.jpg",
  hero_url: "/brand/hero.jpg",
  footer: "",
  examples: ["Which jobs require Spring Boot?", "Java and AWS jobs", "Jobs in Chantilly", "Do any roles need a clearance?"],
  theme: "dark",
  backdrop: "operations",
  careers_pay: true,
  banner_text: BANNER_TEXT_DEFAULT,
  banner_speed: BANNER_SPEED_DEFAULT,
  banner_enabled: true,
};
