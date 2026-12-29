"use client";

import { useRef, useState } from "react";
import { CalendarDays } from "lucide-react";

import { formatDeadline } from "@/lib/role-status";

export function ProposalDeadline({
  code,
  value,
  onSaved,
}: {
  code: string;
  value: string | null;
  onSaved: (deadline: string | null) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function save(next: string | null) {
    if (busy || next === (value || null)) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`/api/admin/jobs/${encodeURIComponent(code)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ proposal_deadline: next }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(typeof data.detail === "string" ? data.detail : "The deadline was not saved.");
        return;
      }
      onSaved(data.proposal_deadline || null);
    } catch {
      setError("The deadline was not saved.");
    } finally {
      setBusy(false);
    }
  }

  function openCalendar() {
    const field = input.current;
    if (!field) return;
    if (typeof field.showPicker === "function") field.showPicker();
    else field.focus();
  }

  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <button
        type="button"
        className="inline-flex items-center gap-1 text-pine underline"
        aria-label={value ? `Change the ${code} proposal deadline` : `Set the ${code} proposal deadline`}
        disabled={busy}
        onClick={openCalendar}
      >
        <CalendarDays className="size-4" aria-hidden />
        {value ? `Due ${formatDeadline(value)}` : "Set deadline"}
      </button>
      <input
        ref={input}
        type="date"
        value={value || ""}
        aria-label={`${code} proposal deadline`}
        className="sr-only"
        onChange={(event) => void save(event.target.value || null)}
      />
      {value && (
        <button type="button" className="text-xs text-ink/60 underline" disabled={busy} onClick={() => void save(null)}>
          Clear
        </button>
      )}
      {error && <span className="text-xs text-red-700">{error}</span>}
    </span>
  );
}
