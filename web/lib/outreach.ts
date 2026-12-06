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
