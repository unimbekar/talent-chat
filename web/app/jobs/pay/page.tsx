"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

import { BrandMark, useBrand } from "@/components/brand";
import { BenefitsBanner } from "@/components/careers/benefits-banner";
import { VisitBeacon } from "@/components/careers/visit-beacon";
import { Input } from "@/components/ui/input";

type Benefit = {
  id: string;
  label: string;
  on: boolean;
  employee_annual: number;
  company_annual?: number;
  changes_take_home: boolean;
  note: string;
};

type Pay = {
  gross: number;
  taxes: { key: string; label: string; amount: number }[];
  taxes_total: number;
  deductions: { key: string; label: string; amount: number }[];
  deductions_total: number;
  credits: { key: string; label: string; amount: number }[];
  credits_total: number;
  employee_cost: number;
  take_home: number;
  monthly: number;
  biweekly: number;
  company_match: number;
  benefits: Benefit[];
  note: string;
};

const TOGGLES = [
  "medical",
  "dental",
  "vision",
  "retirement",
  "life_disability",
  "time_off",
  "training",
  "wellness",
  "referral",
] as const;

const LABELS: Record<(typeof TOGGLES)[number], string> = {
  medical: "Medical",
  dental: "Dental",
  vision: "Vision",
  retirement: "401(k)",
  life_disability: "Life and disability",
  time_off: "Paid time off",
  training: "Training and tuition",
  wellness: "Health and technology",
  referral: "Referral bonus",
};

type Toggle = (typeof TOGGLES)[number];

