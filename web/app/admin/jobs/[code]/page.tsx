"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { ComposeEmail, ComposeManagerMail, MAIL_ACTION } from "@/components/compose-email";
import { TagChips, TagEditor, TagSelect, hasTag, useTagCatalog } from "@/components/tags";
import { JobSubmissions, type SubmissionIndex } from "@/components/job-submissions";
import { LinkedInSource } from "@/components/linkedin-source";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { BackButton } from "@/components/back-button";
import { CandidateMailBar, copyText, listedEmails, selectedEmails, shown } from "@/components/candidate-mail";
import { Check, Copy, Download } from "lucide-react";
import { ProposalDeadline } from "@/components/proposal-deadline";
import { formatDeadline } from "@/lib/role-status";
import { candidateJobUrl, copyRich, postingBlocks, postingEmail } from "@/lib/posting";
import { CopyJobLink } from "@/components/copy-job-link";
import { CopyMissingRequirements } from "@/components/copy-missing";

import { downloadCsv, percent } from "@/lib/csv";
import { useCan } from "@/lib/desk";
import { readCache, writeCache } from "@/lib/page-cache";
import { outreachBody, outreachSubject } from "@/lib/outreach";
import { errorMessage, resumeFileUrl, reviewHref } from "@/lib/pipeline";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

type JobCandidate = {
  id: string;
  full_name: string | null;
  original_filename: string | null;
  has_file?: boolean;
  email: string | null;
  location: string | null;
  mandatory_pct: number | null;
  mandatory_hit: number;
  mandatory_partly?: number;
  desired_partly?: number;
  mandatory_total: number;
  desired_pct: number | null;
  desired_hit: number;
  desired_total: number;
  meets_bar: boolean;
  matched_lines?: string[];
  tags?: string[];
};

type JobDetail = {
  requisition_code: string;
  external_req: string | null;
  funding: string | null;
  proposal_deadline?: string | null;
  title: string | null;
  location: string | null;
  status: string;
  close_note: string | null;
  archived_at?: string | null;
  description_source: string;
  description_text: string | null;
  posting_paragraphs?: string[];
  description_note: string | null;
  needs_review: boolean;
  must_have_skills: string[];
  nice_to_have_skills: string[];
  must_have_quotes: string[];
  nice_to_have_quotes: string[];
  clearance_required: string | null;
  polygraph_required: string | null;
  source_url: string | null;
  tags?: string[];
};

