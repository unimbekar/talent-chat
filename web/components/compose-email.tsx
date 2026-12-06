"use client";

import { useEffect, useRef, useState } from "react";

import { copyText } from "@/components/candidate-mail";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { candidateJobUrl, copyRich, postingEmail } from "@/lib/posting";
import { outreachBody, outreachHtml, outreachSubject, type OutreachJob, type OutreachPerson } from "@/lib/outreach";

export function ComposeEmail({
  subject,
  body,
  toEmail,
  job,
  paragraphs,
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
  onSubject: (value: string) => void;
  onBody: (value: string) => void;
  onRestore: () => void;
  onClose: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState<"email" | "subject" | "details" | "address" | "">("");
  const address = (toEmail || "").trim();
  const mailHref = `mailto:${address.includes("@") ? encodeURIComponent(address) : ""}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;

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
    <div ref={root} className="mt-3 scroll-mt-20 rounded-lg border border-line bg-card p-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-serif text-base">Email to this candidate</h3>
        <button type="button" className="text-xs text-pine underline" onClick={onClose}>
          Close
        </button>
      </div>
      {address.includes("@") && <p className="mt-1 truncate text-sm">To: {address}</p>}
      <label className="mt-2 block text-sm">
        Subject
        <Textarea className="mt-1 min-h-0 text-sm leading-5" rows={2} value={subject} onChange={(event) => onSubject(event.target.value)} />
      </label>
      <label className="mt-2 block text-sm">
        Message
        <Textarea className="mt-1 max-h-[38vh] min-h-0 text-sm leading-5" rows={8} value={body} onChange={(event) => onBody(event.target.value)} />
      </label>
      <div className="sticky bottom-2 z-10 mt-2 grid grid-cols-2 gap-2 rounded-lg border border-line bg-card p-2 shadow-sm">
        <Button asChild size="sm" className="col-span-2 h-11">
          <a href={mailHref}>Open in mail</a>
        </Button>
        <Button type="button" size="sm" className="h-11 whitespace-normal" onClick={() => void copyEmail()}>
          {copied === "email" ? "Copied" : "Copy email"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="h-11 whitespace-normal"
          onClick={() => {
            copyText(subject);
            setCopied("subject");
          }}
        >
          {copied === "subject" ? "Copied" : "Copy subject"}
        </Button>
        <Button type="button" size="sm" variant="outline" className="h-11 whitespace-normal" onClick={() => void copyJobDetails()}>
          {copied === "details" ? "Copied" : "Copy job details"}
        </Button>
        <Button
          type="button"
          size="sm"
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
        <Button type="button" size="sm" variant="outline" className="col-span-2 h-11" onClick={onRestore}>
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
  className = "font-medium text-pine hover:underline",
}: {
  person: MailPerson;
  job: OutreachJob;
  paragraphs?: string[];
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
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

  return (
    <div className="contents">
      <button type="button" className={className} disabled={busy} aria-expanded={open} onClick={() => void toggle()}>
        {busy ? "Opening…" : "Compose Email"}
      </button>
      {open && draft && (
        <div className="w-full min-w-full basis-full">
          <ComposeEmail
            subject={subject}
            body={body}
            toEmail={draft.email}
            job={draft.job}
            paragraphs={draft.paragraphs}
            onSubject={setSubject}
            onBody={setBody}
            onRestore={() => {
              setSubject(outreachSubject(draft.job));
              setBody(outreachBody(draft.person, draft.job));
            }}
            onClose={() => setOpen(false)}
          />
        </div>
      )}
    </div>
  );
}
