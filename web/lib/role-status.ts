export function roleStatus(job: { funding?: string | null; proposal_deadline?: string | null }): string {
  if (job.funding !== "proposed") return "Funded";
  return job.proposal_deadline ? `Proposal · due ${formatDeadline(job.proposal_deadline)}` : "Proposal";
}

export function formatDeadline(value: string): string {
  const [year, month, day] = value.split("-").map(Number);
  if (!year || !month || !day) return value;
  return new Date(year, month - 1, day).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
