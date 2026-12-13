"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { BackButton } from "@/components/back-button";
import { TagChips } from "@/components/tags";
import { ComposeMail, ComposeManagerMail } from "@/components/compose-email";
import { CopyJobLink } from "@/components/copy-job-link";
import { BurdenCalculator } from "@/components/burden/burden-calculator";
import { BurdenChip } from "@/components/burden/burden-chip";
import type { BurdenInputs, SavedBurden } from "@/lib/burden";
import { CommentThread } from "@/components/comment-thread";
import { useCan, useDesk } from "@/lib/desk";
import { StageBadge } from "@/components/stage-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  errorMessage,
  eventSentence,
  money,
  parseSalary,
  personName,
  resumeFileUrl,
  resumeUpdateHref,
  reviewHref,
  whenExact,
  type ApplicationProfile,
  type SiteApplication,
  type StageInfo,
  type SubmissionDetail,
} from "@/lib/pipeline";

function experienceText(application: SiteApplication): string {
  const months = application.profile?.months_experience;
  if (months) return `${application.years_experience} years, ${months} months`;
  return `${application.years_experience} years`;
}

function ApplicationProfileView({ profile }: { profile?: ApplicationProfile | null }) {
  if (!profile || (!profile.sites?.length && !profile.interview_window && !profile.degrees?.length && !profile.programs && !profile.heard_label)) {
    return null;
  }
  const heard = profile.heard_label ? profile.heard_label + (profile.referrer ? ` (${profile.referrer})` : "") : "";
  return (
    <>
      {profile.sites && profile.sites.length > 0 && (
        <div className="sm:col-span-2">
          <dt className="text-ink/45">Where they can work</dt>
          <dd>
            {profile.sites.join(", ")}
            {profile.hybrid ? " · hybrid week" : ""}
            {profile.similar_roles ? " · open to similar roles" : ""}
          </dd>
        </div>
      )}
      {profile.interview_window && (
        <div>
          <dt className="text-ink/45">Interview window</dt>
          <dd>{profile.interview_window}</dd>
        </div>
      )}
      {heard && (
        <div>
          <dt className="text-ink/45">How they heard</dt>
          <dd>{heard}</dd>
        </div>
      )}
      {profile.programs && (
        <div className="sm:col-span-2">
          <dt className="text-ink/45">Programs</dt>
          <dd>{profile.programs}</dd>
        </div>
      )}
      {profile.degrees && profile.degrees.length > 0 && (
        <div className="sm:col-span-2">
          <dt className="text-ink/45">Degrees</dt>
          <dd>
            {profile.degrees.map((item) => (
              <span key={`${item.level}-${item.school}-${item.year}`} className="block">
                {item.label} in {item.name}, {item.school}, {item.year}
              </span>
            ))}
          </dd>
        </div>
      )}
    </>
  );
}

function summaryOf(saved: SavedBurden) {
  if (!saved.saved || !saved.result) return null;
  const billing = saved.result.billing;
  return {
    bill_rate: billing.bill_rate,
    cost_hourly: saved.result.cost.hourly,
    profit_hourly: billing.profit_hourly,
    margin_pct: billing.margin_pct,
    status: billing.status,
  };
}

