"use client";

import { FormEvent, useEffect, useState } from "react";

import { useCan } from "@/lib/desk";

const REFRESH = "talent-tags";

export const PRIME_NAMES = ["Nightwing", "Accenture", "GDIT", "Leidos"] as const;

function primeOptions(extra: string[]): string[] {
  const known = new Set<string>(PRIME_NAMES.map((name) => name.toLowerCase()));
  const custom = [...new Set(extra.map((item) => item.trim()).filter(Boolean))]
    .filter((name) => !known.has(name.toLowerCase()))
    .sort((a, b) => a.localeCompare(b));
  return [...PRIME_NAMES, ...custom];
}

export function hasTag(tags: string[] | undefined, tag: string): boolean {
  if (!tag) return true;
  const wanted = tag.trim().toLowerCase();
  return (tags || []).some((item) => item.toLowerCase() === wanted);
}

export function useTagCatalog(): string[] {
  const can = useCan("tags");
  const [names, setNames] = useState<string[]>([]);

  useEffect(() => {
    if (!can) return;
    let cancelled = false;
    async function load() {
      const response = await fetch("/api/admin/tags");
      if (!response.ok || cancelled) return;
      const data = await response.json().catch(() => null);
      if (!cancelled && data) setNames((data.tags || []).map((row: { name: string }) => row.name));
    }
    void load();
    const onRefresh = () => void load();
    window.addEventListener(REFRESH, onRefresh);
    return () => {
      cancelled = true;
      window.removeEventListener(REFRESH, onRefresh);
    };
  }, [can]);

  return names;
}

export function TagChips({ tags }: { tags?: string[] }) {
  const can = useCan("tags");
  if (!can || !tags?.length) return null;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {tags.map((tag) => (
        <span key={tag} className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-950">
          {tag}
        </span>
      ))}
    </span>
  );
}

export function TagSelect({
  value,
  options,
  onChange,
  label = "Tag",
}: {
  value: string;
  options: string[];
  onChange: (tag: string) => void;
  label?: string;
}) {
  const can = useCan("tags");
  const names = primeOptions(options);
  if (!can) return null;
  return (
    <label className="text-sm">
      {label}
      <select className="field mt-1 min-w-[12rem]" aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">All primes</option>
        {value && !names.includes(value) && <option value={value}>{value}</option>}
        {names.map((tag) => (
          <option key={tag} value={tag}>
            {tag}
          </option>
        ))}
      </select>
    </label>
  );
}

export function TagEditor({
  kind,
  id,
  tags,
  onChange,
}: {
  kind: "job" | "candidate";
  id: string;
  tags: string[];
  onChange: (tags: string[]) => void;
}) {
  const can = useCan("tags");
  const [choice, setChoice] = useState("");
  const [custom, setCustom] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!can) return null;

  async function save(next: string[]) {
    setBusy(true);
    setError("");
    const path = kind === "job" ? `/api/admin/jobs/${encodeURIComponent(id)}/tags` : `/api/admin/resumes/${id}/tags`;
    try {
      const response = await fetch(path, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tags: next }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof data.detail === "string" ? data.detail : "The tag was not saved.");
        return;
      }
      onChange(data.tags || []);
      window.dispatchEvent(new Event(REFRESH));
    } catch {
      setError("The tag was not saved.");
    } finally {
      setBusy(false);
    }
  }

  function add(raw: string) {
    const name = raw.trim();
    if (!name || name.toLowerCase() === "other") return;
    const exists = tags.some((tag) => tag.toLowerCase() === name.toLowerCase());
    setCustom("");
    setChoice("");
    if (exists) return;
    void save([...tags, name]);
  }

  function onPick(value: string) {
    if (value === "Other") {
      setChoice("Other");
      return;
    }
    add(value);
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    add(custom);
  }

  return (
    <div className="mt-2">
      <p className="text-[11px] text-ink/50">Private prime. Recruiters do not see it. The assistant can search it.</p>
      <div className="mt-1 flex flex-wrap items-center gap-1.5">
        {tags.map((tag) => (
          <span key={tag} className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-950">
            {tag}
            <button
              type="button"
              className="text-amber-950/70 hover:text-amber-950"
              aria-label={`Remove tag ${tag}`}
              disabled={busy}
              onClick={() => void save(tags.filter((item) => item !== tag))}
            >
              ×
            </button>
          </span>
        ))}
        <select
          className="h-7 rounded-full border border-line bg-desk px-2 text-xs"
          aria-label={kind === "job" ? "Prime for this job" : "Prime for this candidate"}
          value={choice}
          disabled={busy}
          onChange={(event) => onPick(event.target.value)}
        >
          <option value="">Add a prime</option>
          {PRIME_NAMES.map((name) => (
            <option key={name} value={name} disabled={tags.some((tag) => tag.toLowerCase() === name.toLowerCase())}>
              {name}
            </option>
          ))}
          <option value="Other">Other</option>
        </select>
        {choice === "Other" && (
          <form onSubmit={onSubmit} className="inline-flex">
            <input
              value={custom}
              onChange={(event) => setCustom(event.target.value)}
              placeholder="Prime name"
              aria-label={kind === "job" ? "Other prime for this job" : "Other prime for this candidate"}
              maxLength={40}
              disabled={busy}
              className="h-7 w-36 rounded-full border border-line bg-desk px-2 text-xs"
            />
          </form>
        )}
      </div>
      {error && <p className="mt-1 text-xs text-red-700">{error}</p>}
    </div>
  );
}
