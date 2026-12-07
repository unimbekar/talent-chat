"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { BurdenChip } from "@/components/burden/burden-chip";
import { TagChips, TagSelect, useTagCatalog } from "@/components/tags";
import { ComposeMail, ComposeManagerMail } from "@/components/compose-email";
import { CopyJobLink } from "@/components/copy-job-link";
import { SubmissionForm } from "@/components/submission-form";
import { StageBadge } from "@/components/stage-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useCan } from "@/lib/desk";
import { errorMessage, money, personName, resumeUpdateHref, reviewHref, when, type StageInfo, type SubmissionCard } from "@/lib/pipeline";

type Board = {
  stages: StageInfo[];
  active: number;
  total: number;
  submissions: SubmissionCard[];
};

export default function PipelinePage() {
  const router = useRouter();
  const canBurden = useCan("burden");
  const canDelete = useCan("delete");
  const [board, setBoard] = useState<Board | null>(null);
  const [stage, setStage] = useState("");
  const [scope, setScope] = useState<"active" | "closed" | "all">("active");
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState("");
  const catalog = useTagCatalog();
  const [composer, setComposer] = useState(false);
  const [error, setError] = useState("");
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    const params = new URLSearchParams();
    if (stage) params.set("stage", stage);
    else params.set("scope", scope);
    if (query.trim()) params.set("q", query.trim());
    if (tag) params.set("tag", tag);
    const handle = window.setTimeout(() => {
      fetch(`/api/admin/pipeline?${params}`).then(async (response) => {
        if (response.status === 401) {
          router.push("/admin/login");
          return;
        }
        if (!response.ok) {
          setError("The pipeline could not be loaded.");
          return;
        }
        setError("");
        setBoard(await response.json());
      });
    }, 180);
    return () => window.clearTimeout(handle);
  }, [stage, scope, query, tag, router, composer, reloadKey]);

  async function removeSubmission(id: string) {
    setDeleting(true);
    setError("");
    try {
      const response = await fetch(`/api/admin/submissions/${id}`, { method: "DELETE" });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(errorMessage(data, "The submission was not deleted."));
        return;
      }
      setConfirmId(null);
      setReloadKey((value) => value + 1);
    } catch {
      setError("The submission was not deleted.");
    } finally {
      setDeleting(false);
    }
  }

  function chooseStage(key: string) {
    setStage((current) => (current === key ? "" : key));
  }

  const rows = board?.submissions || [];
  const sameJob = rows.length > 1 && rows.every((row) => row.job.requisition_code === rows[0].job.requisition_code);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Pipeline</h1>
          <p className="page-lead">
            Every person sent for a job. Review opens the requirement match for that person and that job. Move them from submitted, through salary and interview, to selected. Ended submissions stay on the candidate’s history.
          </p>
        </div>
        <Button type="button" onClick={() => setComposer((value) => !value)}>
          {composer ? "Close" : "New submission"}
        </Button>
      </div>

      {composer && (
        <section className="panel p-4">
          <h2 className="font-serif text-xl">Submit a candidate</h2>
          <div className="mt-3">
            <SubmissionForm
              onCreated={() => {
                setScope("active");
                setStage("");
              }}
            />
          </div>
        </section>
      )}

      <div className="-mx-4 flex snap-x gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none] sm:mx-0 sm:grid sm:grid-cols-2 sm:overflow-visible sm:px-0 sm:pb-0 lg:grid-cols-4 xl:grid-cols-7">
        {(board?.stages || []).map((item) => {
          const selected = stage === item.key;
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => chooseStage(item.key)}
              className={`min-w-[7.5rem] shrink-0 snap-start rounded-2xl border px-3 py-2.5 text-left transition active:scale-95 sm:min-w-0 sm:py-3 ${selected ? "border-pine bg-pine/10 shadow-card" : "border-line bg-card hover:border-pine/40"}`}
            >
              <span className="block text-xs uppercase tracking-wide text-ink/50">{item.label}</span>
              <span className="mt-1 block font-serif text-2xl">{item.count ?? 0}</span>
            </button>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {(
          [
            ["active", "In progress"],
            ["closed", "Ended"],
            ["all", "All history"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => {
              setScope(key);
              setStage("");
            }}
            className={`rounded-full px-3 py-1 text-sm ${!stage && scope === key ? "bg-night text-white" : "bg-card text-ink/70 ring-1 ring-line"}`}
          >
            {label}
          </button>
        ))}
        <span className="text-sm text-ink/55">
          {board ? `${board.active} in progress · ${board.total} ever submitted` : ""}
        </span>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search by name, email, job code, title, or tag" aria-label="Search submissions" className="min-w-0 flex-1" />
        <TagSelect
          value={tag}
          options={[...catalog, ...(board?.submissions || []).flatMap((row) => [...(row.job.tags || []), ...(row.candidate.tags || [])])]}
          onChange={setTag}
          label="Prime or tag"
        />
      </div>
      {error && <p className="text-sm text-red-700">{error}</p>}

      {sameJob && rows.length > 1 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-ink/65">
            Everyone in this list is for <span className="font-mono text-pine">{rows[0].job.requisition_code}</span>.
          </p>
          <Button asChild size="sm">
            <Link href={reviewHref(rows[0].job.requisition_code, undefined, rows.map((row) => row.candidate.id))}>
              Review {Math.min(rows.length, 25)}
              {rows.length > 25 ? " of these" : ""}
            </Link>
          </Button>
          <CopyJobLink code={rows[0].job.requisition_code} title={rows[0].job.title} location={rows[0].job.location} />
        </div>
      )}

      <div className="overflow-hidden panel">
        {board && rows.length === 0 && (
          <p className="px-4 py-10 text-sm text-ink/65">
            {query ? "No submission matches that search." : "Nothing in this view. Submit someone from a job, or switch to All history."}
          </p>
        )}
        <ul className="divide-y divide-line">
          {rows.map((row) => (
            <li key={row.id} className="flex flex-wrap items-center justify-between gap-4 px-4 py-4 transition hover:bg-desk/70">
              <div className="min-w-0 flex-1">
                <Link href={`/admin/submissions/${row.id}`} className="block truncate font-medium hover:text-pine">
                  {personName(row.candidate)}
                </Link>
                <span className="mt-0.5 block truncate text-sm text-ink/65">
                  <span className="font-mono text-pine">{row.job.requisition_code}</span> · {row.job.title || "Untitled job"} · {row.job.location || "No city"}
                </span>
                <span className="mt-1 flex flex-wrap gap-1">
                  <TagChips tags={row.job.tags} />
                  <TagChips tags={row.candidate.tags} />
                </span>
                <span className="mt-1 block text-xs text-ink/50">
                  Updated {when(row.updated_at)}
                  {row.comment_count ? ` · ${row.comment_count} ${row.comment_count === 1 ? "comment" : "comments"}` : ""}
                </span>
                <span className="mt-2 flex w-full flex-wrap items-center gap-2">
                  <Button asChild size="sm">
                    <Link href={reviewHref(row.job.requisition_code, row.candidate.id)}>Review</Link>
                  </Button>
                  <CopyJobLink code={row.job.requisition_code} title={row.job.title} location={row.job.location} />
                  <Link href={resumeUpdateHref(row.job.requisition_code, row.candidate.id)} className="text-sm text-pine hover:underline">
                    Update résumé
                  </Link>
                  <ComposeMail
                    className="text-sm text-pine hover:underline"
                    person={{
                      id: row.candidate.id,
                      full_name: row.candidate.full_name,
                      email: row.candidate.email,
                      mandatory_pct: null,
                      meets_bar: false,
                    }}
                    job={row.job}
                  />
                  <ComposeManagerMail
                    className="text-sm text-pine hover:underline"
                    person={{ id: row.candidate.id, full_name: row.candidate.full_name, location: row.candidate.location }}
                    job={row.job}
                  />
                  <Link href={`/admin/submissions/${row.id}`} className="text-sm text-pine hover:underline">
                    Edit
                  </Link>
                  {canDelete && confirmId !== row.id && (
                    <Button type="button" size="sm" variant="danger" onClick={() => setConfirmId(row.id)}>
                      Delete
                    </Button>
                  )}
                </span>
                {canDelete && confirmId === row.id && (
                  <span className="mt-2 flex w-full flex-wrap items-center gap-2 text-sm">
                    <span>Delete this submission? The stage history and comments go with it. {personName(row.candidate)} stays on file.</span>
                    <Button type="button" size="sm" variant="danger" disabled={deleting} onClick={() => void removeSubmission(row.id)}>
                      {deleting ? "Deleting…" : "Delete permanently"}
                    </Button>
                    <Button type="button" size="sm" variant="outline" disabled={deleting} onClick={() => setConfirmId(null)}>
                      Cancel
                    </Button>
                  </span>
                )}
              </div>
              <span className="flex flex-wrap items-center justify-end gap-3">
                {canBurden && row.burden_summary && <BurdenChip summary={row.burden_summary} />}
                <span className="text-sm text-ink/70">{money(row.salary_usd)}</span>
                <StageBadge stage={row.stage} label={row.stage_label} />
              </span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