export default function SubmissionPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const id = params.id;
  const desk = useDesk();
  const canDelete = useCan("delete");
  const canBurden = useCan("burden");
  const [row, setRow] = useState<SubmissionDetail | null>(null);
  const [stages, setStages] = useState<StageInfo[]>([]);
  const [salary, setSalary] = useState("");
  const [salaryNote, setSalaryNote] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"stage" | "salary" | "delete" | null>(null);
  const [error, setError] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const load = useCallback(() => {
    fetch(`/api/admin/submissions/${id}`).then(async (response) => {
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setError("That submission is not on file.");
        return;
      }
      const data = (await response.json()) as SubmissionDetail;
      setRow(data);
      setSalary(data.salary_usd ? String(data.salary_usd) : "");
      setSalaryNote(data.salary_note || "");
      setError("");
    });
    fetch("/api/admin/pipeline/stages").then(async (response) => {
      if (response.ok) {
        const data = await response.json();
        setStages(data.stages || []);
      }
    });
  }, [id, router]);

  useEffect(() => {
    load();
  }, [load]);

  async function move(stage: string) {
    if (!row || busy || stage === row.stage) return;
    setBusy("stage");
    setError("");
    try {
      const response = await fetch(`/api/admin/submissions/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stage, note: reason.trim() || null }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(errorMessage(data, "The stage was not changed."));
        return;
      }
      setRow(data);
      setReason("");
    } catch {
      setError("The stage was not changed.");
    } finally {
      setBusy(null);
    }
  }

  async function saveSalary(event: FormEvent) {
    event.preventDefault();
    if (!row || busy) return;
    const amount = parseSalary(salary);
    if (amount === "invalid") {
      setError("Enter a yearly salary in dollars, or clear the field.");
      return;
    }
    const nextNote = salaryNote.trim() || null;
    if (amount === row.salary_usd && nextNote === (row.salary_note || null) && !reason.trim()) {
      setError("That salary is already on file.");
      return;
    }
    setBusy("salary");
    setError("");
    try {
      const response = await fetch(`/api/admin/submissions/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          salary_usd: amount,
          salary_note: salaryNote.trim() || null,
          note: reason.trim() || null,
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(errorMessage(data, "The salary was not saved."));
        return;
      }
      setRow(data);
      setReason("");
    } catch {
      setError("The salary was not saved.");
    } finally {
      setBusy(null);
    }
  }

  async function comment(method: string, path: string, body?: string) {
    const response = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify({ body }) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) {
      router.push("/admin/login");
      throw new Error("Sign in required.");
    }
    if (!response.ok) throw new Error(errorMessage(data, "The comment was not saved."));
    load();
  }

  async function burden(method: "PUT" | "DELETE", inputs?: BurdenInputs): Promise<SavedBurden> {
    const response = await fetch(`/api/admin/submissions/${id}/burden`, {
      method,
      headers: inputs ? { "Content-Type": "application/json" } : undefined,
      body: inputs ? JSON.stringify(inputs) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) {
      router.push("/admin/login");
      throw new Error("Sign in required.");
    }
    if (!response.ok) throw new Error(errorMessage(data, "The calculation was not saved."));
    const saved = data as SavedBurden;
    setRow((current) => (current ? { ...current, burden: saved, burden_summary: summaryOf(saved) } : current));
    return saved;
  }

  async function remove() {
    setBusy("delete");
    const response = await fetch(`/api/admin/submissions/${id}`, { method: "DELETE" });
    if (response.ok) {
      router.push("/admin/pipeline");
      return;
    }
    setBusy(null);
    setError("The submission was not removed.");
  }

  if (error && !row) return <p className="text-sm text-red-700">{error}</p>;
  if (!row) return <p className="text-sm">Loading submission…</p>;

  const byKey = Object.fromEntries(stages.map((stage) => [stage.key, stage]));
  const flow = row.flow.map((key) => byKey[key]).filter(Boolean);
  const exits = row.exits.map((key) => byKey[key]).filter(Boolean);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <div className="flex items-center gap-4">
          <BackButton fallback="/admin/pipeline" />
          <Link href="/admin/pipeline" className="text-sm text-pine underline">
            Pipeline
          </Link>
        </div>
        <div className="mt-3 flex flex-col gap-3">
          <div>
            <p className="text-sm text-ink/60">
              <Link href={`/admin/candidates/${row.candidate.id}`} className="text-pine underline">
                {personName(row.candidate)}
              </Link>
              {" · "}
              <Link href={`/admin/jobs/${row.job.requisition_code}#submissions`} className="text-pine underline">
                <span className="font-mono">{row.job.requisition_code}</span> {row.job.title}
              </Link>
            </p>
            <h1 className="page-title mt-1">{personName(row.candidate)}</h1>
            <p className="text-sm text-ink/65">
              {row.job.location || "No city"} · submitted {whenExact(row.created_at)}
            </p>
            <p className="mt-2 flex flex-wrap gap-1">
              <TagChips tags={row.candidate.tags} />
              <TagChips tags={row.job.tags} />
            </p>
          </div>
          <div className="flex w-full flex-wrap items-center gap-2">
            <Button asChild size="sm">
              <Link href={reviewHref(row.job.requisition_code, row.candidate.id)}>Review</Link>
            </Button>
            <CopyJobLink code={row.job.requisition_code} title={row.job.title} location={row.job.location} />
            <ComposeMail
              className="text-sm font-medium text-pine hover:underline"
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
              className="text-sm font-medium text-pine hover:underline"
              person={{ id: row.candidate.id, full_name: row.candidate.full_name, location: row.candidate.location }}
              job={row.job}
            />
            <Button asChild size="sm" variant="outline">
              <Link href={resumeUpdateHref(row.job.requisition_code, row.candidate.id)}>Update résumé</Link>
            </Button>
            {row.candidate.original_filename && (
              <Button asChild size="sm" variant="outline">
                <a href={resumeFileUrl(row.candidate.id, true)}>Download résumé</a>
              </Button>
            )}
            {canBurden && row.burden_summary && (
              <a href="#burden" className="transition hover:opacity-80">
                <BurdenChip summary={row.burden_summary} />
              </a>
            )}
            <StageBadge stage={row.stage} label={row.stage_label} />
          </div>
        </div>
      </div>

      {row.application && (
        <section className="panel p-4">
          <h2 className="font-serif text-xl">Careers-site application</h2>
          <p className="page-lead">Sent by the candidate. It does not replace the stage you set here.</p>
          <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-ink/45">Contact</dt>
              <dd>
                {row.application.full_name}
                <br />
                {row.application.email} · {row.application.phone}
                <br />
                {row.application.location}
              </dd>
            </div>
            <div>
              <dt className="text-ink/45">Offer they asked for</dt>
              <dd>
                {money(row.application.salary_usd)} · start {row.application.start_on} · {experienceText(row.application)}
              </dd>
            </div>
            <div>
              <dt className="text-ink/45">Clearance attested</dt>
              <dd>
                {row.application.fsp ? "TS/SCI with Full Scope Polygraph" : "Did not attest FSP"}
                {row.application.last_tssci_on ? ` · last TS/SCI ${row.application.last_tssci_on}` : ""}
                {row.application.last_fsp_on ? ` · last FSP ${row.application.last_fsp_on}` : ""}
                {row.application.profile?.cleared_recently === "yes" ? " · worked under it in the last two years" : ""}
                {row.application.profile?.cleared_recently === "no" ? " · has not worked under it in the last two years" : ""}
              </dd>
            </div>
            <ApplicationProfileView profile={row.application.profile} />
            {row.application.note && (
              <div>
                <dt className="text-ink/45">Note</dt>
                <dd>{row.application.note}</dd>
              </div>
            )}
          </dl>
          {(row.application.requirement_justifications || []).length > 0 && (
            <div className="mt-4">
              <h3 className="text-sm font-medium">Justifications they wrote</h3>
              <ul className="mt-2 flex flex-col gap-3">
                {row.application.requirement_justifications?.map((item) => (
                  <li key={item.line} className="rounded-xl border border-line px-3 py-2 text-sm">
                    <p className="text-xs uppercase tracking-wide text-ink/45">{item.kind || "Requirement"}</p>
                    <p className="mt-1 font-medium">{item.line}</p>
                    <p className="mt-1 leading-6 text-ink/80">{item.justification}</p>
                  </li>
                ))}
              </ul>
              <Link
                href={`/admin/resume-update?job=${encodeURIComponent(row.job.requisition_code)}&candidate=${row.candidate.id}`}
                className="mt-3 inline-block text-sm text-pine hover:underline"
              >
                Open these on Update résumé
              </Link>
            </div>
          )}
        </section>
      )}

      <section className="panel p-4">
        <h2 className="font-serif text-xl">Stage</h2>
        <p className="page-lead">{byKey[row.stage]?.detail || "Choose the stage this submission is in now."}</p>
        <ol className="mt-4 grid gap-2 sm:grid-cols-5">
          {flow.map((stage, index) => {
            const current = stage.key === row.stage;
            return (
              <li key={stage.key}>
                <button
                  type="button"
                  disabled={busy === "stage" || current}
                  onClick={() => move(stage.key)}
                  className={`flex h-full w-full flex-col rounded-xl border px-3 py-3 text-left transition ${current ? "border-pine bg-pine/10" : "border-line hover:border-pine/40"}`}
                >
                  <span className="text-[11px] uppercase tracking-wide text-ink/45">Step {index + 1}</span>
                  <span className="mt-1 text-sm font-medium">{stage.label}</span>
                </button>
              </li>
            );
          })}
        </ol>
        <div className="mt-3 flex flex-wrap gap-2">
          {exits.map((stage) => (
            <Button key={stage.key} type="button" variant={stage.key === "rejected" ? "danger" : "outline"} size="sm" disabled={busy === "stage" || row.stage === stage.key} onClick={() => move(stage.key)}>
              {stage.label}
            </Button>
          ))}
        </div>
        <label className="mt-4 block text-sm">
          Why this change? Saved on the history.
          <textarea value={reason} onChange={(event) => setReason(event.target.value)} rows={2} className="field mt-1" placeholder="Client asked for a Thursday panel" />
        </label>
        {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
      </section>

      <form onSubmit={saveSalary} className="panel p-4">
        <h2 className="font-serif text-xl">Salary for this job</h2>
        <p className="page-lead">Yearly dollars for {row.job.requisition_code}. It stays with this submission, not with the person’s other jobs.</p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label className="text-sm">
            Yearly salary
            <Input value={salary} onChange={(event) => setSalary(event.target.value)} placeholder="165000" className="mt-1" inputMode="numeric" />
          </label>
          <label className="text-sm">
            Note
            <Input value={salaryNote} onChange={(event) => setSalaryNote(event.target.value)} placeholder="W2, negotiable to 180" className="mt-1" />
          </label>
        </div>
        <p className="mt-2 text-sm text-ink/60">On file: {money(row.salary_usd)}{row.salary_note ? ` · ${row.salary_note}` : ""}</p>
        <Button type="submit" className="mt-3" disabled={busy === "salary" || busy === "stage"}>
          {busy === "salary" ? "Saving…" : "Save salary"}
        </Button>
      </form>

      {canBurden && row.burden && (
        <section id="burden" className="scroll-mt-4">
          <h2 className="font-serif text-2xl">Burden and profit</h2>
          <p className="page-lead">
            What {personName(row.candidate)} costs the company for {row.job.requisition_code}, and the profit or loss at the candidate hourly rate.
            {!row.burden.saved && row.burden.inputs.salary ? ` Started from the ${row.salary_usd ? "salary on file" : "salary they asked for"}.` : ""}
          </p>
          <div className="mt-4">
            <BurdenCalculator
              key={`burden-${row.salary_usd ?? "none"}`}
              initial={row.burden.inputs}
              initialResult={row.burden.result}
              saved={row.burden.saved}
              savedAt={row.burden.saved_at}
              subject={`${personName(row.candidate)} · ${row.job.requisition_code} ${row.job.title || ""}`.trim()}
              onSave={(inputs) => burden("PUT", inputs)}
              onClear={() => burden("DELETE")}
            />
          </div>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <CommentThread
          comments={row.comments}
          heading="Comments"
          hint="Notes about this submission. Editing a comment does not rewrite the stage history."
          empty="No comments on this submission yet."
          onCreate={(body) => comment("POST", `/api/admin/submissions/${id}/comments`, body)}
          onEdit={(commentId, body) => comment("PATCH", `/api/admin/submissions/${id}/comments/${commentId}`, body)}
          onDelete={canDelete ? (commentId) => comment("DELETE", `/api/admin/submissions/${id}/comments/${commentId}`) : undefined}
        />
        <section className="panel p-4">
          <h2 className="font-serif text-xl">History</h2>
          <ol className="mt-3 flex flex-col gap-3">
            {[...row.events].reverse().map((event) => (
              <li key={event.id} className="border-l-2 border-pine/30 pl-3">
                <p className="text-sm">{eventSentence(event)}</p>
                {event.body && <p className="mt-1 text-sm text-ink/70">{event.body}</p>}
                <p className="mt-1 text-xs text-ink/45">{whenExact(event.at)}</p>
              </li>
            ))}
          </ol>
        </section>
      </div>

      {canDelete ? (
      <section className="rounded-2xl border border-red-200 bg-red-50/40 p-4">
        <h2 className="font-serif text-lg text-red-900">Remove this record</h2>
        <p className="mt-1 max-w-2xl text-sm text-red-900/80">
          Withdraw keeps the history. Delete is for a submission that should never have been created. The stage history and comments go with it.
        </p>
        {confirmDelete ? (
          <div className="mt-3 flex gap-2">
            <Button type="button" variant="danger" disabled={busy === "delete"} onClick={remove}>
              Delete permanently
            </Button>
            <Button type="button" variant="outline" onClick={() => setConfirmDelete(false)}>
              Cancel
            </Button>
          </div>
        ) : (
          <Button type="button" variant="danger" className="mt-3" onClick={() => setConfirmDelete(true)}>
            Delete submission
          </Button>
        )}
      </section>
      ) : (
        desk.ready && (
          <p className="text-sm text-ink/55">
            Wrong submission? Move it to Withdrawn to keep the history, or ask an admin to delete it.
          </p>
        )
      )}
    </div>
  );
}
