"use client";

import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import { Check, ChevronDown, FileUp, Info, RefreshCw, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { roleStatus } from "@/lib/role-status";

export type OpenRole = {
  requisition_code: string;
  title: string | null;
  location: string | null;
  funding?: string | null;
  proposal_deadline?: string | null;
  blurb?: string;
};

type Tool = { name: string; have: boolean };
type Item = { line: string; label: string | null; text: string; met: boolean; tools: Tool[] };
type Coverage = { pct: number | null; hit: number; total: number; items: Item[] };
type Check = {
  verdict: "strong" | "partial" | "low" | "unknown";
  required: Coverage;
  desired: Coverage;
  title_tools: Tool[];
  title_ok: boolean;
  missing_tools: string[];
  found_skills: string[];
};

function tomorrow(): string {
  const date = new Date();
  date.setDate(date.getDate() + 14);
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

function size(bytes: number): string {
  return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

const STEPS = [
  { id: "resume", label: "Résumé" },
  { id: "you", label: "About you" },
  { id: "role", label: "This role" },
] as const;

const SITES = ["Chantilly, VA", "Herndon, VA", "Tysons, VA", "McLean, VA", "Dulles, VA", "Ashburn, VA", "Reston, VA", "Bethesda, MD"];

const STATES = [
  "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME",
  "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI",
  "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
];

const CLEARANCES = [
  { id: "ts_sci_fsp", label: "TS/SCI with a full-scope polygraph" },
  { id: "ts_sci_ci", label: "TS/SCI with a CI polygraph" },
  { id: "ts_sci", label: "TS/SCI, no polygraph" },
  { id: "top_secret", label: "Top Secret" },
  { id: "secret", label: "Secret" },
  { id: "public_trust", label: "Public Trust" },
  { id: "other", label: "Another clearance" },
  { id: "none", label: "No clearance yet" },
];

const HEARD = [
  { id: "recruiter", label: "A recruiter reached out" },
  { id: "colleague", label: "Someone I work with" },
  { id: "linkedin", label: "LinkedIn" },
  { id: "clearancejobs", label: "ClearanceJobs" },
  { id: "careers", label: "This careers page" },
  { id: "board", label: "Another job board" },
  { id: "other", label: "Somewhere else" },
];

const DEGREE_LEVELS = [
  { id: "associate", label: "Associate" },
  { id: "bachelors", label: "Bachelor's" },
  { id: "masters", label: "Master's" },
  { id: "doctorate", label: "Doctorate" },
];

type Degree = { level: string; name: string; school: string; year: string };

const LEADS = [
  "We compare your résumé with this role before you fill in anything else.",
  "Name, where you live, and the experience a recruiter should see beside the match.",
  "Pay, timing, and the cities you will actually work in. Then send it.",
];

function suggestedSite(location: string | null): string | null {
  if (!location) return null;
  const text = location.toLowerCase();
  return SITES.find((site) => text.includes(site.split(",")[0].toLowerCase())) || null;
}

function degreeIssue(rows: Degree[]): string {
  const yearMax = new Date().getFullYear() + 1;
  for (const row of rows) {
    const started = Boolean(row.level || row.name.trim() || row.school.trim() || row.year.trim());
    if (!started) continue;
    const year = Number(row.year);
    if (!row.level || row.name.trim().length < 2 || row.school.trim().length < 2 || !Number.isInteger(year) || year < 1950 || year > yearMax) {
      return "Finish each degree, or remove it.";
    }
  }
  return "";
}

export function ApplyDialog({ job, onClose }: { job: OpenRole; onClose: () => void }) {
  const [step, setStep] = useState(0);
  const [stepError, setStepError] = useState("");
  const [clearance, setClearance] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [checking, setChecking] = useState(false);
  const [check, setCheck] = useState<Check | null>(null);
  const [checkError, setCheckError] = useState("");
  const [claims, setClaims] = useState<Record<string, string>>({});
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [city, setCity] = useState("");
  const [stateCode, setStateCode] = useState("");
  const [years, setYears] = useState("");
  const [months, setMonths] = useState("0");
  const [lastTs, setLastTs] = useState("");
  const [lastFsp, setLastFsp] = useState("");
  const [recent, setRecent] = useState("");
  const [degrees, setDegrees] = useState<Degree[]>([]);
  const [programs, setPrograms] = useState("");
  const [salary, setSalary] = useState("");
  const [start, setStart] = useState(tomorrow);
  const [sites, setSites] = useState<string[]>(() => {
    const site = suggestedSite(job.location);
    return site ? [site] : [];
  });
  const [hybrid, setHybrid] = useState(false);
  const [similar, setSimilar] = useState(false);
  const [interview, setInterview] = useState("");
  const [heard, setHeard] = useState("");
  const [referrer, setReferrer] = useState("");
  const [note, setNote] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const eligible = clearance === "ts_sci_fsp";
  const needsReferrer = heard === "recruiter" || heard === "colleague";

  async function runCheck(chosen: File) {
    setChecking(true);
    setCheck(null);
    setCheckError("");
    const form = new FormData();
    form.set("requisition_code", job.requisition_code);
    form.set("file", chosen);
    try {
      const response = await fetch("/api/public/apply/check", { method: "POST", body: form });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setCheckError(body?.message || "The résumé could not be checked. You can still apply.");
        return;
      }
      setCheck(body as Check);
    } catch {
      setCheckError("The résumé could not be checked. You can still apply.");
    } finally {
      setChecking(false);
    }
  }

  function onFile(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0] || null;
    setFile(chosen);
    setClaims({});
    if (chosen) void runCheck(chosen);
    else {
      setCheck(null);
      setCheckError("");
    }
  }

  function problem(): string {
    if (step === 0) {
      if (!file) return "Choose a résumé to continue.";
      if (!clearance) return "Select your clearance to continue.";
      if (!eligible) return "This role is only open to people who hold TS/SCI with a full-scope polygraph today.";
      return "";
    }
    if (step === 1) {
      if (first.trim().length < 1 || last.trim().length < 1) return "Enter your first and last name.";
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) return "Enter an email address.";
      if (phone.trim().length < 7) return "Enter a phone number.";
      if (city.trim().length < 2 || !stateCode) return "Enter the city and state where you live.";
      const yearCount = Number(years);
      const monthCount = Number(months);
      if (years.trim() === "" || !Number.isInteger(yearCount) || yearCount < 0 || yearCount > 60) return "Years of experience must be from 0 to 60.";
      if (!Number.isInteger(monthCount) || monthCount < 0 || monthCount > 11) return "Months of experience must be from 0 to 11.";
      return degreeIssue(degrees);
    }
    const pay = Number(salary.replace(/[^0-9]/g, ""));
    if (!Number.isInteger(pay) || pay < 1 || pay > 5000000) return "Enter a yearly salary between 1 and 5,000,000.";
    if (!start) return "Choose the date you can start.";
    if (sites.length === 0) return "Choose at least one city where you can work on site.";
    if (interview.trim().length < 3) return "Add a short note about when you can interview.";
    if (!heard) return "Tell us how this role reached you.";
    if (needsReferrer && referrer.trim().length < 2) return "Add the name of the person who pointed you here.";
    return "";
  }

  const issue = problem();

  useEffect(() => {
    if (stepError && !issue) setStepError("");
  }, [issue, stepError]);

  useEffect(() => {
    sheet.current?.scrollTo({ top: 0, behavior: "smooth" });
  }, [step]);

  useEffect(() => {
    closeButton.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
    };
  }, [onClose]);

  function goNext() {
    if (step === 0 && checking) {
      setStepError("Job Matching is still reading the résumé.");
      return;
    }
    const issue = problem();
    if (issue) {
      setStepError(issue);
      return;
    }
    setStepError("");
    setError("");
    setStep((current) => Math.min(current + 1, STEPS.length - 1));
  }

  function goBack() {
    setStepError("");
    setError("");
    setStep((current) => Math.max(current - 1, 0));
  }

  function toggleSite(site: string) {
    setSites((current) => (current.includes(site) ? current.filter((item) => item !== site) : [...current, site]));
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (step < STEPS.length - 1) {
      goNext();
      return;
    }
    const issue = problem();
    if (issue || !file || busy) {
      setStepError(issue);
      return;
    }
    setBusy(true);
    setError("");
    setStepError("");
    const form = new FormData();
    form.set("requisition_code", job.requisition_code);
    form.set("full_name", `${first.trim()} ${last.trim()}`);
    form.set("email", email.trim());
    form.set("phone", phone.trim());
    form.set("location", `${city.trim()}, ${stateCode}`);
    form.set("salary_usd", salary.replace(/[^0-9]/g, ""));
    form.set("start_on", start);
    form.set("years_experience", String(Number(years)));
    form.set("fsp", "yes");
    form.set("last_tssci_on", lastTs);
    form.set("last_fsp_on", lastFsp);
    form.set("note", note.trim());
    form.set("file", file);
    form.set(
      "profile",
      JSON.stringify({
        first_name: first.trim(),
        last_name: last.trim(),
        city: city.trim(),
        state: stateCode,
        clearance: "ts_sci_fsp",
        cleared_recently: recent,
        months_experience: Number(months),
        degrees: degrees
          .filter((row) => row.level && row.name.trim() && row.school.trim() && row.year.trim())
          .map((row) => ({ level: row.level, name: row.name.trim(), school: row.school.trim(), year: Number(row.year) })),
        programs: programs.trim(),
        sites,
        hybrid,
        similar_roles: similar,
        heard_from: heard,
        referrer: needsReferrer ? referrer.trim() : "",
        interview_window: interview.trim(),
      }),
    );
    const notes = Object.entries(claims)
      .map(([line, text]) => ({ line, justification: text.trim() }))
      .filter((item) => item.justification);
    if (notes.length) form.set("justifications", JSON.stringify(notes));
    try {
      const response = await fetch("/api/public/apply", { method: "POST", body: form });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(body?.detail?.message || body?.message || "The application was not sent.");
        return;
      }
      setDone(body.message || "You are submitted for this role.");
    } catch {
      setError("The application was not sent.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/45 backdrop-blur-[2px]" role="dialog" aria-modal="true" aria-labelledby="apply-title">
      <div className="careers-sheet careers-drawer flex h-[100dvh] w-full max-w-full flex-col overflow-hidden rounded-none sm:max-w-[34rem] sm:rounded-l-3xl lg:max-w-[38rem]">
        <div className="desk-line flex items-start justify-between gap-3 border-b px-5 py-4">
          <div className="min-w-0">
            <p className="careers-kicker">Apply</p>
            <h2 id="apply-title" className="desk-text mt-2 text-2xl font-medium tracking-tight">
              {job.title || "Open role"}
            </h2>
            <p className="desk-faint text-sm">
              <span className="careers-code font-mono">{job.requisition_code}</span>
              {job.location ? ` · ${job.location}` : ""}
              {` · ${roleStatus(job)}`}
            </p>
          </div>
          <button ref={closeButton} type="button" onClick={onClose} className="desk-faint desk-hover rounded-lg p-1" aria-label="Close">
            <X className="size-5" />
          </button>
        </div>
        {done ? (
          <div className="px-5 py-8">
            <p className="desk-text text-2xl font-medium tracking-tight">Application received</p>
            <p className="desk-muted mt-2 text-sm leading-6">{done}</p>
            <Button type="button" className="careers-action mt-6" onClick={onClose}>
              Back to open roles
            </Button>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="flex min-h-0 flex-1 flex-col">
            <div ref={sheet} className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 py-5">
            <div>
              <div className="flex gap-1.5" aria-hidden="true">
                {STEPS.map((item, index) => (
                  <span key={item.id} className={`h-1 flex-1 rounded-full bg-current ${index <= step ? "" : "opacity-20"}`} />
                ))}
              </div>
              <div className="mt-3 flex items-center justify-between gap-3">
                <p className="careers-kicker">{STEPS[step].label}</p>
                <p className="desk-faint text-xs">
                  {step + 1} of {STEPS.length}
                </p>
              </div>
              <p className="desk-muted mt-2 text-sm leading-5">{LEADS[step]}</p>
            </div>
            {step > 0 && file && (
              <button type="button" onClick={() => setStep(0)} className="desk-surface flex items-center justify-between gap-3 rounded-2xl px-4 py-3 text-left">
                <span>
                  <span className="desk-text block truncate text-sm font-medium">{file.name}</span>
                  <span className="desk-faint block text-xs">
                    {check && check.required.total > 0
                      ? `${check.required.hit} of ${check.required.total} required lines on the résumé`
                      : "Résumé attached"}
                  </span>
                </span>
                <span className="desk-accent shrink-0 text-xs font-medium">Review</span>
              </button>
            )}
            {step === 0 && (
              <section aria-labelledby="resume-step" className="grid gap-3">
                <div className="flex items-baseline justify-between gap-3">
                  <p id="resume-step" className="desk-text text-sm font-medium">
                    Résumé
                  </p>
                  <p className="desk-faint text-[11px]">PDF, DOC, DOCX, or TXT</p>
                </div>
                <label
                  className={`desk-field flex cursor-pointer items-center gap-3 rounded-2xl px-4 ${file ? "py-3" : "py-5"}`}
                  style={file ? undefined : { borderStyle: "dashed" }}
                  htmlFor="apply-resume"
                >
                  <span className="desk-surface grid size-10 shrink-0 place-items-center rounded-xl">
                    <FileUp className="desk-accent size-5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    {file ? (
                      <>
                        <span className="desk-text block truncate text-sm font-medium">{file.name}</span>
                        <span className="desk-faint block text-xs">{size(file.size)} · checked against this role</span>
                      </>
                    ) : (
                      <>
                        <span className="desk-text block text-sm font-medium">Choose your résumé</span>
                        <span className="desk-faint block text-xs">Janus Soft Job Matching runs as soon as the file is chosen.</span>
                      </>
                    )}
                  </span>
                  {file && (
                    <span className="desk-accent inline-flex items-center gap-1 text-xs font-medium">
                      <RefreshCw className="size-3.5" /> Replace
                    </span>
                  )}
                  <input
                    ref={fileInput}
                    id="apply-resume"
                    type="file"
                    accept=".pdf,.doc,.docx,.txt,application/pdf"
                    className="sr-only"
                    onChange={onFile}
                  />
                </label>
                {checking && <CheckSkeleton />}
                {checkError && <p className="desk-warn desk-surface rounded-xl px-3 py-2 text-sm">{checkError}</p>}
                {check && (
                  <CheckPanel
                    check={check}
                    claims={claims}
                    onClaim={(key, value) =>
                      setClaims((current) => {
                        const next = { ...current };
                        if (value == null) delete next[key];
                        else next[key] = value;
                        return next;
                      })
                    }
                    onReplace={() => fileInput.current?.click()}
                  />
                )}
                <label className="text-sm">
                  <span className="desk-muted mb-1 block">Clearance you hold today</span>
                  <select value={clearance} onChange={(event) => setClearance(event.target.value)} className="desk-field h-10 w-full rounded-xl px-3 text-sm outline-none">
                    <option value="">Select a clearance</option>
                    {CLEARANCES.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </label>
                {clearance && !eligible && (
                  <p className="desk-miss text-sm leading-5" role="alert">
                    This role is only open to people who hold TS/SCI with a full-scope polygraph today. If that changes, you can apply again.
                  </p>
                )}
                {eligible && <p className="desk-ok text-sm">You can continue. The next steps ask how to reach you and where you can work.</p>}
              </section>
            )}
            {step === 1 && (
              <section className="grid gap-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Text label="First name" value={first} onChange={setFirst} autoComplete="given-name" />
                  <Text label="Last name" value={last} onChange={setLast} autoComplete="family-name" />
                  <Text label="Email" value={email} onChange={setEmail} type="email" autoComplete="email" />
                  <Text label="Phone" value={phone} onChange={setPhone} type="tel" autoComplete="tel" />
                  <Text label="City" value={city} onChange={setCity} autoComplete="address-level2" placeholder="Herndon" />
                  <label className="text-sm">
                    <span className="desk-muted mb-1 block">State</span>
                    <select value={stateCode} onChange={(event) => setStateCode(event.target.value)} autoComplete="address-level1" className="desk-field h-10 w-full rounded-xl px-3 text-sm outline-none">
                      <option value="">State</option>
                      {STATES.map((code) => (
                        <option key={code} value={code}>
                          {code}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Text label="Years of relevant experience" value={years} onChange={setYears} inputMode="numeric" placeholder="8" />
                  <label className="text-sm">
                    <span className="desk-muted mb-1 block">Months past that year</span>
                    <select value={months} onChange={(event) => setMonths(event.target.value)} className="desk-field h-10 w-full rounded-xl px-3 text-sm outline-none">
                      {Array.from({ length: 12 }, (_, index) => (
                        <option key={index} value={String(index)}>
                          {index}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Text label="Last TS/SCI date (optional)" value={lastTs} onChange={setLastTs} type="date" />
                  <Text label="Last full-scope polygraph date (optional)" value={lastFsp} onChange={setLastFsp} type="date" />
                </div>
                <fieldset>
                  <legend className="desk-muted text-sm">In the last two years, have you worked under this clearance?</legend>
                  <div className="mt-2 flex gap-2">
                    {[
                      ["yes", "Yes"],
                      ["no", "No"],
                    ].map(([id, label]) => (
                      <button key={id} type="button" aria-pressed={recent === id} onClick={() => setRecent(recent === id ? "" : id)} className={`rounded-full px-3 py-1.5 text-sm ${recent === id ? "desk-bubble desk-text" : "desk-surface desk-muted"}`}>
                        {label}
                      </button>
                    ))}
                  </div>
                </fieldset>
                <div className="grid gap-2">
                  <div className="flex items-baseline justify-between gap-3">
                    <p className="desk-text text-sm font-medium">Degrees you have finished</p>
                    <button
                      type="button"
                      className="desk-accent text-sm font-medium"
                      onClick={() => setDegrees((current) => [...current, { level: "", name: "", school: "", year: "" }])}
                    >
                      Add a degree
                    </button>
                  </div>
                  {degrees.length === 0 && <p className="desk-faint text-xs">Optional. Add one only if a degree was conferred.</p>}
                  {degrees.map((row, index) => (
                    <div key={index} className="desk-surface grid gap-2 rounded-2xl p-3 sm:grid-cols-2">
                      <select
                        value={row.level}
                        aria-label="Degree"
                        onChange={(event) => setDegrees((current) => current.map((item, itemIndex) => (itemIndex === index ? { ...item, level: event.target.value } : item)))}
                        className="desk-field h-10 rounded-xl px-3 text-sm outline-none"
                      >
                        <option value="">Degree</option>
                        {DEGREE_LEVELS.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                      <Input
                        value={row.year}
                        inputMode="numeric"
                        aria-label="Year conferred"
                        placeholder="Year"
                        onChange={(event) => setDegrees((current) => current.map((item, itemIndex) => (itemIndex === index ? { ...item, year: event.target.value } : item)))}
                      />
                      <Input
                        value={row.name}
                        aria-label="Field of study"
                        placeholder="Field of study"
                        className="sm:col-span-2"
                        onChange={(event) => setDegrees((current) => current.map((item, itemIndex) => (itemIndex === index ? { ...item, name: event.target.value } : item)))}
                      />
                      <Input
                        value={row.school}
                        aria-label="School"
                        placeholder="School"
                        className="sm:col-span-2"
                        onChange={(event) => setDegrees((current) => current.map((item, itemIndex) => (itemIndex === index ? { ...item, school: event.target.value } : item)))}
                      />
                      <button type="button" className="desk-faint text-left text-xs" onClick={() => setDegrees((current) => current.filter((_, itemIndex) => itemIndex !== index))}>
                        Remove this degree
                      </button>
                    </div>
                  ))}
                </div>
                <label className="text-sm">
                  <span className="desk-muted mb-1 block">Programs you have supported (optional)</span>
                  <Input value={programs} maxLength={400} placeholder="Names from the last five years" onChange={(event) => setPrograms(event.target.value)} />
                </label>
              </section>
            )}
            {step === 2 && (
              <section className="grid gap-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Text label="Desired yearly salary" value={salary} onChange={setSalary} inputMode="numeric" placeholder="165000" />
                  <Text label="Date you can start" value={start} onChange={setStart} type="date" />
                </div>
                <fieldset>
                  <legend className="desk-text text-sm font-medium">Cities where you can work on site</legend>
                  <p className="desk-faint mt-1 text-xs">Choose every city that works. The role you opened is already selected when it matches.</p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {SITES.map((site) => {
                      const on = sites.includes(site);
                      return (
                        <button key={site} type="button" aria-pressed={on} onClick={() => toggleSite(site)} className={`rounded-full px-3 py-1.5 text-sm ${on ? "desk-bubble desk-text" : "desk-surface desk-muted"}`}>
                          {site}
                        </button>
                      );
                    })}
                  </div>
                </fieldset>
                <div className="flex flex-col gap-2">
                  <button type="button" aria-pressed={hybrid} onClick={() => setHybrid((value) => !value)} className={`rounded-2xl px-4 py-3 text-left text-sm ${hybrid ? "desk-bubble desk-text" : "desk-surface desk-muted"}`}>
                    A hybrid week works for me
                  </button>
                  <button type="button" aria-pressed={similar} onClick={() => setSimilar((value) => !value)} className={`rounded-2xl px-4 py-3 text-left text-sm ${similar ? "desk-bubble desk-text" : "desk-surface desk-muted"}`}>
                    Also consider me for similar open roles
                  </button>
                </div>
                <label className="text-sm">
                  <span className="desk-muted mb-1 block">When you can interview</span>
                  <textarea value={interview} maxLength={180} rows={2} onChange={(event) => setInterview(event.target.value)} placeholder="Weekday mornings, or Thursday after 2" className="field w-full rounded-xl px-3 py-2 text-sm outline-none" />
                </label>
                <label className="text-sm">
                  <span className="desk-muted mb-1 block">How this role reached you</span>
                  <select value={heard} onChange={(event) => setHeard(event.target.value)} className="desk-field h-10 w-full rounded-xl px-3 text-sm outline-none">
                    <option value="">Select one</option>
                    {HEARD.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </label>
                {needsReferrer && <Text label="Who should we thank?" value={referrer} onChange={setReferrer} placeholder="Their name" />}
                <label className="text-sm">
                  <span className="desk-muted mb-1 block">Anything else (optional)</span>
                  <textarea value={note} maxLength={1000} rows={3} onChange={(event) => setNote(event.target.value)} placeholder="A sentence on why this role, if you want." className="field w-full rounded-xl px-3 py-2 text-sm outline-none" />
                </label>
              </section>
            )}
            {(stepError || error) && (
              <p className="desk-pill-miss rounded-xl px-3 py-2 text-sm" role="alert">
                {error || stepError}
              </p>
            )}
            </div>
            <div className="desk-line flex items-center justify-between gap-2 border-t px-5 py-4">
              {step === 0 ? (
                <Button type="button" variant="outline" className="careers-quiet" onClick={onClose}>
                  Cancel
                </Button>
              ) : (
                <Button type="button" variant="outline" className="careers-quiet" onClick={goBack}>
                  Back
                </Button>
              )}
              {step < STEPS.length - 1 ? (
                <Button type="button" className="careers-action" onClick={goNext} disabled={step === 0 && checking}>
                  {step === 0 && checking ? "Reading résumé…" : "Continue"}
                </Button>
              ) : (
                <Button type="submit" className="careers-action" disabled={busy}>
                  {busy ? "Sending…" : "Send application"}
                </Button>
              )}
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

function CheckSkeleton() {
  return (
    <div className="desk-surface flex items-center gap-4 rounded-2xl px-4 py-4" aria-label="Matching your résumé to this role">
      <span className="desk-shimmer size-14 shrink-0 rounded-full" />
      <span className="flex-1 space-y-2">
        <span className="desk-faint text-[11px] font-medium uppercase tracking-[0.16em]">Janus Soft Job Matching</span>
        <span className="desk-shimmer block h-3 w-1/2 rounded" />
        <span className="desk-shimmer block h-3 w-4/5 rounded" />
      </span>
    </div>
  );
}

const VERDICT: Record<Check["verdict"], string> = {
  strong: "Strong match",
  partial: "Partial match",
  low: "Several requirements are missing",
  unknown: "No separate requirements",
};

function verdictDetail(check: Check): string {
  const { hit, total } = check.required;
  if (check.verdict === "unknown" || !total) return "This posting does not list requirements line by line.";
  if (hit === total) return `Your résumé shows all ${total} required qualifications for this role.`;
  return `Your résumé shows ${hit} of ${total} required qualifications. The ones it does not show are listed first.`;
}

function Ring({ hit, total }: { hit: number; total: number }) {
  const share = total ? hit / total : 0;
  const radius = 24;
  const length = 2 * Math.PI * radius;
  const tone = share >= 0.9 ? "desk-ok" : share >= 0.5 ? "desk-accent" : "desk-miss";
  return (
    <span className={`relative grid size-16 shrink-0 place-items-center ${tone}`} role="img" aria-label={`${hit} of ${total} requirements shown`}>
      <svg viewBox="0 0 56 56" className="absolute inset-0 size-16 -rotate-90">
        <circle cx="28" cy="28" r={radius} fill="none" stroke="currentColor" strokeOpacity="0.16" strokeWidth="5" />
        <circle
          cx="28"
          cy="28"
          r={radius}
          fill="none"
          stroke="currentColor"
          strokeWidth="5"
          strokeLinecap="round"
          strokeDasharray={`${length * share} ${length}`}
          style={{ transition: "stroke-dasharray 600ms ease" }}
        />
      </svg>
      <span className="desk-text text-sm font-semibold tabular-nums">
        {hit}/{total}
      </span>
    </span>
  );
}

function itemKey(item: Item): string {
  const name = item.label ? `${item.label}: ${item.text}` : item.text;
  return name.slice(0, 180);
}

function CheckPanel({
  check,
  claims,
  onClaim,
  onReplace,
}: {
  check: Check;
  claims: Record<string, string>;
  onClaim: (key: string, note: string | null) => void;
  onReplace: () => void;
}) {
  const [showCoveredDesired, setShowCoveredDesired] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const missingTitle = check.title_tools.filter((tool) => !tool.have);
  const required = [...check.required.items].sort((a, b) => Number(a.met) - Number(b.met));
  const desiredMissing = check.desired.items.filter((item) => !item.met);
  const desiredCovered = check.desired.items.filter((item) => item.met);

  useEffect(() => {
    panel.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, []);

  return (
    <div ref={panel} className="desk-surface-strong animate-fade-up overflow-hidden rounded-2xl">
      <div className="flex items-center gap-4 px-4 py-4">
        {check.required.total > 0 ? <Ring hit={check.required.hit} total={check.required.total} /> : null}
        <div className="min-w-0">
          <p className="desk-accent text-[11px] font-medium uppercase tracking-[0.16em]">Janus Soft Job Matching</p>
          <p className="desk-text mt-1 font-medium">{VERDICT[check.verdict]}</p>
          <p className="desk-muted text-sm leading-5">{verdictDetail(check)}</p>
          {check.desired.total > 0 && (
            <p className="desk-faint mt-1 text-xs">
              Desired skills: {check.desired.hit} of {check.desired.total}
            </p>
          )}
        </div>
      </div>
      {missingTitle.length > 0 && (
        <p className="desk-pill-miss mx-4 mb-3 rounded-xl px-3 py-2 text-sm">
          The job title names {missingTitle.map((tool) => tool.name).join(", ")}. Your résumé does not mention {missingTitle.length === 1 ? "it" : "them"}.
        </p>
      )}
      {required.length > 0 && (
        <div>
          <p className="desk-muted px-4 pb-1 text-[11px] font-medium uppercase tracking-[0.14em]">Required</p>
          <ul className="desk-line divide-y border-t">
            {required.map((item) => (
              <Requirement key={item.line || itemKey(item)} item={item} claim={claims[item.line]} onClaim={(note) => onClaim(item.line, note)} />
            ))}
          </ul>
        </div>
      )}
      {desiredMissing.length > 0 && (
        <div className="desk-line border-t">
          <p className="desk-muted px-4 pb-1 pt-3 text-[11px] font-medium uppercase tracking-[0.14em]">Desired, not shown</p>
          <ul className="desk-line divide-y border-t">
            {desiredMissing.map((item) => (
              <Requirement key={item.line || itemKey(item)} item={item} claim={claims[item.line]} onClaim={(note) => onClaim(item.line, note)} />
            ))}
          </ul>
        </div>
      )}
      {desiredCovered.length > 0 && (
        <div className="desk-line border-t">
          <button type="button" onClick={() => setShowCoveredDesired((value) => !value)} aria-expanded={showCoveredDesired} className="desk-hover flex w-full items-center justify-between px-4 py-2.5 text-left text-sm">
            <span className="desk-muted">Desired skills your résumé shows ({desiredCovered.length})</span>
            <ChevronDown className={`desk-faint size-4 transition ${showCoveredDesired ? "rotate-180" : ""}`} />
          </button>
          {showCoveredDesired && (
            <ul className="desk-line divide-y border-t">
              {desiredCovered.map((item) => (
                <Requirement key={itemKey(item)} item={item} />
              ))}
            </ul>
          )}
        </div>
      )}
      <div className="desk-line flex gap-2.5 border-t px-4 py-3">
        <Info className="desk-faint mt-0.5 size-4 shrink-0" />
        <p className="desk-faint text-xs leading-5">
          Job Matching reads the words on your résumé. Update the file and{" "}
          <button type="button" onClick={onReplace} className="desk-accent font-medium underline-offset-2 hover:underline">
            replace it
          </button>{" "}
          to score again. For a requirement it does not show, you can write how you meet it. A full sentence is saved with the application. Leave it blank if you have nothing to add. The résumé is kept only when you submit.
        </p>
      </div>
    </div>
  );
}

function Requirement({ item, claim, onClaim }: { item: Item; claim?: string; onClaim?: (note: string | null) => void }) {
  return (
    <li className="desk-line flex gap-3 px-4 py-3">
      <span className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded-full ${item.met ? "desk-pill-ok" : "desk-pill-miss"}`}>
        {item.met ? <Check className="size-3" /> : <X className="size-3" />}
      </span>
      <div className="min-w-0 flex-1">
        <p className="desk-text text-sm leading-5">
          {item.label && <span className="font-medium">{item.label}. </span>}
          <span className={item.label ? "desk-muted" : undefined}>{item.text}</span>
        </p>
        {item.tools.length > 0 && (
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {item.tools.map((tool) => (
              <span key={tool.name} className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${tool.have ? "desk-pill-ok" : "desk-pill-miss"}`}>
                {tool.have ? <Check className="size-3" /> : <X className="size-3" />}
                {tool.name}
              </span>
            ))}
          </div>
        )}
        {!item.met && onClaim && (
          <label className="mt-2 block">
            <span className="desk-muted text-xs">How you meet this, if the résumé does not show it</span>
            <textarea
              value={claim || ""}
              maxLength={2000}
              rows={3}
              onChange={(event) => onClaim(event.target.value)}
              placeholder="Optional. Write a full sentence, or leave this blank."
              className="desk-field mt-1 w-full rounded-lg px-2.5 py-1.5 text-xs leading-5 outline-none"
            />
          </label>
        )}
      </div>
    </li>
  );
}

function Text({
  label,
  value,
  onChange,
  type = "text",
  placeholder,
  autoComplete,
  inputMode,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  placeholder?: string;
  autoComplete?: string;
  inputMode?: "numeric" | "text";
}) {
  return (
    <label className="text-sm">
      <span className="desk-muted mb-1 block">{label}</span>
      <Input value={value} type={type} placeholder={placeholder} autoComplete={autoComplete} inputMode={inputMode} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}
