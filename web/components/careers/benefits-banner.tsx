"use client";

import { useBrand } from "@/components/brand";

export function BenefitsBanner({ tone = "careers" }: { tone?: "careers" | "paper" }) {
  const brand = useBrand();
  const text = (brand.banner_text || "").trim();
  if (!brand.banner_enabled || !text) return null;
  const seconds = Number.isFinite(brand.banner_speed) ? brand.banner_speed : 40;

  return (
    <div className={`benefit-banner benefit-banner-${tone} relative z-20`} role="region" aria-label="Janus Soft benefits">
      <p className="sr-only">{text}</p>
      <div className="benefit-banner-track" style={{ animationDuration: `${seconds}s` }} aria-hidden="true">
        <p>{text}  ·  </p>
        <p>{text}  ·  </p>
      </div>
    </div>
  );
}
