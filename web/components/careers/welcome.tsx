"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import { useBrand } from "@/components/brand";

const KEY = "janus-careers-welcome";

const FEATURES = [
  { title: "Ask the AI", body: "Name a skill, a city, or a benefit. The AI desk finds the open roles and the company answer." },
  { title: "Search any term", body: "The job list matches a word in the title, the city, the code, or the posting itself." },
  { title: "Apply from the job", body: "Apply is on every role. The résumé is scored against that role before you send it." },
  { title: "See take-home pay", body: "The company pays employee medical, dental, and vision. Opting out adds approximate pay." },
];

export function Welcome({ onAsk, onSearch }: { onAsk: () => void; onSearch: () => void }) {
  const brand = useBrand();
  const features = brand.careers_pay ? FEATURES : FEATURES.filter((feature) => feature.title !== "See take-home pay");
  const [open, setOpen] = useState<boolean | null>(null);

  useEffect(() => {
    setOpen(window.localStorage.getItem(KEY) !== "seen");
  }, []);

  function dismiss() {
    window.localStorage.setItem(KEY, "seen");
    setOpen(false);
  }

  if (open === null) return null;

  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)} className="text-sm text-white/60 underline-offset-4 hover:text-white hover:underline">
        What you can do here
      </button>
    );
  }

  return (
    <section className="careers-card rounded-2xl p-5" aria-labelledby="welcome-title">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="careers-kicker">First visit</p>
          <h2 id="welcome-title" className="mt-2 text-xl font-medium tracking-tight">
            Start here
          </h2>
        </div>
        <button type="button" onClick={dismiss} className="text-sm text-white/55 hover:text-white">
          Close
        </button>
      </div>
      <ul className="mt-4 grid gap-3 sm:grid-cols-2">
        {features.map((feature) => (
          <li key={feature.title} className="rounded-xl border border-white/10 px-3 py-3">
            <p className="text-sm font-medium">{feature.title}</p>
            <p className="mt-1 text-sm leading-5 text-white/60">{feature.body}</p>
          </li>
        ))}
      </ul>
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={() => { dismiss(); onAsk(); }} className="careers-action rounded-full px-4 py-2 text-sm font-medium">
          Ask the AI
        </button>
        <button type="button" onClick={() => { dismiss(); onSearch(); }} className="rounded-full border border-white/15 px-4 py-2 text-sm">
          Search jobs
        </button>
        {brand.careers_pay && (
          <Link href="/jobs/pay" onClick={dismiss} className="rounded-full border border-white/15 px-4 py-2 text-sm">
            Take-home pay
          </Link>
        )}
        <Link href="/jobs/benefits" onClick={dismiss} className="rounded-full border border-white/15 px-4 py-2 text-sm">
          Benefits
        </Link>
      </div>
    </section>
  );
}
