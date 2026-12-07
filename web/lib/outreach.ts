import { candidateJobUrl, escapeHtml } from "@/lib/posting";

export type OutreachPerson = {
  full_name: string | null;
  mandatory_pct: number | null;
  meets_bar: boolean;
  matched_lines?: string[];
};

export type OutreachJob = {
  requisition_code: string;
  title: string | null;
  location: string | null;
};

export type SkillFit = {
  line: string;
  years?: number | null;
};

export type ManagerPerson = {
  full_name: string | null;
  location?: string | null;
  mandatory?: SkillFit[];
  desired?: SkillFit[];
};

function firstName(fullName: string | null): string {
  const name = (fullName || "").trim();
  if (!name) return "";
  return name.split(/\s+/)[0];
}

function skillPhrase(line: string): string {
  const label = line.split(":")[0].trim();
  if (label.length >= 3 && label.length <= 70) return label;
  return line.length > 90 ? `${line.slice(0, 87).trim()}…` : line;
}

function skillSentence(lines: string[]): string {
  const phrases = lines.map(skillPhrase).filter(Boolean).slice(0, 4);
  if (phrases.length === 0) return "";
  if (phrases.length === 1) return phrases[0];
  return `${phrases.slice(0, -1).join(", ")} and ${phrases[phrases.length - 1]}`;
}

const OFFER = "Competitive HIGH Salaries + 10% 401(k) Match + Unlimited PTO";

export function outreachSubject(job: OutreachJob): string {
  const title = (job.title || "Open role").trim();
  const place = (job.location || "").trim();
  const head = place ? `${title} - ${place}` : title;
  return `${head} - FSP - ${OFFER}`;
}

export function outreachBody(person: OutreachPerson, job: OutreachJob): string {
  const name = firstName(person.full_name);
  const title = job.title || "this role";
  const place = (job.location || "").trim();
  const skills = skillSentence(person.matched_lines || []);
  const fit = skills
    ? `Your background in ${skills} is a very good fit for our ${title} role`
    : `Your background is a very good fit for our ${title} role`;
  const where = place ? ` in ${place}` : "";
  const apply = candidateJobUrl(job.requisition_code);

  return [
    name ? `Hello ${name},` : "Hello,",
    "",
    `${fit}${where} (${job.requisition_code}). This position requires an active TS/SCI clearance with a Full Scope Polygraph (FSP).`,
    "",
    "We can match your current salary and offer better salaries than what you get now. Spot bonuses and performance bonuses sit on top of that pay.",
    "",
    "💰 Competitive HIGH Salaries",
    "🎯 Spot bonuses and performance bonuses",
    "📈 10% 401(k) Match",
    "🌴 Unlimited PTO",
    "🏥 100% Employer-Paid Employee Medical Insurance",
    "🤝 Referral bonus of up to $10,000",
    "",
    "If this is a step up from where you are, reply to this note. I can walk you through the role, the pay, and the bonus.",
    "",
    `Apply: ${apply}`,
    "",
    "Kind regards,",
    "Janus Soft Recruiting",
  ].join("\n");
}

function yearsPhrase(years: number): string {
  const shown = Number.isInteger(years) ? String(years) : String(years);
  return `${shown} ${years === 1 ? "year" : "years"}`;
}

function fitPhrase(item: SkillFit): string {
  const phrase = skillPhrase(item.line);
  if (typeof item.years === "number" && Number.isFinite(item.years) && item.years > 0) {
    return `${phrase} (${yearsPhrase(item.years)})`;
  }
  return phrase;
}

function fitLines(items: SkillFit[] | undefined): { lines: string[]; more: boolean } {
  const seen = new Set<string>();
  const lines: string[] = [];
  let extra = 0;
  for (const item of items || []) {
    const phrase = fitPhrase(item);
    const key = phrase.toLowerCase();
    if (!phrase || seen.has(key)) continue;
    seen.add(key);
    if (lines.length >= 12) {
      extra += 1;
      continue;
    }
    lines.push(phrase);
  }
  return { lines, more: extra > 0 };
}

function bulletBlock(intro: string, items: string[]): string {
  return [intro, ...items.map((item) => `• ${item}`)].join("\n");
}

export function managerSubject(person: ManagerPerson, job: OutreachJob): string {
  const name = (person.full_name || "").trim() || "a candidate";
  const title = (job.title || "an open role").trim();
  const code = (job.requisition_code || "").trim();
  const role = code ? `${title} (${code})` : title;
  return `Please consider ${name} for ${role}`;
}

export function managerBody(person: ManagerPerson, job: OutreachJob): string {
  const full = (person.full_name || "").trim();
  const name = full || "this candidate";
  const first = firstName(full) || name;
  const title = (job.title || "this role").trim();
  const place = (job.location || "").trim();
  const where = place ? ` in ${place}` : "";
  const code = (job.requisition_code || "").trim();
  const role = code ? `${title} role${where} (${code})` : `${title} role${where}`;
  const based = (person.location || "").trim();
  const who = full && based ? `${full}, based in ${based},` : name;
  const mandatory = fitLines(person.mandatory);
  const desired = fitLines(person.desired);
  const sections = [
    "Hello,",
    "",
    `I would like you to consider ${who} for the ${role}. ${first} is a strong person for this opening, and I would value your review.`,
  ];
  if (mandatory.lines.length > 0) {
    const lines = mandatory.more ? [...mandatory.lines, "The résumé covers further mandatory requirements on this posting."] : mandatory.lines;
    sections.push("", bulletBlock(`${first} meets these mandatory requirements:`, lines));
  }
  if (desired.lines.length > 0) {
    const lines = desired.more ? [...desired.lines, "The résumé covers further desired skills on this posting."] : desired.lines;
    sections.push("", bulletBlock(`${first} also meets these desired skills:`, lines));
  }
  if (mandatory.lines.length === 0 && desired.lines.length === 0) {
    sections.push("", `${first} is ready for you to review against this opening. I can walk through the résumé with you.`);
  }
  sections.push(
    "",
    "Desired rate: [enter rate]",
    "",
    "I can send the résumé and answer any questions before you decide. I recommend moving forward with a conversation.",
    "",
    "Kind regards,",
    "Janus Soft Recruiting",
  );
  return sections.join("\n");
}

export function outreachHtml(body: string): string {
  return body
    .split(/\n{2,}/)
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const linked = escapeHtml(part).replace(
        /https?:\/\/[^\s<]+/g,
        (url) => `<a href="${url}">${url}</a>`,
      );
      return `<p>${linked.replace(/\n/g, "<br>")}</p>`;
    })
    .join("");
}