function money(value: number): string {
  return value.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export default function PayPage() {
  const brand = useBrand();
  const available = brand.careers_pay;
  const [salary, setSalary] = useState("165000");
  const [filing, setFiling] = useState("single");
  const [state, setState] = useState("VA");
  const [tier, setTier] = useState("employee");
  const [deferral, setDeferral] = useState("10");
  const [on, setOn] = useState<Record<Toggle, boolean>>({
    medical: true,
    dental: true,
    vision: true,
    retirement: true,
    life_disability: true,
    time_off: true,
    training: true,
    wellness: true,
    referral: true,
  });
  const [pay, setPay] = useState<Pay | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!available) return;
    const amount = Number(salary.replace(/[^0-9.]/g, ""));
    if (!amount) {
      setPay(null);
      return;
    }
    const handle = window.setTimeout(() => {
      fetch("/api/public/pay", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          salary: amount,
          filing_status: filing,
          state,
          tier,
          employee_deferral_pct: Number(deferral) || 0,
          ...on,
        }),
      })
        .then(async (response) => {
          const body = await response.json().catch(() => ({}));
          if (!response.ok) {
            setError(body.detail?.[0]?.msg || body.message || "Take-home pay could not be estimated.");
            return;
          }
          setError("");
          setPay(body as Pay);
        })
        .catch(() => setError("Take-home pay could not be estimated."));
    }, 200);
    return () => window.clearTimeout(handle);
  }, [available, salary, filing, state, tier, deferral, on]);

  function toggle(id: Toggle) {
    setOn((current) => ({ ...current, [id]: !current[id] }));
  }

  return (
    <main className="careers relative min-h-[100dvh]">
      <VisitBeacon path="/jobs/pay" />
      <div className="careers-atmosphere" aria-hidden="true">
        <div className="careers-glow careers-glow-a" />
        <div className="careers-glow careers-glow-b" />
        <div className="careers-grid" />
      </div>
      <header className="careers-bar relative z-20 flex items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <BrandMark className="size-10 rounded-2xl ring-1 ring-white/10" />
          <div className="min-w-0">
            <p className="truncate text-[15px] font-medium tracking-tight">{brand.company_name}</p>
            <p className="careers-kicker">Take-home pay</p>
          </div>
        </div>
        <Link href="/jobs" className="inline-flex items-center gap-1.5 text-sm text-white/70 underline-offset-4 hover:text-white hover:underline">
          <ArrowLeft className="size-3.5" /> Open roles
        </Link>
      </header>

      <BenefitsBanner />

      {!available ? (
        <div className="relative z-10 mx-auto w-full max-w-xl px-5 py-16 sm:px-8">
          <section className="careers-card rounded-2xl p-5">
            <h1 className="text-3xl font-medium tracking-tight">Take-home pay is off</h1>
            <p className="mt-3 text-sm leading-6 text-white/65">This estimate is not available right now. Open roles and the benefits guide are still here.</p>
            <Link href="/jobs" className="mt-5 inline-flex text-sm text-white/80 underline-offset-4 hover:text-white hover:underline">
              Back to open roles
            </Link>
          </section>
        </div>
      ) : (
      <div className="relative z-10 mx-auto grid w-full max-w-5xl gap-6 px-5 py-8 sm:px-8 lg:grid-cols-[1.1fr_0.9fr]">
        <section className="careers-card order-2 rounded-2xl p-5 lg:order-1">
          <p className="careers-kicker">Your paycheck</p>
          <h1 className="mt-2 text-3xl font-medium tracking-tight">What you keep</h1>
          <p className="mt-2 text-sm leading-6 text-white/65">
            Janus Soft pays 100% of medical, dental, and vision for the employee. If you opt out, take-home pay goes up. Turning 401(k) off also changes take-home pay. Other benefits do not.
          </p>
          <p className="mt-2 text-xs leading-5 text-white/50">
            Opt-out amounts are approximate. They can change with age, the insurance plan, and other coverage details.
          </p>
          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <label className="text-sm">
              <span className="mb-1 block text-white/60">Yearly salary</span>
              <Input value={salary} inputMode="numeric" onChange={(event) => setSalary(event.target.value)} />
            </label>
            <label className="text-sm">
              <span className="mb-1 block text-white/60">401(k) you put in, percent</span>
              <Input value={deferral} inputMode="decimal" disabled={!on.retirement} onChange={(event) => setDeferral(event.target.value)} />
            </label>
            <label className="text-sm">
              <span className="mb-1 block text-white/60">Filing</span>
              <select value={filing} onChange={(event) => setFiling(event.target.value)} className="desk-field h-10 w-full rounded-xl px-3 text-sm outline-none">
                <option value="single">Single</option>
                <option value="married">Married</option>
              </select>
            </label>
            <label className="text-sm">
              <span className="mb-1 block text-white/60">State</span>
              <select value={state} onChange={(event) => setState(event.target.value)} className="desk-field h-10 w-full rounded-xl px-3 text-sm outline-none">
                <option value="VA">Virginia</option>
                <option value="MD">Maryland</option>
                <option value="DC">District of Columbia</option>
                <option value="other">Another state</option>
              </select>
            </label>
            <label className="text-sm sm:col-span-2">
              <span className="mb-1 block text-white/60">Health coverage</span>
              <select value={tier} onChange={(event) => setTier(event.target.value)} className="desk-field h-10 w-full rounded-xl px-3 text-sm outline-none">
                <option value="employee">Employee only</option>
                <option value="employee_spouse">Employee and spouse</option>
                <option value="employee_children">Employee and children</option>
                <option value="family">Family</option>
              </select>
            </label>
          </div>
          <ul className="mt-5 flex flex-col gap-2">
            {TOGGLES.map((id) => {
              const benefit = pay?.benefits.find((item) => item.id === id);
              const enabled = on[id];
              return (
                <li key={id}>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={enabled}
                    onClick={() => toggle(id)}
                    className={`flex w-full items-start justify-between gap-3 rounded-xl px-3 py-3 text-left ${enabled ? "desk-bubble" : "border border-white/10"}`}
                  >
                    <span>
                      <span className="block text-sm font-medium">{benefit?.label || LABELS[id]}</span>
                      <span className="mt-1 block text-xs leading-5 text-white/60">{benefit?.note || (enabled ? "On" : "Off")}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2">
                      <span className="text-xs text-white/70">{enabled ? "On" : "Off"}</span>
                      <span className={`relative h-5 w-9 rounded-full ${enabled ? "bg-[#1d6f8a]" : "bg-black/15"}`} aria-hidden="true">
                        <span className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-all ${enabled ? "left-4" : "left-0.5"}`} />
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="careers-card order-1 h-fit rounded-2xl p-5 lg:order-2 lg:sticky lg:top-4">
          <p className="careers-kicker">Estimate</p>
          {error && <p className="mt-3 text-sm text-red-200">{error}</p>}
          {pay && (
            <>
              <p className="mt-3 text-sm text-white/60">Take-home</p>
              <p className="mt-1 text-4xl font-medium tracking-tight">{money(pay.take_home)}</p>
              <p className="mt-1 text-sm text-white/60">
                {money(pay.monthly)} a month · {money(pay.biweekly)} every two weeks
              </p>
              <dl className="mt-5 space-y-2 text-sm">
                <div className="flex justify-between gap-3">
                  <dt className="text-white/60">Salary</dt>
                  <dd>{money(pay.gross)}</dd>
                </div>
                <div className="pt-2 text-xs uppercase tracking-wide text-white/45">Taxes</div>
                {pay.taxes.map((row) => (
                  <div key={row.key} className="flex justify-between gap-3 text-white/75">
                    <dt>{row.label}</dt>
                    <dd>{money(row.amount)}</dd>
                  </div>
                ))}
                <div className="flex justify-between gap-3">
                  <dt className="text-white/60">Taxes total</dt>
                  <dd>{money(pay.taxes_total)}</dd>
                </div>
                <div className="pt-2 text-xs uppercase tracking-wide text-white/45">Deductions</div>
                {pay.deductions.length === 0 && (
                  <div className="flex justify-between gap-3 text-white/75">
                    <dt>None</dt>
                    <dd>{money(0)}</dd>
                  </div>
                )}
                {pay.deductions.map((row) => (
                  <div key={row.key} className="flex justify-between gap-3 text-white/75">
                    <dt>{row.label}</dt>
                    <dd>{money(row.amount)}</dd>
                  </div>
                ))}
                <div className="flex justify-between gap-3">
                  <dt className="text-white/60">Deductions total</dt>
                  <dd>{money(pay.deductions_total)}</dd>
                </div>
                {(pay.credits || []).length > 0 && (
                  <>
                    <div className="pt-2 text-xs uppercase tracking-wide text-white/45">Opt-out pay</div>
                    {(pay.credits || []).map((row) => (
                      <div key={row.key} className="flex justify-between gap-3 text-white/75">
                        <dt>{row.label}</dt>
                        <dd>{money(row.amount)}</dd>
                      </div>
                    ))}
                    <div className="flex justify-between gap-3">
                      <dt className="text-white/60">Opt-out total</dt>
                      <dd>{money(pay.credits_total)}</dd>
                    </div>
                  </>
                )}
                <div className="flex justify-between gap-3 border-t border-white/10 pt-2">
                  <dt className="text-white/60">Cost to you</dt>
                  <dd>{money(pay.employee_cost)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-white/60">Take-home</dt>
                  <dd>{money(pay.take_home)}</dd>
                </div>
                {pay.company_match > 0 && (
                  <div className="flex justify-between gap-3 pt-2">
                    <dt className="text-white/60">Company 401(k) match, not deducted</dt>
                    <dd>{money(pay.company_match)}</dd>
                  </div>
                )}
              </dl>
              <p className="mt-4 text-xs leading-5 text-white/45">{pay.note}</p>
            </>
          )}
        </section>
      </div>
      )}
    </main>
  );
}
