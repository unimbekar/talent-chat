"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";

import { ComposeMail, ComposeManagerMail } from "@/components/compose-email";
import { SubmissionForm } from "@/components/submission-form";
import { StageBadge } from "@/components/stage-badge";
import { Button } from "@/components/ui/button";
import { useCan } from "@/lib/desk";
import { errorMessage, money, personName, reviewHref, when, type SubmissionCard } from "@/lib/pipeline";

export type SubmissionIndex = Record<string, { id: string; label: string }>;

export function JobSubmissions({
  code,
  reload,
  onIndex,
}: {
  code: string;
  reload: number;
  onIndex: (index: SubmissionIndex) => void;
}) {
  const canDelete = useCan("delete");
  const [rows, setRows] = useState<SubmissionCard[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const onIndexRef = useRef(onIndex);
  onIndexRef.current = onIndex;

  const load = useCallback(() => {
    fetch(`/api/admin/jobs/${encodeURIComponent(code)}/submissions`).then(async (response) => {
      if (!response.ok) {
        setError("Submissions for this job could not be loaded.");
        setLoaded(true);
        return;
      }
      const data = await response.json();
      const submissions = (data.submissions || []) as SubmissionCard[];
      setRows(submissions);
      setLoaded(true);
      setError("");
      const index: SubmissionIndex = {};
      for (const row of submissions) index[row.candidate.id] = { id: row.id, label: row.stage_label };
      onIndexRef.current(index);
    });
  }, [code]);

  useEffect(() => {
    setLoaded(false);
    load();
  }, [load, reload]);

  async function remove(id: string) {
    setDeleting(true);
    setError("");
    try {
      const response = await fetch(`/api/admin/submissions/${id}`, { method: "DELETE" });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(errorMessage(data, "The submission was not deleted."));
        return;
      }
      setConfirmId(null);
      load();
    } catch {
      setError("The submission was not deleted.");
    } finally {
      setDeleting(false);
    }
  }

  const active = rows.filter((row) => row.stage !== "rejected" && row.stage !== "withdrawn").length;

  return (
    <section id="submissions" className="scroll-mt-6 panel p-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="font-serif text-xl">Submissions</h2>
          <p className="page-lead">
            {!loaded
              ? "Loading the people sent for this job."
              : rows.length === 0
                ? "No one has been submitted for this job yet."
                : `${rows.length} submitted · ${active} still in progress. Rejected and withdrawn stay in the history.`}
          </p>
        </div>
        <button type="button" className="text-sm text-pine underline" onClick={() => setOpen((value) => !value)}>
          {open ? "Hide form" : "Submit a candidate"}
        </button>
      </div>
      {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
      {open && (
        <div className="mt-4 rounded-xl border border-line bg-desk/50 p-4">
          <SubmissionForm jobCode={code} onCreated={load} />
        </div>
      )}
      <ul className="mt-4 flex flex-col gap-2">
        {rows.map((row) => (
          <li key={row.id} className="rounded-xl border border-line px-3 py-3 transition hover:border-pine/40 hover:bg-desk/40">
            <div className="flex flex-wrap items-center gap-3">
              <Link href={`/admin/submissions/${row.id}`} className="min-w-0 flex-1 basis-48">
                <span className="block text-sm font-medium hover:text-pine">{personName(row.candidate)}</span>
                <span className="block text-xs text-ink/60">
                  {row.candidate.email || "No email"} · {row.candidate.location || "No location"} · {when(row.updated_at)}
                </span>
              </Link>
              <span className="text-sm text-ink/70">{money(row.salary_usd)}</span>
              <StageBadge stage={row.stage} label={row.stage_label} />
              <Button asChild size="sm">
                <Link href={reviewHref(code, row.candidate.id)}>Review</Link>
              </Button>
              <ComposeMail
                className="text-sm font-medium text-pine hover:underline"
                person={{
                  id: row.candidate.id,
                  full_name: row.candidate.full_name,
                  email: row.candidate.email,
                  mandatory_pct: null,
                  meets_bar: false,
                }}
                job={{ requisition_code: code, title: null, location: null }}
              />
              <ComposeManagerMail
                className="text-sm font-medium text-pine hover:underline"
                person={{ id: row.candidate.id, full_name: row.candidate.full_name, location: row.candidate.location }}
                job={{ requisition_code: code, title: null, location: null }}
              />
              <Link href={`/admin/submissions/${row.id}`} className="text-sm font-medium text-pine hover:underline">
                Edit
              </Link>
              {canDelete && confirmId !== row.id && (
                <Button type="button" size="sm" variant="danger" onClick={() => setConfirmId(row.id)}>
                  Delete
                </Button>
              )}
            </div>
            {canDelete && confirmId === row.id && (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
                <span>Delete this submission? The stage history and comments go with it. {personName(row.candidate)} stays on file.</span>
                <Button type="button" size="sm" variant="danger" disabled={deleting} onClick={() => void remove(row.id)}>
                  {deleting ? "Deleting…" : "Delete permanently"}
                </Button>
                <Button type="button" size="sm" variant="outline" disabled={deleting} onClick={() => setConfirmId(null)}>
                  Cancel
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
