"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { copyText } from "@/components/candidate-mail";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { candidateJobUrl, copyRich, postingEmail } from "@/lib/posting";
import {
  managerBody,
  managerSubject,
  outreachBody,
  outreachHtml,
  outreachSubject,
  type ManagerPerson,
  type OutreachJob,
  type OutreachPerson,
  type SkillFit,
} from "@/lib/outreach";
import { CopyMissingRequirements, type RequirementGaps } from "@/components/copy-missing";
import { LibraryPicker } from "@/components/library-picker";
import { attachmentNote, type LibraryDocument } from "@/lib/library";

export const MAIL_ACTION =
  "inline-flex min-h-9 shrink-0 items-center justify-center rounded-full border border-pine/25 bg-card px-3.5 py-1.5 text-sm font-medium text-pine shadow-sm hover:border-pine hover:bg-desk disabled:opacity-50";

export function ComposeEmail({
  subject,
  body,
  toEmail,
  job,
  paragraphs,
  heading = "Email to this candidate",
  toEditable = false,
  showJobDetails = true,
  showMissing = true,
  candidateId,
  gaps,
  toPlaceholder,
  onSubject,
  onBody,
  onRestore,
  onClose,
}: {
  subject: string;
  body: string;
  toEmail?: string | null;
  job: OutreachJob;
  paragraphs?: string[];
  heading?: string;
  toEditable?: boolean;
  showJobDetails?: boolean;
  showMissing?: boolean;
  candidateId?: string;
  gaps?: RequirementGaps;
  toPlaceholder?: string;
  onSubject: (value: string) => void;
  onBody: (value: string) => void;
  onRestore: () => void;
  onClose: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState<"email" | "subject" | "details" | "address" | "">("");
  const [address, setAddress] = useState((toEmail || "").trim());
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [attached, setAttached] = useState<LibraryDocument[]>([]);
  const mailHref = `mailto:${address.includes("@") ? encodeURIComponent(address) : ""}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;

  useEffect(() => {
    setAddress((toEmail || "").trim());
  }, [toEmail]);

  useEffect(() => {
    root.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, []);

  async function copyEmail() {
    await copyRich(body, outreachHtml(body));
    setCopied("email");
  }

  async function copyJobDetails() {
    let lines: string[] = paragraphs ?? [];
    if (!paragraphs) {
      const response = await fetch(`/api/admin/jobs/${encodeURIComponent(job.requisition_code)}`);
      const data = response.ok ? await response.json().catch(() => ({})) : {};
      lines = Array.isArray(data.posting_paragraphs) ? data.posting_paragraphs : [];
    }
    const email = postingEmail({
      title: job.title,
      location: job.location,
      code: job.requisition_code,
      paragraphs: lines,
      applyUrl: candidateJobUrl(job.requisition_code),
    });
    await copyRich(email.plain, email.html);
    setCopied("details");
  }

  return (
    <div ref={root} className="mt-4 scroll-mt-20 rounded-xl border border-line bg-card p-4 shadow-sm sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <h3 className="font-serif text-lg">{heading}</h3>
        <button type="button" className="rounded-full px-2 py-1 text-sm text-pine hover:bg-desk" onClick={onClose}>
          Close
        </button>
      </div>
      {toEditable ? (
        <label className="mt-4 block text-sm">
          To
          <Input
            className="mt-1.5"
            value={address}
            placeholder={toPlaceholder || "name@company.com"}
            onChange={(event) => setAddress(event.target.value)}
          />
        </label>
      ) : (
        address.includes("@") && <p className="mt-3 truncate text-sm text-ink/80">To: {address}</p>
      )}
      <label className="mt-4 block text-sm">
        Subject
        <Textarea className="mt-1.5 min-h-0 text-sm leading-6" rows={2} value={subject} onChange={(event) => onSubject(event.target.value)} />
      </label>
      <label className="mt-4 block text-sm">
        Message
        <Textarea className="mt-1.5 max-h-[46vh] min-h-[12rem] text-sm leading-6" rows={10} value={body} onChange={(event) => onBody(event.target.value)} />
      </label>
      <div className="mt-3 rounded-xl border border-line bg-desk/40 px-3 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">Library attachments</p>
          <Button type="button" variant="outline" size="sm" onClick={() => setLibraryOpen(true)}>
            Attach from library
          </Button>
        </div>
        {attached.length === 0 ? (
          <p className="mt-2 text-xs leading-5 text-ink/55">Choose a benefits guide or another library file. The files download so you can attach them in the mail app.</p>
        ) : (
          <ul className="mt-2 space-y-1 text-sm text-ink/75">
            {attached.map((document) => (
              <li key={document.id}>{document.filename}</li>
            ))}
          </ul>
        )}
      </div>
      <LibraryPicker
        open={libraryOpen}
        onClose={() => setLibraryOpen(false)}
        onAttach={(documents) => {
          setAttached(documents);
          const note = attachmentNote(documents);
          if (note && !body.includes(note)) onBody(`${body.trim()}\n\n${note}`);
        }}
      />
      <div className="sticky bottom-2 z-10 mt-4 grid grid-cols-1 gap-2 rounded-xl border border-line bg-card p-3 shadow-sm sm:grid-cols-2">
        <Button asChild className="h-11 sm:col-span-2">
          <a href={mailHref}>Open in mail</a>
        </Button>
        <Button type="button" className="h-11 whitespace-normal" onClick={() => void copyEmail()}>
          {copied === "email" ? "Copied" : "Copy email"}
        </Button>
        <Button
          type="button"
          variant="outline"
          className="h-11 whitespace-normal"
          onClick={() => {
            copyText(subject);
            setCopied("subject");
          }}
        >
          {copied === "subject" ? "Copied" : "Copy subject"}
        </Button>
        {showJobDetails && (
          <Button type="button" variant="outline" className="h-11 whitespace-normal" onClick={() => void copyJobDetails()}>
            {copied === "details" ? "Copied" : "Copy job details"}
          </Button>
        )}
        {showMissing && (candidateId || gaps) && (
          <CopyMissingRequirements variant="button" job={job} candidateId={candidateId} gaps={gaps} />
        )}
        <Button
          type="button"
          variant="outline"
          className="h-11 whitespace-normal"
          disabled={!address.includes("@")}
          onClick={() => {
            copyText(address);
            setCopied("address");
          }}
        >
          {copied === "address" ? "Copied" : "Copy address"}
        </Button>
        <Button type="button" variant="outline" className="h-11 sm:col-span-2" onClick={onRestore}>
          Restore template
        </Button>
      </div>
    </div>
  );
}

type MailPerson = OutreachPerson & { id?: string; email?: string | null };

function textLines(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}

export function ComposeMail({
  person,
  job,
  paragraphs,
  gaps,
}: {
  person: MailPerson;
  job: OutreachJob;
  paragraphs?: string[];
  gaps?: RequirementGaps;
  className?: string;
}) {
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [host, setHost] = useState<HTMLElement | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [draft, setDraft] = useState<{
    email: string | null;
    job: OutreachJob;
    person: OutreachPerson;
    paragraphs?: string[];
  } | null>(null);

  async function toggle() {
    if (open) {
      setOpen(false);
      return;
    }
    const node = anchor.current?.closest("article, li, section");
    setHost(node instanceof HTMLElement ? node : null);
    if (draft) {
      setOpen(true);
      return;
    }
    setBusy(true);
    let nextPerson: OutreachPerson = {
      full_name: person.full_name,
      mandatory_pct: person.mandatory_pct,
      meets_bar: person.meets_bar,
      matched_lines: person.matched_lines,
    };
    let email = person.email ?? null;
    let nextJob: OutreachJob = {
      requisition_code: job.requisition_code,
      title: job.title,
      location: job.location,
    };
    let lines = paragraphs;
    try {
      const [resume, listing] = await Promise.all([
        person.id && person.matched_lines === undefined ? fetch(`/api/admin/resumes/${person.id}`, { cache: "no-store" }) : Promise.resolve(null),
        !job.title || !job.location ? fetch(`/api/admin/jobs/${encodeURIComponent(job.requisition_code)}`, { cache: "no-store" }) : Promise.resolve(null),
      ]);
      if (resume?.ok) {
        const data = await resume.json().catch(() => ({}));
        const candidate = data.candidate || {};
        if (!nextPerson.full_name && candidate.full_name) nextPerson = { ...nextPerson, full_name: candidate.full_name };
        if (!email && candidate.email) email = candidate.email;
        const match = (data.matches || []).find((row: { requisition_code?: string }) => row.requisition_code === job.requisition_code);
        if (match) {
          nextPerson = {
            ...nextPerson,
            mandatory_pct: nextPerson.mandatory_pct ?? (typeof match.mandatory_pct === "number" ? match.mandatory_pct : null),
            meets_bar: nextPerson.meets_bar || Boolean(match.meets_bar),
            matched_lines: textLines(match.overlap_skills),
          };
          if (!nextJob.title && match.title) nextJob = { ...nextJob, title: match.title };
          if (!nextJob.location && match.location) nextJob = { ...nextJob, location: match.location };
        } else {
          nextPerson = { ...nextPerson, matched_lines: [] };
        }
      }
      if (listing?.ok) {
        const data = await listing.json().catch(() => ({}));
        nextJob = {
          requisition_code: job.requisition_code,
          title: nextJob.title || data.title || null,
          location: nextJob.location || data.location || null,
        };
        if (Array.isArray(data.posting_paragraphs)) lines = data.posting_paragraphs;
      }
    } catch {
      // The letter still opens from the name and job already on the page.
    }
    const ready = {
      email,
      job: nextJob,
      person: nextPerson,
      paragraphs: lines,
    };
    setDraft(ready);
    setSubject(outreachSubject(nextJob));
    setBody(outreachBody(nextPerson, nextJob));
    setBusy(false);
    setOpen(true);
  }

  const panel =
    open && draft ? (
      <div className="mt-3 w-full min-w-full basis-full">
        <ComposeEmail
          subject={subject}
          body={body}
          toEmail={draft.email}
          job={draft.job}
          paragraphs={draft.paragraphs}
          candidateId={person.id}
          gaps={gaps}
          onSubject={setSubject}
          onBody={setBody}
          onRestore={() => {
            setSubject(outreachSubject(draft.job));
            setBody(outreachBody(draft.person, draft.job));
          }}
          onClose={() => setOpen(false)}
        />
      </div>
    ) : null;

  return (
    <>
      <button ref={anchor} type="button" className={MAIL_ACTION} disabled={busy} aria-expanded={open} onClick={() => void toggle()}>
        {busy ? "Opening…" : "Compose Email"}
      </button>
      {panel && host ? createPortal(panel, host) : panel}
    </>
  );
}

type ExperienceRow = { line?: string; years?: number | null };

function fitsFromReview(lines: unknown, experience: unknown): SkillFit[] {
  const byLine = new Map<string, number | null>();
  if (Array.isArray(experience)) {
    for (const row of experience as ExperienceRow[]) {
      if (row && typeof row.line === "string") {
        byLine.set(row.line, typeof row.years === "number" ? row.years : null);
      }
    }
  }
  if (!Array.isArray(lines)) return [];
  return lines
    .filter((line): line is string => typeof line === "string" && line.trim().length > 0)
    .map((line) => ({ line, years: byLine.get(line) ?? null }));
}

export function ComposeManagerMail({
  person,
  job,
  fit,
}: {
  person: { id?: string; full_name: string | null; location?: string | null };
  job: OutreachJob;
  fit?: { mandatory?: SkillFit[]; desired?: SkillFit[] };
  className?: string;
}) {
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [host, setHost] = useState<HTMLElement | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [draft, setDraft] = useState<{ job: OutreachJob; person: ManagerPerson } | null>(null);

  async function toggle() {
    if (open) {
      setOpen(false);
      return;
    }
    const node = anchor.current?.closest("article, li, section");
    setHost(node instanceof HTMLElement ? node : null);
    if (draft) {
      setOpen(true);
      return;
    }
    setBusy(true);
    let nextJob: OutreachJob = {
      requisition_code: job.requisition_code,
      title: job.title,
      location: job.location,
    };
    let nextPerson: ManagerPerson = {
      full_name: person.full_name,
      location: person.location ?? null,
      mandatory: fit?.mandatory || [],
      desired: fit?.desired || [],
    };
    if (!fit && person.id) {
      try {
        const response = await fetch(
          `/api/admin/review?${new URLSearchParams({ code: job.requisition_code, candidate_id: person.id })}`,
          { cache: "no-store" },
        );
        if (response.ok) {
          const data = await response.json().catch(() => ({}));
          const candidate = data.candidate || {};
          const listing = data.job || {};
          nextPerson = {
            full_name: candidate.full_name || nextPerson.full_name,
            location: candidate.location || nextPerson.location,
            mandatory: fitsFromReview(data.mandatory_matched, data.mandatory_experience),
            desired: fitsFromReview(data.desired_matched, data.desired_experience),
          };
          nextJob = {
            requisition_code: job.requisition_code,
            title: listing.title || nextJob.title,
            location: listing.location || nextJob.location,
          };
        }
      } catch {
        // The letter still opens from the name and job already on the page.
      }
    }
    const ready = { job: nextJob, person: nextPerson };
    setDraft(ready);
    setSubject(managerSubject(nextPerson, nextJob));
    setBody(managerBody(nextPerson, nextJob));
    setBusy(false);
    setOpen(true);
  }

  const panel =
    open && draft ? (
      <div className="mt-3 w-full min-w-full basis-full">
        <ComposeEmail
          heading="Email to the hiring manager"
          toEditable
          showJobDetails={false}
          showMissing={false}
          toPlaceholder="Hiring manager email"
          subject={subject}
          body={body}
          job={draft.job}
          onSubject={setSubject}
          onBody={setBody}
          onRestore={() => {
            setSubject(managerSubject(draft.person, draft.job));
            setBody(managerBody(draft.person, draft.job));
          }}
          onClose={() => setOpen(false)}
        />
      </div>
    ) : null;

  return (
    <>
      <button ref={anchor} type="button" className={MAIL_ACTION} disabled={busy} aria-expanded={open} onClick={() => void toggle()}>
        {busy ? "Opening…" : "Email hiring manager"}
      </button>
      {panel && host ? createPortal(panel, host) : panel}
    </>
  );
}
