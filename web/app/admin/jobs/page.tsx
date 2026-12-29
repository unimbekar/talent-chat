"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { copyText, listedEmails } from "@/components/candidate-mail";
import { CopyJobLink } from "@/components/copy-job-link";
import { ComposeMail, ComposeManagerMail } from "@/components/compose-email";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { TagChips, TagEditor, TagSelect, hasTag, useTagCatalog } from "@/components/tags";
import { useCan } from "@/lib/desk";
import { readCache, writeCache } from "@/lib/page-cache";
import { reviewHref } from "@/lib/pipeline";
import { candidateJobUrl, candidateLinkLabel, copyRich, escapeHtml, postingEmail } from "@/lib/posting";
import { Check, Copy, LayoutGrid, List } from "lucide-react";
import { ProposalDeadline } from "@/components/proposal-deadline";
import { formatDeadline } from "@/lib/role-status";
import { Textarea } from "@/components/ui/textarea";

type JobRow = {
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
  needs_review: boolean;
  source_line: string | null;
  last_seen_at: string | null;
  description_note: string | null;
  posting_paragraphs?: string[];
  source_url: string | null;
  detail_error: string | null;
  submission_count?: number;
  must_have_skills: string[];
  nice_to_have_skills: string[];
  clearance_required: string | null;
  polygraph_required: string | null;
  tags?: string[];
};

type Screen = {
  crawl: { last_ok: boolean | null; last_error: string | null; last_finished_at: string | null; last_rows: number | null };
  jobs: JobRow[];
};

type HighlightPerson = {
  id: string;
  full_name: string | null;
  email?: string | null;
  mandatory_pct: number;
  tags?: string[];
};

type MatchRule = { top: number; minPct: number };

function asCount(value: unknown, fallback: number): number {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

const SKILL_KEY = "talent-job-must-skills";
const HIGHLIGHT_KEY = "talent-jobs-highlights-v2";
const JOBS_KEY = "talent-jobs-screen";

type SavedHighlights = {
  highlights: Record<string, HighlightPerson[]>;
  matchRule: MatchRule;
  rankedSkills: Record<string, string>;
  skills: Record<string, string>;
};

function compactSkills(source: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [code, value] of Object.entries(source)) {
    const skill = value.trim();
    if (skill) out[code] = skill;
  }
  return out;
}

function fundingLabel(job: { funding: string | null }): string {
  return job.funding === "proposed" ? "Proposed" : "Funded";
}

async function copyJobList(jobs: JobRow[]): Promise<void> {
  const plain = jobs.map((job) => `${candidateLinkLabel(job)}\n${candidateJobUrl(job.requisition_code)}`).join("\n\n");
  const html =
    "<ul>" +
    jobs
      .map((job) => {
        const href = escapeHtml(candidateJobUrl(job.requisition_code));
        return `<li><a href="${href}">${escapeHtml(candidateLinkLabel(job))}</a></li>`;
      })
      .join("") +
    "</ul>";
  try {
    if (navigator.clipboard?.write && typeof ClipboardItem !== "undefined") {
      await navigator.clipboard.write([
        new ClipboardItem({
          "text/html": new Blob([html], { type: "text/html" }),
          "text/plain": new Blob([plain], { type: "text/plain" }),
        }),
      ]);
      return;
    }
  } catch {
    // The plain-text copy below still puts the list on the clipboard.
  }
  copyText(plain);
}