export default function JobDetailPage() {
  const params = useParams<{ code: string }>();
  const router = useRouter();
  const canEdit = useCan("edit_jobs");
  const canDelete = useCan("delete");
  const catalog = useTagCatalog();
  const [candidateTag, setCandidateTag] = useState("");
  const code = decodeURIComponent(params.code);
  const [job, setJob] = useState<JobDetail | null>(null);
  const [location, setLocation] = useState("");
  const [clearance, setClearance] = useState("");
  const [must, setMust] = useState<string[]>([]);
  const [desired, setDesired] = useState<string[]>([]);
  const [replacement, setReplacement] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [candidates, setCandidates] = useState<JobCandidate[]>([]);
  const [candidatesLoaded, setCandidatesLoaded] = useState(false);
  const [reading, setReading] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [copiedSel, setCopiedSel] = useState(false);
  const [copiedAll, setCopiedAll] = useState(false);
  const [copyNote, setCopyNote] = useState("");
  const [closeNote, setCloseNote] = useState("");
  const [closing, setClosing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmCandidate, setConfirmCandidate] = useState<string | null>(null);
  const [deletingCandidate, setDeletingCandidate] = useState(false);
  const [copiedPosting, setCopiedPosting] = useState(false);
  const [submitted, setSubmitted] = useState<SubmissionIndex>({});
  const [submissionReload, setSubmissionReload] = useState(0);
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [composeId, setComposeId] = useState<string | null>(null);
  const [mailSubject, setMailSubject] = useState("");
  const [mailBody, setMailBody] = useState("");

  useEffect(() => {
    function showJob(data: JobDetail) {
      setJob(data);
      setLocation(data.location || "");
      setClearance(data.clearance_required || "");
      setMust(postedSkills(data.must_have_quotes, data.must_have_skills));
      setDesired(postedSkills(data.nice_to_have_quotes, data.nice_to_have_skills));
      setReplacement(adminDescription(data));
    }
    const savedJob = readCache<JobDetail>(`talent-job:${code}`);
    if (savedJob) showJob(savedJob);
    const fresh = new URLSearchParams(window.location.search).get("fresh") === "1";
    const savedCandidates = fresh ? null : readCache<JobCandidate[]>(`talent-job-candidates-v3:${code}`);
    if (savedCandidates) {
      setCandidates(savedCandidates);
      setCandidatesLoaded(true);
    } else if (fresh) {
      setCandidates([]);
      setCandidatesLoaded(false);
    }
    fetch(`/api/admin/jobs/${code}`).then(async (response) => {
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setError("Job not found.");
        return;
      }
      showJob((await response.json()) as JobDetail);
    });
    void findCandidates(fresh);
  }, [code, router]);

  async function findCandidates(fresh = true) {
    if (fresh) {
      setCandidatesLoaded(false);
      setCandidates([]);
      setReading(0);
    }
    const response = await fetch(`/api/admin/jobs/${code}/candidates`, { cache: "no-store" });
    if (response.status === 401) {
      router.push("/admin/login");
      return;
    }
    if (!response.ok) return;
    const data = await response.json();
    setCandidates(data.candidates || []);
    setReading(data.reading || 0);
    setCandidatesLoaded(true);
    writeCache(`talent-job-candidates-v3:${code}`, data.candidates || []);
  }

  useEffect(() => {
    if (!reading) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      fetch(`/api/admin/jobs/${code}/candidates`, { cache: "no-store" })
        .then(async (response) => {
          if (cancelled) return;
          if (!response.ok) {
            setCandidates((current) => [...current]);
            return;
          }
          const data = await response.json();
          if (cancelled) return;
          setCandidates(data.candidates || []);
          setReading(data.reading || 0);
          writeCache(`talent-job-candidates-v3:${code}`, data.candidates || []);
        })
        .catch(() => {
          if (!cancelled) setCandidates((current) => [...current]);
        });
    }, 10000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [code, reading, candidates]);

  useEffect(() => {
    if (job) writeCache(`talent-job:${code}`, job);
  }, [job, code]);

  function toggle(id: string) {
    setCopiedSel(false);
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleAll() {
    setCopiedSel(false);
    const shown = candidates.filter((candidate) => hasTag(candidate.tags, candidateTag));
    setSelected(shown.every((candidate) => selected.has(candidate.id)) ? new Set() : new Set(shown.map((candidate) => candidate.id)));
  }

  function copySelected() {
    const list = selectedEmails(candidates, selected);
    const missing = candidates.filter((candidate) => selected.has(candidate.id) && !(candidate.email || "").includes("@")).length;
    setCopiedAll(false);
    setCopyNote(missing ? `${missing} selected ${missing === 1 ? "résumé has" : "résumés have"} no email, so ${missing === 1 ? "it was" : "they were"} left out.` : "");
    if (!list) return;
    copyText(list);
    setCopiedSel(true);
  }

  function copyAllShown() {
    const list = listedEmails(shownCandidates);
    const missing = shownCandidates.filter((candidate) => !(candidate.email || "").includes("@")).length;
    setCopiedSel(false);
    setCopyNote(missing ? `${missing} matching ${missing === 1 ? "résumé has" : "résumés have"} no email, so ${missing === 1 ? "it was" : "they were"} left out.` : "");
    if (!list) return;
    copyText(list);
    setCopiedAll(true);
  }

  async function deleteJob() {
    setClosing(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}`, { method: "DELETE" });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setMessage(typeof data.detail === "string" ? data.detail : "The job was not deleted.");
        return;
      }
      router.push("/admin/jobs");
    } catch {
      setMessage("The job was not deleted.");
      setClosing(false);
    }
  }

  async function reopenJob() {
    setClosing(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/reopen`, { method: "POST" });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setMessage(data.detail || "The job was not reopened.");
        return;
      }
      setJob(data);
      setMessage("Open again.");
    } catch {
      setMessage("The job was not reopened.");
    } finally {
      setClosing(false);
    }
  }

  async function archiveJob() {
    setClosing(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/archive`, { method: "POST" });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setMessage(data.detail || "The job was not archived.");
        return;
      }
      setJob(data);
      setMessage("Archived. It stays closed, and a later recrawl will not open it.");
    } catch {
      setMessage("The job was not archived.");
    } finally {
      setClosing(false);
    }
  }

  async function unarchiveJob() {
    setClosing(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/unarchive`, { method: "POST" });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setMessage(data.detail || "The job was not returned to the closed list.");
        return;
      }
      setJob(data);
      setMessage("Back on the closed list.");
    } catch {
      setMessage("The job was not returned to the closed list.");
    } finally {
      setClosing(false);
    }
  }

  async function closeJob(event: FormEvent) {
    event.preventDefault();
    setClosing(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/close`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note: closeNote }),
      });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setMessage(data.detail || "The job was not closed.");
        return;
      }
      setJob(data);
      setCloseNote("");
      setMessage("Closed. It is listed with the other closed jobs.");
    } catch {
      setMessage("The job was not closed.");
    } finally {
      setClosing(false);
    }
  }

  async function removeCandidate(candidateId: string) {
    setDeletingCandidate(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/resumes/${candidateId}`, { method: "DELETE" });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setMessage(errorMessage(data, "The candidate was not deleted."));
        return;
      }
      setCandidates((current) => current.filter((row) => row.id !== candidateId));
      setSelected((current) => {
        const next = new Set(current);
        next.delete(candidateId);
        return next;
      });
      setConfirmCandidate(null);
      setMessage("The candidate was deleted.");
    } catch {
      setMessage("The candidate was not deleted.");
    } finally {
      setDeletingCandidate(false);
    }
  }

  async function submitMatch(candidateId: string) {
    setSubmittingId(candidateId);
    setMessage("");
    try {
      const response = await fetch("/api/admin/submissions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ candidate_id: candidateId, requisition_code: code }),
      });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok && response.status !== 409) {
        const data = await response.json().catch(() => ({}));
        setMessage(data.detail?.message || data.detail || "The submission was not created.");
        return;
      }
      setSubmissionReload((value) => value + 1);
      setMessage("Submitted for this job.");
    } catch {
      setMessage("The submission was not created.");
    } finally {
      setSubmittingId(null);
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving || !job) return;
    const description = replacement.trim();
    const descriptionChanged = Boolean(description) && description !== adminDescription(job).trim();
    setSaving(true);
    setMessage("Saving…");
    try {
      const response = await fetch(`/api/admin/jobs/${code}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          location,
          clearance_required: clearance,
          must_have_quotes: must.map((skill) => skill.trim()).filter(Boolean),
          nice_to_have_quotes: desired.map((skill) => skill.trim()).filter(Boolean),
          description_text: descriptionChanged ? description : undefined,
        }),
      });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        const detail = await response.json().catch(() => null);
        setMessage(detail?.detail || detail?.message || "Save failed. Reload the page to see what was stored.");
        return;
      }
      const data = (await response.json()) as JobDetail;
      setJob(data);
      setMust(postedSkills(data.must_have_quotes, data.must_have_skills));
      setDesired(postedSkills(data.nice_to_have_quotes, data.nice_to_have_skills));
      setReplacement(adminDescription(data));
      setMessage(
        descriptionChanged
          ? `Saved ${code}. The description above now shows your text. The summary and search index update within a minute.`
          : `Saved ${code}.`,
      );
    } catch {
      setMessage("Save did not finish. Reload the page to see what was stored.");
    } finally {
      setSaving(false);
    }
  }

  if (error) {
    return <p className="text-sm text-red-700">{error}</p>;
  }
  if (!job) {
    return <p className="text-sm">Loading job…</p>;
  }

  const shownCandidates = candidates.filter((candidate) => hasTag(candidate.tags, candidateTag));

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex items-center gap-4">
            <BackButton fallback="/admin/jobs" />
            <Link href="/admin/jobs" className="text-sm text-pine underline">
              All jobs
            </Link>
          </div>
          <p className="mt-2 font-mono text-sm text-pine">
            {job.requisition_code}
            {job.external_req ? <span className="text-ink"> ({job.external_req})</span> : null}
          </p>
          <h1 className="page-title">{job.title}</h1>
          <p className="text-sm text-ink/70">
            {job.location} · {job.funding === "proposed" ? "Proposed" : "Funded"}
            {job.funding === "proposed" && job.proposal_deadline && !canEdit ? ` · due ${formatDeadline(job.proposal_deadline)}` : ""} · {job.status} ·{" "}
            {job.description_source}
          </p>
          {job.funding === "proposed" && canEdit && job.status !== "closed" && (
            <p className="mt-1 text-sm">
              <ProposalDeadline
                code={job.requisition_code}
                value={job.proposal_deadline || null}
                onSaved={(deadline) => setJob({ ...job, proposal_deadline: deadline })}
              />
            </p>
          )}
          <TagEditor kind="job" id={job.requisition_code} tags={job.tags || []} onChange={(tags) => setJob({ ...job, tags })} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" size="sm" onClick={() => void findCandidates(true)}>
            Find candidates
          </Button>
          <Button asChild size="sm" variant="outline">
            <Link href={reviewHref(job.requisition_code)}>Review candidates</Link>
          </Button>
          <CopyJobLink code={job.requisition_code} title={job.title} location={job.location} />
          {job.needs_review && <Badge>Needs review</Badge>}
        </div>
      </div>

      <section id="details" className="scroll-mt-6 panel p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-serif text-xl">Job details</h2>
            <p className="page-lead">The same description candidates read before they apply.</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              aria-label="Copy the job description for email"
              onClick={() => {
                const email = postingEmail({
                  title: job.title,
                  location: job.location,
                  code: job.requisition_code,
                  paragraphs: job.posting_paragraphs || [],
                  applyUrl: candidateJobUrl(job.requisition_code),
                });
                void copyRich(email.plain, email.html).then(() => setCopiedPosting(true));
              }}
            >
              {copiedPosting ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
              {copiedPosting ? "Copied" : "Copy for email"}
            </Button>
            <CopyJobLink code={job.requisition_code} title={job.title} location={job.location} />
          </div>
        </div>
        {job.description_note && <p className="mt-2 text-sm">{job.description_note}</p>}
        {(job.posting_paragraphs || []).length === 0 ? (
          <p className="mt-3 text-sm">No description on file.</p>
        ) : (
          <div className="mt-3 flex flex-col gap-2 text-sm leading-6">
            {postingBlocks(job.posting_paragraphs || []).map((block, index) =>
              block.kind === "heading" ? (
                <h3 key={index} className="mt-2 font-serif text-lg">
                  {block.text}
                </h3>
              ) : block.kind === "item" ? (
                <p key={index} className="pl-4 before:mr-2 before:content-['•']">
                  {block.text}
                </p>
              ) : (
                <p key={index}>{block.text}</p>
              )
            )}
          </div>
        )}
        {job.source_url && (
          <a className="mt-3 inline-block text-sm text-pine underline" href={job.source_url}>
            Source posting
          </a>
        )}
      </section>

      <LinkedInSource code={job.requisition_code} />

      {!canEdit && (
        <section className="panel p-4">
          <h2 className="font-serif text-xl">Requirements</h2>
          <p className="page-lead">What résumés are scored against. An admin edits these.</p>
          <dl className="mt-3 grid gap-4 text-sm sm:grid-cols-2">
            <ReadOnlyList label="Mandatory skills" items={must} />
            <ReadOnlyList label="Desired skills" items={desired} />
            <div>
              <dt className="text-ink/45">City</dt>
              <dd className="mt-1">{location || "Not set"}</dd>
            </div>
            <div>
              <dt className="text-ink/45">Clearance</dt>
              <dd className="mt-1">{clearance || "Not set"}</dd>
            </div>
          </dl>
        </section>
      )}

      {canEdit && (
        <form onSubmit={save} className="flex flex-col gap-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <SkillList label="Mandatory skills" skills={must} onChange={setMust} />
            <SkillList label="Desired skills" skills={desired} onChange={setDesired} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm">
              City
              <Input value={location} onChange={(event) => setLocation(event.target.value)} className="mt-1" />
            </label>
            <label className="text-sm">
              Clearance
              <Input value={clearance} onChange={(event) => setClearance(event.target.value)} className="mt-1" />
            </label>
          </div>
          <label className="text-sm">
            Internal description (replaces the careers-page text)
            <Textarea value={replacement} onChange={(event) => setReplacement(event.target.value)} rows={6} className="mt-1" />
          </label>
          <div className="flex items-center gap-3">
            <Button type="submit" disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </Button>
            {message && <p className="text-sm" role="status">{message}</p>}
          </div>
        </form>
      )}

      {!canEdit ? (
        job.status === "closed" && (
          <section className="panel p-4">
            <h2 className="font-serif text-xl">{job.archived_at ? "Archived" : "Closed"}</h2>
            <p className="mt-2 text-sm leading-6">{job.close_note || "No note was saved."}</p>
          </section>
        )
      ) : job.status !== "closed" ? (
        <form onSubmit={closeJob} className="panel p-4">
          <h2 className="font-serif text-xl">Close this job</h2>
          <p className="page-lead">It moves to the closed list on the jobs page. A later recrawl will not open it again.</p>
          <label className="mt-3 block text-sm">
            Why is it closing?
            <Textarea value={closeNote} onChange={(event) => setCloseNote(event.target.value)} rows={3} className="mt-1" required />
          </label>
          <Button type="submit" className="mt-3" disabled={closing}>
            {closing ? "Closing…" : "Close job"}
          </Button>
        </form>
      ) : (
        <section className="panel p-4">
          <h2 className="font-serif text-xl">{job.archived_at ? "Archived" : "Closed"}</h2>
          <p className="mt-2 text-sm leading-6">{job.close_note || "No note was saved."}</p>
          {job.archived_at && <p className="mt-2 text-sm text-ink/70">A recrawl will not open this job.</p>}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" disabled={closing} onClick={reopenJob}>
              {closing && !confirmDelete ? "Reopening…" : "Reopen job"}
            </Button>
            {job.archived_at ? (
              <Button type="button" variant="outline" disabled={closing} onClick={unarchiveJob}>
                Return to closed
              </Button>
            ) : (
              <Button type="button" variant="outline" disabled={closing} onClick={archiveJob}>
                Archive
              </Button>
            )}
            {canDelete &&
              (confirmDelete ? (
                <>
                  <span className="text-sm text-ink">
                    Delete {code}? Its submissions go with it. If the careers page still lists it, the next recrawl brings it back.
                  </span>
                  <Button type="button" variant="danger" disabled={closing} onClick={deleteJob}>
                    {closing ? "Deleting…" : "Delete permanently"}
                  </Button>
                  <Button type="button" variant="outline" disabled={closing} onClick={() => setConfirmDelete(false)}>
                    Cancel
                  </Button>
                </>
              ) : (
                <Button type="button" variant="danger" disabled={closing} onClick={() => setConfirmDelete(true)}>
                  Delete job
                </Button>
              ))}
          </div>
        </section>
      )}

      <JobSubmissions code={code} reload={submissionReload} onIndex={setSubmitted} />

      <section id="candidates" className="scroll-mt-6 panel p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="font-serif text-xl">Matching candidates</h2>
            <p className="page-lead">Every résumé with a technical skill match for this job, strongest first. A strong match covers at least 90%.</p>
          </div>
          <TagSelect
            value={candidateTag}
            options={[...catalog, ...candidates.flatMap((candidate) => candidate.tags || [])]}
            onChange={setCandidateTag}
            label="Candidate tag"
          />
        </div>
        {listedEmails(shownCandidates) && (
          <button
            type="button"
            className="mt-3 text-sm text-pine underline"
            onClick={copyAllShown}
          >
            {copiedAll ? "Copied" : "Copy emails"}
          </button>
        )}
        <CandidateMailBar
          total={shownCandidates.length}
          selectedCount={selected.size}
          allSelected={shownCandidates.length > 0 && shownCandidates.every((candidate) => selected.has(candidate.id))}
          onToggleAll={toggleAll}
          onCopy={copySelected}
          copied={copiedSel}
          note={copyNote}
        />
        <div className="mt-2 flex flex-wrap gap-2">
          {selected.size > 0 && (
            <Button
              type="button"
              size="sm"
              onClick={() => router.push(`/admin/review?job=${job.requisition_code}&candidates=${[...selected].join(",")}`)}
            >
              Review {selected.size} selected
            </Button>
          )}
          {candidates.length > 0 && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() =>
                downloadCsv(
                  `matches-${job.requisition_code}.csv`,
                  ["Name", "Email", "Location", "Mandatory", "Desired", "Strong match", "File"],
                  shownCandidates.map((candidate) => [
                    candidate.full_name,
                    candidate.email,
                    candidate.location,
                    percent(candidate.mandatory_pct),
                    percent(candidate.desired_pct),
                    candidate.meets_bar ? "yes" : "no",
                    candidate.original_filename,
                  ]),
                )
              }
            >
              <Download /> Export CSV
            </Button>
          )}
        </div>
        <div className="mt-3 flex flex-col gap-2">
          {!candidatesLoaded && <p className="text-sm text-ink/60">Searching every résumé against this job…</p>}
          {reading > 0 && (
            <p className="text-sm text-ink/70">
              The local model is still reading {reading} {reading === 1 ? "résumé" : "résumés"} for this job. Matches appear here as they finish.
            </p>
          )}
          {candidatesLoaded && shownCandidates.length === 0 && !reading && (
            <p className="text-sm text-ink/60">
              {candidateTag ? "No matching résumé has that tag." : "No résumé has a technical skill match for this job."}
            </p>
          )}
          {shownCandidates.map((candidate) => {
            const existing = submitted[candidate.id];
            return (
            <article key={candidate.id} className={`flex flex-col gap-3 rounded-xl border px-4 py-4 ${candidate.meets_bar ? "border-pine" : "border-line"}`}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-3">
                  <input
                    type="checkbox"
                    className="mt-1"
                    aria-label={`Select ${candidate.full_name || "candidate"}`}
                    checked={selected.has(candidate.id)}
                    onChange={() => toggle(candidate.id)}
                  />
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2 truncate text-sm font-medium">
                      {candidate.full_name || "Unnamed résumé"}
                      <TagChips tags={candidate.tags} />
                    </p>
                    <p className="truncate text-xs text-ink/60">{candidate.original_filename || "No file name"}</p>
                    <p className="mt-1 text-xs text-ink/80">Email: {shown(candidate.email)}</p>
                    <p className="text-xs text-ink/80">Location: {shown(candidate.location)}</p>
                  </div>
                </div>
                <div className="flex min-w-0 flex-1 flex-col items-stretch gap-3 sm:items-end">
                  <div className="flex flex-wrap justify-end gap-x-3 gap-y-2 text-sm">
                    {existing ? (
                      <Link href={`/admin/submissions/${existing.id}`} className="text-pine hover:underline">
                        {existing.label}
                      </Link>
                    ) : (
                      <button
                        type="button"
                        className="text-pine hover:underline disabled:opacity-50"
                        disabled={submittingId === candidate.id}
                        onClick={() => submitMatch(candidate.id)}
                      >
                        {submittingId === candidate.id ? "Submitting…" : "Submit"}
                      </button>
                    )}
                    <Link href={`/admin/candidates/${candidate.id}`} className="text-pine hover:underline">
                      Profile
                    </Link>
                    <Link href={`/admin/match?id=${candidate.id}`} className="text-pine hover:underline">
                      Edit
                    </Link>
                    {canDelete && confirmCandidate !== candidate.id && (
                      <button type="button" className="text-red-700 hover:underline" onClick={() => setConfirmCandidate(candidate.id)}>
                        Delete
                      </button>
                    )}
                    <Link href={`/admin/review?job=${job.requisition_code}&candidate=${candidate.id}`} className="text-pine hover:underline">
                      Review
                    </Link>
                    <CopyMissingRequirements job={job} candidateId={candidate.id} />
                    <Link href={`/admin/match?id=${candidate.id}`} className="text-pine hover:underline">
                      Open résumé
                    </Link>
                    {candidate.has_file && (
                      <a href={resumeFileUrl(candidate.id, true)} className="text-pine hover:underline">
                        Download
                      </a>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center justify-end gap-2">
                    <button
                      type="button"
                      className={MAIL_ACTION}
                      onClick={() => {
                        setComposeId(candidate.id);
                        setMailSubject(outreachSubject(job));
                        setMailBody(outreachBody(candidate, job));
                      }}
                    >
                      Compose Email
                    </button>
                    <ComposeManagerMail
                      person={{ id: candidate.id, full_name: candidate.full_name, location: candidate.location }}
                      job={job}
                    />
                  </div>
                </div>
              </div>
              {canDelete && confirmCandidate === candidate.id && (
                <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
                  <span>Delete {candidate.full_name || "this candidate"}? The résumé, notes, and job submissions go with this person.</span>
                  <Button type="button" size="sm" variant="danger" disabled={deletingCandidate} onClick={() => void removeCandidate(candidate.id)}>
                    {deletingCandidate ? "Deleting…" : "Delete permanently"}
                  </Button>
                  <Button type="button" size="sm" variant="outline" disabled={deletingCandidate} onClick={() => setConfirmCandidate(null)}>
                    Cancel
                  </Button>
                </div>
              )}
              <div className="mt-2 grid grid-cols-2 items-stretch gap-2">
                <CandidateScore
                  label="Mandatory"
                  percent={candidate.mandatory_pct}
                  hit={candidate.mandatory_hit}
                  partly={candidate.mandatory_partly}
                  total={candidate.mandatory_total}
                  strong={candidate.meets_bar}
                />
                <CandidateScore
                  label="Desired"
                  percent={candidate.desired_pct}
                  hit={candidate.desired_hit}
                  partly={candidate.desired_partly}
                  total={candidate.desired_total}
                  strong={false}
                />
              </div>
              {composeId === candidate.id && (
                <ComposeEmail
                  subject={mailSubject}
                  body={mailBody}
                  toEmail={candidate.email}
                  job={job}
                  paragraphs={job.posting_paragraphs}
                  candidateId={candidate.id}
                  onSubject={setMailSubject}
                  onBody={setMailBody}
                  onRestore={() => {
                    setMailSubject(outreachSubject(job));
                    setMailBody(outreachBody(candidate, job));
                  }}
                  onClose={() => setComposeId(null)}
                />
              )}
            </article>
            );
          })}
        </div>
      </section>
    </div>
  );
}

function ReadOnlyList({ label, items }: { label: string; items: string[] }) {
  return (
    <div>
      <dt className="text-ink/45">{label}</dt>
      <dd className="mt-1">
        {items.length === 0 ? (
          <span className="text-ink/55">None listed</span>
        ) : (
          <ul className="list-disc space-y-1 pl-5">
            {items.map((item, index) => (
              <li key={`${index}-${item}`}>{item}</li>
            ))}
          </ul>
        )}
      </dd>
    </div>
  );
}

function CandidateScore({
  label,
  percent,
  hit,
  partly = 0,
  total,
  strong,
}: {
  label: string;
  percent: number | null;
  hit: number;
  partly?: number;
  total: number;
  strong: boolean;
}) {
  return (
    <div className="flex h-full min-h-20 flex-col justify-between rounded-lg bg-desk px-3 py-2">
      <p className="text-xs font-medium uppercase tracking-wide text-ink/50">{label}</p>
      <p className={`font-serif text-2xl leading-none ${strong ? "text-pine" : "text-ink"}`}>{percent == null ? "—" : `${Math.round(percent * 100)}%`}</p>
      <p className="text-xs text-ink/70">{total === 0 ? `No ${label.toLowerCase()} skills` : partly ? `${hit} of ${total} covered, ${partly} partly` : `${hit} of ${total} lines`}</p>
    </div>
  );
}

function adminDescription(job: JobDetail): string {
  return job.description_source === "admin" ? job.description_text || "" : "";
}

function postedSkills(quotes: string[] | undefined, names: string[] | undefined): string[] {
  const lines = (quotes || []).map((line) => line.trim()).filter(Boolean);
  if (lines.length) return lines;
  return (names || []).map((line) => line.trim()).filter(Boolean);
}

function SkillList({ label, skills, onChange }: { label: string; skills: string[]; onChange: (skills: string[]) => void }) {
  const [text, setText] = useState(formatSkills(skills));
  const focused = useRef(false);

  useEffect(() => {
    if (!focused.current) setText(formatSkills(skills));
  }, [skills.join("\n")]);

  return (
    <label className="block">
      <span className="text-sm font-medium">{label}</span>
      <textarea
        aria-label={label}
        value={text}
        rows={Math.max(skills.length, 3)}
        placeholder={"• "}
        onFocus={() => {
          focused.current = true;
        }}
        onChange={(event) => {
          setText(event.target.value);
          onChange(parseSkills(event.target.value));
        }}
        onBlur={() => {
          focused.current = false;
          const next = parseSkills(text);
          setText(formatSkills(next));
          onChange(next);
        }}
        className="mt-1 w-full resize-y rounded-md border border-line bg-card px-3 py-2 text-sm leading-6 outline-none focus:ring-2 focus:ring-pine"
      />
    </label>
  );
}

function formatSkills(skills: string[]): string {
  return skills.map((skill) => `• ${skill}`).join("\n");
}

function parseSkills(value: string): string[] {
  return value
    .split("\n")
    .map((line) => line.replace(/^[\s•\-\*]+/, "").trim())
    .filter(Boolean);
}
