"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { BackButton } from "@/components/back-button";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

type Draft = {
  requisition_code: string;
  title: string;
  location: string;
  description: string;
  mandatory: string[];
  desired: string[];
  clearance_required: string | null;
  polygraph_required: string | null;
  notes: string[];
  funding: string;
};

const CLEARANCE = [
  { value: "", label: "Not stated" },
  { value: "public_trust", label: "Public Trust" },
  { value: "secret", label: "Secret" },
  { value: "ts", label: "Top Secret" },
  { value: "ts_sci", label: "TS/SCI" },
];

const POLY = [
  { value: "", label: "Not stated" },
  { value: "ci", label: "CI polygraph" },
  { value: "full_scope", label: "Full scope polygraph" },
];

export default function PostJobPage() {
  const router = useRouter();
  const [source, setSource] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [reading, setReading] = useState(false);
  const [posting, setPosting] = useState(false);
  const [error, setError] = useState("");

  async function readNote(event: FormEvent) {
    event.preventDefault();
    setReading(true);
    setError("");
    try {
      const response = await fetch("/api/admin/jobs/draft", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: source }),
      });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setError(messageOf(data, "The note could not be read."));
        return;
      }
      setDraft({
        requisition_code: data.requisition_code || "",
        title: data.title || "",
        location: data.location || "",
        description: data.description || "",
        mandatory: data.mandatory || [],
        desired: data.desired || [],
        clearance_required: data.clearance_required || "",
        polygraph_required: data.polygraph_required || "",
        notes: data.notes || [],
        funding: data.funding === "proposed" ? "proposed" : "funded",
      });
    } catch {
      setError("The note could not be read.");
    } finally {
      setReading(false);
    }
  }

  async function postJob(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    setPosting(true);
    setError("");
    try {
      const response = await fetch("/api/admin/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          requisition_code: draft.requisition_code,
          title: draft.title,
          location: draft.location,
          description: draft.description,
          mandatory: draft.mandatory,
          desired: draft.desired,
          clearance_required: draft.clearance_required || null,
          polygraph_required: draft.polygraph_required || null,
          funding: draft.funding,
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setError(messageOf(data, "The job was not posted."));
        return;
      }
      router.push(`/admin/jobs/${encodeURIComponent(data.requisition_code)}`);
    } catch {
      setError("The job was not posted.");
    } finally {
      setPosting(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div>
        <BackButton fallback="/admin/jobs" />
        <h1 className="page-title mt-3">Post a job</h1>
        <p className="page-lead">
          Paste the note the way you received it. The desk splits out the description, the mandatory skills, and the desired skills. Nothing is posted until you confirm.
        </p>
      </div>

      {!draft ? (
        <form onSubmit={readNote} className="panel flex flex-col gap-3 p-4">
          <label className="text-sm font-medium" htmlFor="job-note">
            Job note
            <Textarea
              id="job-note"
              value={source}
              onChange={(event) => setSource(event.target.value)}
              rows={16}
              required
              placeholder={"MOON 234-01, Software Engineer, Dulles\n\nWhat the role does.\n\n• Required skills:\n• Java 17\n\n• Desired skills:\n• Python"}
              className="mt-1 min-h-[40vh] font-mono text-sm leading-6"
            />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" disabled={reading || source.trim().length < 40}>
              {reading ? "Reading…" : "Read the posting"}
            </Button>
            <Link href="/admin/jobs" className="text-sm text-pine hover:underline">
              Back to jobs
            </Link>
            {error && <p className="text-sm text-red-700">{error}</p>}
          </div>
        </form>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <form onSubmit={postJob} className="flex flex-col gap-4">
            {draft.notes.length > 0 && (
              <ul className="rounded-xl border border-line bg-desk px-4 py-3 text-sm leading-6 text-ink/80">
                {draft.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-sm">
                Job code
                <Input
                  value={draft.requisition_code}
                  onChange={(event) => setDraft({ ...draft, requisition_code: event.target.value })}
                  className="mt-1 font-mono"
                  required
                />
              </label>
              <label className="text-sm">
                Funding
                <select
                  value={draft.funding}
                  onChange={(event) => setDraft({ ...draft, funding: event.target.value })}
                  className="field mt-1"
                >
                  <option value="funded">Funded</option>
                  <option value="proposed">Proposed</option>
                </select>
              </label>
            </div>
            <label className="text-sm">
              Title
              <Input value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} className="mt-1" required />
            </label>
            <label className="text-sm">
              Location
              <Input value={draft.location} onChange={(event) => setDraft({ ...draft, location: event.target.value })} className="mt-1" />
            </label>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-sm">
                Clearance
                <select
                  value={draft.clearance_required || ""}
                  onChange={(event) => setDraft({ ...draft, clearance_required: event.target.value })}
                  className="field mt-1"
                >
                  {CLEARANCE.map((option) => (
                    <option key={option.value || "none"} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-sm">
                Polygraph
                <select
                  value={draft.polygraph_required || ""}
                  onChange={(event) => setDraft({ ...draft, polygraph_required: event.target.value })}
                  className="field mt-1"
                >
                  {POLY.map((option) => (
                    <option key={option.value || "none"} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="text-sm">
              Job description
              <Textarea
                value={draft.description}
                onChange={(event) => setDraft({ ...draft, description: event.target.value })}
                rows={8}
                className="mt-1 leading-6"
                required
              />
            </label>
            <LineEditor
              label="Mandatory skills"
              hint="Résumés are scored against these lines."
              lines={draft.mandatory}
              moveLabel="Make desired"
              onChange={(mandatory) => setDraft({ ...draft, mandatory })}
              onMove={(index) => moveLine(draft, "mandatory", "desired", index, setDraft)}
            />
            <LineEditor
              label="Desired skills"
              hint="These count, and they do not decide a strong match."
              lines={draft.desired}
              moveLabel="Make mandatory"
              onChange={(desired) => setDraft({ ...draft, desired })}
              onMove={(index) => moveLine(draft, "desired", "mandatory", index, setDraft)}
            />
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" disabled={posting || !ready(draft)}>
                {posting ? "Posting…" : "Post this job"}
              </Button>
              <button
                type="button"
                className="text-sm text-pine hover:underline"
                onClick={() => {
                  setDraft(null);
                  setError("");
                }}
              >
                Back to the paste
              </button>
              <span className="text-xs text-ink/45">The note stays. Changes on this screen are cleared.</span>
              {error && <p className="text-sm text-red-700">{error}</p>}
            </div>
          </form>
          <Preview draft={draft} />
        </div>
      )}
    </div>
  );
}

function ready(draft: Draft): boolean {
  return draft.requisition_code.trim().length > 1 && draft.title.trim().length > 1 && draft.description.trim().length >= 20 && draft.mandatory.some((line) => line.trim());
}

function moveLine(
  draft: Draft,
  from: "mandatory" | "desired",
  to: "mandatory" | "desired",
  index: number,
  setDraft: (draft: Draft) => void,
) {
  const line = draft[from][index];
  if (!line) return;
  setDraft({
    ...draft,
    [from]: draft[from].filter((_, item) => item !== index),
    [to]: [...draft[to], line],
  });
}

function LineEditor({
  label,
  hint,
  lines,
  moveLabel,
  onChange,
  onMove,
}: {
  label: string;
  hint: string;
  lines: string[];
  moveLabel: string;
  onChange: (lines: string[]) => void;
  onMove: (index: number) => void;
}) {
  return (
    <section className="rounded-xl border border-line bg-card p-3">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-serif text-xl">{label}</h2>
        <span className="text-xs text-ink/50">{lines.length}</span>
      </div>
      <p className="mt-1 text-xs text-ink/55">{hint}</p>
      <ul className="mt-3 flex flex-col gap-2">
        {lines.length === 0 && <li className="text-sm text-ink/50">None yet.</li>}
        {lines.map((line, index) => (
          <li key={index} className="flex flex-col gap-1 rounded-lg bg-desk p-2 sm:flex-row sm:items-start">
            <Textarea
              aria-label={`${label} ${index + 1}`}
              value={line}
              rows={Math.min(4, Math.max(2, Math.ceil(line.length / 90)))}
              onChange={(event) => onChange(lines.map((item, itemIndex) => (itemIndex === index ? event.target.value : item)))}
              className="min-h-0 flex-1 text-sm leading-5"
            />
            <span className="flex shrink-0 gap-2 sm:flex-col">
              <button type="button" className="text-xs text-pine hover:underline" onClick={() => onMove(index)}>
                {moveLabel}
              </button>
              <button
                type="button"
                className="text-xs text-ink/50 hover:underline"
                onClick={() => onChange(lines.filter((_, itemIndex) => itemIndex !== index))}
              >
                Remove
              </button>
            </span>
          </li>
        ))}
      </ul>
      <button type="button" className="mt-3 text-sm font-medium text-pine hover:underline" onClick={() => onChange([...lines, ""])}>
        Add a line
      </button>
    </section>
  );
}

function Preview({ draft }: { draft: Draft }) {
  return (
    <aside className="panel p-4 lg:sticky lg:top-4">
      <p className="text-xs font-medium uppercase tracking-wide text-ink/45">What candidates will read</p>
      <p className="mt-2 font-mono text-sm text-pine">{draft.requisition_code || "Job code"}</p>
      <h2 className="font-serif text-2xl leading-tight">{draft.title || "Job title"}</h2>
      <p className="mt-1 text-sm text-ink/60">{draft.location || "Location"} · {draft.funding === "proposed" ? "Proposed" : "Funded"}</p>
      <p className="mt-3 whitespace-pre-wrap text-sm leading-6">{draft.description || "The description will appear here."}</p>
      <SkillPreview label="Mandatory" lines={draft.mandatory} />
      <SkillPreview label="Desired" lines={draft.desired} />
    </aside>
  );
}

function SkillPreview({ label, lines }: { label: string; lines: string[] }) {
  const shown = lines.map((line) => line.trim()).filter(Boolean);
  return (
    <div className="mt-4">
      <h3 className="text-sm font-medium">{label}</h3>
      {shown.length === 0 ? (
        <p className="mt-1 text-sm text-ink/45">None</p>
      ) : (
        <ul className="mt-1 list-disc space-y-1 pl-5 text-sm leading-5">
          {shown.map((line, index) => (
            <li key={`${index}-${line.slice(0, 24)}`}>{line}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function messageOf(data: { detail?: unknown; message?: string }, fallback: string): string {
  if (typeof data.detail === "string") return data.detail;
  if (data.message) return data.message;
  return fallback;
}