export default function JobsPage() {
  const router = useRouter();
  const canEdit = useCan("edit_jobs");
  const canDelete = useCan("delete");
  const canSettings = useCan("settings");
  const catalog = useTagCatalog();
  const [tag, setTag] = useState("");
  const [screen, setScreen] = useState<Screen | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [closing, setClosing] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [closeBusy, setCloseBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [listOpen, setListOpen] = useState(false);
  const [view, setView] = useState<"cards" | "list">("cards");
  const [listCopied, setListCopied] = useState(false);
  const [copiedCode, setCopiedCode] = useState("");
  const [copiedEmails, setCopiedEmails] = useState("");
  const [highlights, setHighlights] = useState<Record<string, HighlightPerson[]>>({});
  const [matchRule, setMatchRule] = useState<MatchRule>({ top: 3, minPct: 75 });
  const [appliedRule, setAppliedRule] = useState<MatchRule | null>(null);
  const [skills, setSkills] = useState<Record<string, string>>({});
  const [rankedSkills, setRankedSkills] = useState<Record<string, string>>({});
  const [ranking, setRanking] = useState(false);
  const [rankReady, setRankReady] = useState(false);
  const [rankError, setRankError] = useState("");
  const [reading, setReading] = useState(0);
  const [waiting, setWaiting] = useState<Record<string, number>>({});
  const skillsRef = useRef(skills);
  const rankGeneration = useRef(0);
  const appliedRef = useRef<MatchRule | null>(null);
  skillsRef.current = skills;
  appliedRef.current = appliedRule;

  async function copyDescription(job: JobRow) {
    const email = postingEmail({
      title: job.title,
      location: job.location,
      code: job.requisition_code,
      paragraphs: job.posting_paragraphs || [],
      applyUrl: candidateJobUrl(job.requisition_code),
    });
    await copyRich(email.plain, email.html);
    setCopiedCode(job.requisition_code);
  }

  function copyMatchEmails(code: string) {
    const list = listedEmails(highlights[code] || []);
    if (!list) return;
    copyText(list);
    setCopiedEmails(code);
  }

  async function load() {
    const response = await fetch("/api/admin/jobs");
    if (response.status === 401) {
      router.push("/admin/login");
      return;
    }
    if (!response.ok) {
      setError("Could not load jobs.");
      return;
    }
    const data = (await response.json()) as Screen;
    setScreen(data);
    writeCache(JOBS_KEY, data);
  }

  async function savedRule(): Promise<MatchRule | null> {
    const response = await fetch("/api/admin/settings", { cache: "no-store" });
    if (!response.ok) return null;
    const data = await response.json().catch(() => null);
    if (!data) return null;
    return { top: asCount(data.job_match_top, 3), minPct: asCount(data.job_match_min_pct, 75) };
  }

  async function rankWith(next: Record<string, string>, quiet = false) {
    const payload = compactSkills(next);
    const generation = ++rankGeneration.current;
    if (!quiet) setRanking(true);
    setRankError("");
    const fresh = await savedRule().catch(() => null);
    if (generation !== rankGeneration.current) return;
    if (fresh) {
      setMatchRule(fresh);
    }
    try {
      const response = await fetch("/api/admin/jobs/highlights", {
        method: "POST",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ skills: payload }),
      });
      if (generation !== rankGeneration.current) return;
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      const data = await response.json().catch(() => ({}));
      if (generation !== rankGeneration.current) return;
      if (!response.ok) {
        setRankError(typeof data.detail === "string" ? data.detail : "The jobs were not re-ranked.");
        return;
      }
      const map: Record<string, HighlightPerson[]> = {};
      const queued: Record<string, number> = {};
      for (const row of data.jobs || []) {
        map[row.requisition_code] = row.matches || [];
        queued[row.requisition_code] = asCount(row.waiting, 0);
      }
      setWaiting(queued);
      setReading(asCount(data.reading, 0));
      const rule = { top: asCount(data.top, fresh?.top ?? 3), minPct: asCount(data.min_pct, fresh?.minPct ?? 75) };
      setHighlights(map);
      setMatchRule(rule);
      setAppliedRule(rule);
      setRankedSkills(payload);
      if (!quiet) sessionStorage.setItem(SKILL_KEY, JSON.stringify(next));
      writeCache(HIGHLIGHT_KEY, {
        highlights: map,
        matchRule: rule,
        rankedSkills: payload,
        skills: next,
      } satisfies SavedHighlights);
      setRankReady(true);
    } catch {
      if (generation === rankGeneration.current) setRankError("The jobs were not re-ranked.");
    } finally {
      if (generation === rankGeneration.current) setRanking(false);
    }
  }

  useEffect(() => {
    const savedScreen = readCache<Screen>(JOBS_KEY);
    if (savedScreen) setScreen(savedScreen);
    const savedView = sessionStorage.getItem("admin-jobs-view");
    if (savedView === "list" || savedView === "cards") setView(savedView);
    load();
    let saved: Record<string, string> = {};
    const raw = sessionStorage.getItem(SKILL_KEY);
    if (raw) {
      try {
        const parsed = JSON.parse(raw) as Record<string, string>;
        if (parsed && typeof parsed === "object") saved = parsed;
      } catch {
        sessionStorage.removeItem(SKILL_KEY);
      }
    }
    const cached = readCache<SavedHighlights>(HIGHLIGHT_KEY);
    if (cached?.highlights && cached.matchRule) {
      const cachedSkills = cached.skills && typeof cached.skills === "object" ? cached.skills : saved;
      setSkills(cachedSkills);
      setHighlights(cached.highlights);
      setMatchRule(cached.matchRule);
      setAppliedRule(cached.matchRule);
      setRankedSkills(cached.rankedSkills || {});
      setRankReady(true);
      saved = cachedSkills;
    } else {
      setSkills(saved);
    }
    if (savedView !== "list") void rankWith(saved);

    async function onReturn() {
      if (document.visibilityState !== "visible") return;
      const rule = await savedRule().catch(() => null);
      if (!rule) return;
      setMatchRule(rule);
      const current = appliedRef.current;
      if (!current || current.top !== rule.top || current.minPct !== rule.minPct) void rankWith(skillsRef.current);
    }
    document.addEventListener("visibilitychange", onReturn);
    window.addEventListener("focus", onReturn);
    return () => {
      document.removeEventListener("visibilitychange", onReturn);
      window.removeEventListener("focus", onReturn);
    };
  }, []);

  useEffect(() => {
    if (!reading || ranking) return;
    const timer = window.setTimeout(() => void rankWith(rankedSkills, true), 15000);
    return () => window.clearTimeout(timer);
  }, [reading, ranking, highlights]);

  async function recrawl() {
    setBusy(true);
    setMessage("Recrawling the careers page. This takes about a minute.");
    try {
      const response = await fetch("/api/admin/jobs/recrawl", { method: "POST" });
      const data = await response.json();
      const closed = (data.closed_codes || []).join(", ");
      if (data.last_error) {
        setMessage(data.last_error);
      } else if (data.last_ok) {
        setMessage(`Crawl loaded ${data.last_rows} rows.${closed ? ` Closed ${closed}.` : ""}`);
      } else {
        setMessage("Crawl failed.");
      }
    } catch {
      setMessage("The recrawl did not finish in the browser. The jobs list will refresh.");
    } finally {
      setBusy(false);
      await load();
    }
  }

  async function reopenJob(code: string) {
    setCloseBusy(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/reopen`, { method: "POST" });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setMessage("The job was not reopened.");
        return;
      }
      setMessage(`${code} is open again.`);
      await load();
    } catch {
      setMessage("The job was not reopened.");
    } finally {
      setCloseBusy(false);
    }
  }

  async function archiveJob(code: string) {
    setCloseBusy(true);
    setMessage("");
    setError("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/archive`, { method: "POST" });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        setMessage(data.detail || "The job was not archived.");
        return;
      }
      setMessage("Archived. It stays closed, and a later recrawl will not open it.");
      await load();
    } catch {
      setMessage("The job was not archived.");
    } finally {
      setCloseBusy(false);
    }
  }

  async function unarchiveJob(code: string) {
    setCloseBusy(true);
    setMessage("");
    setError("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/unarchive`, { method: "POST" });
      if (response.status === 401) {
        router.push("/admin/login");
        return;
      }
      if (!response.ok) {
        setMessage("The job was not returned to the closed list.");
        return;
      }
      setMessage("Back on the closed list.");
      await load();
    } catch {
      setMessage("The job was not returned to the closed list.");
    } finally {
      setCloseBusy(false);
    }
  }

  async function deleteJob(code: string) {
    setCloseBusy(true);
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
      setConfirmDelete(null);
      setMessage(`${code} was deleted.`);
      await load();
    } catch {
      setMessage("The job was not deleted.");
    } finally {
      setCloseBusy(false);
    }
  }

  async function closeJob(code: string) {
    setCloseBusy(true);
    setMessage("");
    try {
      const response = await fetch(`/api/admin/jobs/${code}/close`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note }),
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
      setClosing(null);
      setNote("");
      setMessage(`${code} is closed.`);
      await load();
    } catch {
      setMessage("The job was not closed.");
    } finally {
      setCloseBusy(false);
    }
  }

  function matchesJob(job: JobRow): boolean {
    const fundingWords = job.funding === "proposed" ? "Proposed proposal" : fundingLabel(job);
    const haystack = `${job.requisition_code} ${job.external_req || ""} ${fundingWords} ${job.source_line || ""} ${job.title || ""} ${job.location || ""} ${(job.tags || []).join(" ")}`.toLowerCase();
    return haystack.includes(query.trim().toLowerCase()) && hasTag(job.tags, tag);
  }

  function setJobTags(code: string, tags: string[]) {
    setScreen((current) =>
      current
        ? { ...current, jobs: current.jobs.map((job) => (job.requisition_code === code ? { ...job, tags } : job)) }
        : current,
    );
  }

  const openJobs = (screen?.jobs || []).filter((job) => job.status !== "closed").filter(matchesJob);
  const closedJobs = (screen?.jobs || []).filter((job) => job.status === "closed" && !job.archived_at).filter(matchesJob);
  const archivedJobs = (screen?.jobs || []).filter((job) => job.archived_at).filter(matchesJob);
  const skillsDirty = JSON.stringify(compactSkills(skills)) !== JSON.stringify(rankedSkills);

  function closeControl(job: JobRow) {
    if (!canEdit) return null;
    if (closing !== job.requisition_code) {
      return (
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            setClosing(job.requisition_code);
            setNote("");
          }}
        >
          Close
        </Button>
      );
    }
    return (
      <div className="flex w-full min-w-56 flex-col gap-2">
        <Textarea
          aria-label={`Why close ${job.requisition_code}`}
          value={note}
          rows={3}
          placeholder="Why is this job closing?"
          onChange={(event) => setNote(event.target.value)}
        />
        <div className="flex gap-2">
          <Button type="button" disabled={closeBusy || !note.trim()} onClick={() => closeJob(job.requisition_code)}>
            {closeBusy ? "Closing…" : "Confirm close"}
          </Button>
          <Button type="button" variant="outline" onClick={() => { setClosing(null); setNote(""); }}>
            Cancel
          </Button>
        </div>
      </div>
    );
  }

  function deleteControl(code: string) {
    if (!canDelete) return null;
    if (confirmDelete === code) {
      return (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Delete {code}? Its submissions go with it. If the careers page still lists it, the next recrawl brings it back.</span>
          <Button type="button" size="sm" variant="danger" disabled={closeBusy} onClick={() => deleteJob(code)}>
            Delete permanently
          </Button>
          <Button type="button" size="sm" variant="outline" disabled={closeBusy} onClick={() => setConfirmDelete(null)}>
            Cancel
          </Button>
        </div>
      );
    }
    return (
      <Button type="button" size="sm" variant="danger" disabled={closeBusy} onClick={() => setConfirmDelete(code)}>
        Delete
      </Button>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="page-title">Jobs</h1>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setListCopied(false);
              setListOpen((open) => !open);
            }}
          >
            {listOpen ? "Hide job list" : "Job list for email"}
          </Button>
          {canEdit && (
            <Button asChild variant="outline">
              <Link href="/admin/jobs/new">Post a job</Link>
            </Button>
          )}
          {canEdit && (
            <Button type="button" onClick={recrawl} disabled={busy}>
              {busy ? "Recrawling…" : "Recrawl now"}
            </Button>
          )}
        </div>
      </div>
      {listOpen && (
        <section className="panel p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-serif text-xl">Jobs to send</h2>
              <p className="page-lead">
                Open postings{query.trim() ? " matching the filter" : ""}. Copy the list into an email. Each link opens that role on this site, where the candidate can apply.
              </p>
            </div>
            <Button
              type="button"
              disabled={openJobs.length === 0}
              onClick={() => {
                void copyJobList(openJobs).then(() => setListCopied(true));
              }}
            >
              {listCopied ? "Copied" : "Copy list"}
            </Button>
          </div>
          {openJobs.length === 0 ? (
            <p className="mt-3 text-sm text-ink/70">No open jobs to list.</p>
          ) : (
            <ul className="mt-3 flex list-disc flex-col gap-2 pl-5 text-sm">
              {openJobs.map((job) => (
                <li key={job.requisition_code}>
                  <a href={candidateJobUrl(job.requisition_code)} target="_blank" rel="noopener noreferrer" className="text-pine underline">
                    {candidateLinkLabel(job)}
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {screen?.crawl.last_error && (
        <p className="rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm" data-testid="crawl-error">
          {screen.crawl.last_error}
        </p>
      )}
      {screen?.crawl.last_ok && !screen.crawl.last_error && (
        <p className="text-sm text-ink/70">Last crawl loaded {screen.crawl.last_rows} rows.</p>
      )}
      {error && <p className="text-sm text-red-700">{error}</p>}
      {message && <p className="text-sm">{message}</p>}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Filter by code, internal code, proposed, title, city, or tag"
          aria-label="Filter jobs"
          className="field min-w-0 flex-1"
        />
        <TagSelect value={tag} options={[...catalog, ...(screen?.jobs || []).flatMap((job) => job.tags || [])]} onChange={setTag} label="Prime or tag" />
        <div className="flex rounded-xl border border-line p-0.5" role="group" aria-label="Job layout">
          <button
            type="button"
            aria-pressed={view === "cards"}
            onClick={() => {
              setView("cards");
              sessionStorage.setItem("admin-jobs-view", "cards");
              if (!rankReady) void rankWith(skillsRef.current);
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm ${view === "cards" ? "bg-desk text-ink" : "text-ink/55 hover:text-ink"}`}
          >
            <LayoutGrid className="size-4" /> Detailed
          </button>
          <button
            type="button"
            aria-pressed={view === "list"}
            onClick={() => {
              setView("list");
              sessionStorage.setItem("admin-jobs-view", "list");
            }}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm ${view === "list" ? "bg-desk text-ink" : "text-ink/55 hover:text-ink"}`}
          >
            <List className="size-4" /> List
          </button>
        </div>
        {view === "cards" && (
          <Button type="button" variant={skillsDirty ? "default" : "outline"} disabled={ranking} onClick={() => void rankWith(skillsRef.current)}>
            {ranking ? "Ranking…" : "Re-rank all jobs"}
          </Button>
        )}
      </div>
      {view === "cards" && (
      <>
      <p className="text-sm text-ink/70">
        {ranking
          ? `Ranking technical skills at ${matchRule.minPct}% or above.`
          : rankReady
            ? `Everyone at ${appliedRule?.minPct ?? matchRule.minPct}% or above on the technical skills.`
            : "Looking through résumés for each open job."}
        {canSettings && (
          <>
            {" "}
            <Link href="/admin/settings" className="text-pine underline">
              Change this in Settings
            </Link>
            .
          </>
        )}
      </p>
      {rankError && <p className="text-sm text-red-700">{rankError}</p>}
      {reading > 0 && (
        <p className="text-sm text-ink/70">
          The local model is still reading {reading} résumé {reading === 1 ? "match" : "matches"}. New matches appear here as they finish.
        </p>
      )}
      </>
      )}
      {view === "list" ? (
        <div className="overflow-hidden panel">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-desk/70 text-xs uppercase tracking-wide text-ink/55">
              <tr>
                <th className="px-3 py-2 font-medium">Code</th>
                <th className="px-3 py-2 font-medium">Title</th>
                <th className="px-3 py-2 font-medium">Location</th>
                <th className="px-3 py-2 font-medium">Funding</th>
                <th className="px-3 py-2 font-medium"> </th>
              </tr>
            </thead>
            <tbody>
              {openJobs.map((job) => (
                <tr key={job.requisition_code} className="border-t border-line">
                  <td className="px-3 py-2 font-mono">
                    <Link href={`/admin/jobs/${job.requisition_code}#details`} className="text-pine underline">
                      {job.requisition_code}
                    </Link>
                  </td>
                  <td className="px-3 py-2">
                    <Link href={`/admin/jobs/${job.requisition_code}#details`} className="hover:underline">
                      {job.title || "Untitled job"}
                    </Link>
                  </td>
                  <td className="px-3 py-2 text-ink/70">{job.location}</td>
                  <td className="px-3 py-2 text-ink/70">{fundingLabel(job)}</td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap justify-end gap-3">
                      <Link href={`/admin/jobs/${job.requisition_code}?fresh=1#candidates`} className="font-medium text-pine underline">
                        Find candidates
                      </Link>
                      <Link href={`/admin/jobs/${job.requisition_code}#details`} className="text-pine underline">
                        Details
                      </Link>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {openJobs.length === 0 && <p className="px-3 py-6 text-sm text-ink/70">No open jobs match that filter.</p>}
        </div>
      ) : (
      <ul className="flex flex-col gap-3">
        {openJobs.map((job) => (
          <li key={job.requisition_code} className="panel p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Link href={`/admin/jobs/${job.requisition_code}`} className="font-mono text-sm text-pine underline">
                    {job.requisition_code}
                  </Link>
                  {job.external_req && <span className="font-mono text-sm text-ink">({job.external_req})</span>}
                  <span className="text-xs text-ink/60">{fundingLabel(job)}</span>
                  {job.funding === "proposed" && canEdit && job.status !== "closed" ? (
                    <ProposalDeadline
                      code={job.requisition_code}
                      value={job.proposal_deadline || null}
                      onSaved={(deadline) =>
                        setScreen((current) =>
                          current
                            ? {
                                ...current,
                                jobs: current.jobs.map((row) =>
                                  row.requisition_code === job.requisition_code ? { ...row, proposal_deadline: deadline } : row,
                                ),
                              }
                            : current,
                        )
                      }
                    />
                  ) : (
                    job.funding === "proposed" &&
                    job.proposal_deadline && <span className="text-xs text-ink/60">Due {formatDeadline(job.proposal_deadline)}</span>
                  )}
                  {job.needs_review && <Badge>Needs review</Badge>}
                </div>
                <Link href={`/admin/jobs/${job.requisition_code}#details`} className="mt-0.5 block font-serif text-lg leading-snug hover:underline">
                  {job.title || "Untitled job"}
                </Link>
                <p className="text-xs text-ink/60">{job.location}</p>
                <TagEditor kind="job" id={job.requisition_code} tags={job.tags || []} onChange={(tags) => setJobTags(job.requisition_code, tags)} />
              </div>
              <div className="flex flex-wrap items-start justify-end gap-2">
                {closeControl(job)}
                {confirmDelete !== job.requisition_code && deleteControl(job.requisition_code)}
              </div>
            </div>
            {confirmDelete === job.requisition_code && <div className="mt-3">{deleteControl(job.requisition_code)}</div>}
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
              <Link href={`/admin/jobs/${job.requisition_code}#details`} className="font-medium text-pine underline">
                Details
              </Link>
              {canEdit && (
                <Link href={`/admin/jobs/${job.requisition_code}#details`} className="font-medium text-pine underline">
                  Edit
                </Link>
              )}
              <button
                type="button"
                className="inline-flex items-center gap-1 text-pine underline"
                aria-label={`Copy the ${job.requisition_code} description for email`}
                onClick={() => void copyDescription(job)}
              >
                {copiedCode === job.requisition_code ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
                Copy for email
              </button>
              <CopyJobLink code={job.requisition_code} title={job.title} location={job.location} />
              <Link href={`/admin/jobs/${job.requisition_code}#submissions`} className="text-pine underline">
                {job.submission_count || 0} submitted
              </Link>
              <Link href={reviewHref(job.requisition_code)} className="text-pine underline">
                Review candidates
              </Link>
              <Link href={`/admin/jobs/${job.requisition_code}?fresh=1#candidates`} className="text-pine underline">
                Find candidates
              </Link>
              {job.source_url && (
                <a href={job.source_url} target="_blank" rel="noopener noreferrer" className="text-pine underline">
                  Posting
                </a>
              )}
            </div>
            <div className={`mt-3 border-t border-line pt-3 ${ranking && rankReady ? "opacity-70" : ""}`}>
              <p className="text-xs font-medium uppercase tracking-wide text-ink/50">
                {ranking ? `Technical skills · ${matchRule.minPct}% or above` : `Technical skills · ${(appliedRule ?? matchRule).minPct}% or above`}
              </p>
              {!rankReady ? (
                <p className="mt-1 text-sm text-ink/60">Looking through résumés…</p>
              ) : (highlights[job.requisition_code] || []).length === 0 ? (
                <p className="mt-1 text-sm text-ink/60">
                  {waiting[job.requisition_code]
                    ? `Still reading ${waiting[job.requisition_code]} possible ${waiting[job.requisition_code] === 1 ? "match" : "matches"}.`
                    : rankedSkills[job.requisition_code]
                      ? `No one at ${(appliedRule ?? matchRule).minPct}% or above who has ${rankedSkills[job.requisition_code]}.`
                      : `No one at ${(appliedRule ?? matchRule).minPct}% or above.`}
                </p>
              ) : (
                <>
                  {listedEmails(highlights[job.requisition_code] || []) && (
                    <button
                      type="button"
                      className="mt-2 text-sm text-pine underline"
                      aria-label={`Copy emails for matching candidates on ${job.requisition_code}`}
                      onClick={() => copyMatchEmails(job.requisition_code)}
                    >
                      {copiedEmails === job.requisition_code ? "Copied" : "Copy emails"}
                    </button>
                  )}
                  <ul className="mt-3 flex flex-col gap-3">
                    {(highlights[job.requisition_code] || []).map((person) => (
                      <li key={person.id} className="flex flex-col gap-3 rounded-xl border border-line bg-desk/40 px-4 py-3.5">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <Link
                            href={reviewHref(job.requisition_code, person.id)}
                            className="inline-flex max-w-full items-center gap-2 rounded-full border border-line bg-card px-3 py-1.5 text-sm hover:border-pine"
                          >
                            <span className="truncate">{person.full_name || "Unnamed résumé"}</span>
                            <TagChips tags={person.tags} />
                            <span className="font-medium text-pine">{Math.round(person.mandatory_pct * 100)}%</span>
                          </Link>
                          <div className="flex flex-wrap items-center gap-2">
                            <ComposeMail
                              person={{
                                id: person.id,
                                full_name: person.full_name,
                                mandatory_pct: person.mandatory_pct,
                                meets_bar: false,
                              }}
                              job={{ requisition_code: job.requisition_code, title: job.title, location: job.location }}
                              paragraphs={job.posting_paragraphs}
                            />
                            <ComposeManagerMail
                              person={{ id: person.id, full_name: person.full_name }}
                              job={{ requisition_code: job.requisition_code, title: job.title, location: job.location }}
                            />
                          </div>
                        </div>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              <label className="mt-3 flex items-center gap-2 text-sm">
                <span className="shrink-0 text-ink/70">Must have</span>
                <Input
                  aria-label={`Must-have skill for ${job.requisition_code}`}
                  value={skills[job.requisition_code] || ""}
                  placeholder="One skill, such as Java"
                  className="h-9 max-w-xs"
                  maxLength={80}
                  onChange={(event) => setSkills((current) => ({ ...current, [job.requisition_code]: event.target.value }))}
                  onKeyDown={(event) => {
                    if (event.key !== "Enter") return;
                    event.preventDefault();
                    void rankWith({ ...skillsRef.current, [job.requisition_code]: event.currentTarget.value });
                  }}
                />
              </label>
            </div>
          </li>
        ))}
      </ul>
      )}
      {view === "cards" && skillsDirty && (
        <div className="fixed inset-x-3 bottom-20 z-30 flex items-center justify-between gap-3 rounded-xl border border-line bg-card px-3 py-2 shadow-lg lg:bottom-4">
          <p className="text-sm">Must-have skills changed.</p>
          <Button type="button" disabled={ranking} onClick={() => void rankWith(skillsRef.current)}>
            {ranking ? "Ranking…" : "Re-rank all jobs"}
          </Button>
        </div>
      )}
      {closedJobs.length > 0 && (
        <section className="text-sm text-ink/70">
          <h2 className="font-medium text-ink">Closed jobs</h2>
          <ul className="mt-2 flex flex-col gap-2">
            {closedJobs.map((job) => (
                <li key={job.requisition_code}>
                  <Link href={`/admin/jobs/${job.requisition_code}#details`} className="font-mono text-pine underline">
                    {job.requisition_code}
                  </Link>
                  {job.external_req ? <span className="font-mono"> ({job.external_req})</span> : null}{" "}
                  <Link href={`/admin/jobs/${job.requisition_code}#details`} className="text-pine underline">
                    {job.title || "Untitled job"}
                  </Link>
                  {" · "}
                  {job.location} · {fundingLabel(job)} · closed <TagChips tags={job.tags} />
                  {" · "}
                  <Link href={`/admin/jobs/${job.requisition_code}#details`} className="text-pine underline">
                    Details
                  </Link>
                  <CopyJobLink code={job.requisition_code} title={job.title} location={job.location} />
                  <p className="text-ink">{job.close_note || "No note was saved."}</p>
                  {(canEdit || canDelete) && (
                    <div className="mt-1 flex flex-wrap items-center gap-2">
                      {canEdit && (
                        <>
                          <Button type="button" variant="outline" disabled={closeBusy} onClick={() => reopenJob(job.requisition_code)}>
                            Reopen
                          </Button>
                          <Button type="button" variant="outline" disabled={closeBusy} onClick={() => archiveJob(job.requisition_code)}>
                            Archive
                          </Button>
                          <Button asChild variant="outline" size="sm">
                            <Link href={`/admin/jobs/${job.requisition_code}#details`}>Edit</Link>
                          </Button>
                        </>
                      )}
                      {deleteControl(job.requisition_code)}
                    </div>
                  )}
                </li>
              ))}
          </ul>
        </section>
      )}
      {archivedJobs.length > 0 && (
        <section className="text-sm text-ink/70">
          <h2 className="font-medium text-ink">Archived jobs</h2>
          <p className="mt-1">These stay closed. A recrawl does not open them.</p>
          <ul className="mt-2 flex flex-col gap-2">
            {archivedJobs.map((job) => (
                <li key={job.requisition_code}>
                  <Link href={`/admin/jobs/${job.requisition_code}#details`} className="font-mono text-pine underline">
                    {job.requisition_code}
                  </Link>
                  {job.external_req ? <span className="font-mono"> ({job.external_req})</span> : null}{" "}
                  <Link href={`/admin/jobs/${job.requisition_code}#details`} className="text-pine underline">
                    {job.title || "Untitled job"}
                  </Link>
                  {" · "}
                  {job.location} · {fundingLabel(job)} · archived <TagChips tags={job.tags} />
                  {" · "}
                  <CopyJobLink code={job.requisition_code} title={job.title} location={job.location} />
                  <p className="text-ink">{job.close_note || "No note was saved."}</p>
                  {(canEdit || canDelete) && (
                    <div className="mt-1 flex flex-wrap items-center gap-2">
                      {canEdit && (
                        <>
                          <Button type="button" variant="outline" disabled={closeBusy} onClick={() => unarchiveJob(job.requisition_code)}>
                            Return to closed
                          </Button>
                          <Button type="button" variant="outline" disabled={closeBusy} onClick={() => reopenJob(job.requisition_code)}>
                            Reopen
                          </Button>
                          <Button asChild variant="outline" size="sm">
                            <Link href={`/admin/jobs/${job.requisition_code}#details`}>Edit</Link>
                          </Button>
                        </>
                      )}
                      {deleteControl(job.requisition_code)}
                    </div>
                  )}
                </li>
              ))}
          </ul>
        </section>
      )}
    </div>
  );
}
