"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";

import { copyText } from "@/components/candidate-mail";
import { Button } from "@/components/ui/button";

export type RequirementGaps = {
  mandatory?: string[] | null;
  desired?: string[] | null;
  title?: string[] | null;
};

type JobRef = {
  requisition_code: string;
  title?: string | null;
  location?: string | null;
};

function lines(value: string[] | null | undefined): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((line) => line.trim()).filter(Boolean);
}

export function missingRequirementsText(job: JobRef, gaps: RequirementGaps): string {
  const heading = [job.requisition_code, job.title?.trim(), job.location?.trim()].filter(Boolean).join(" - ");
  const mandatory = lines(gaps.mandatory);
  const desired = lines(gaps.desired);
  const title = lines(gaps.title);
  const parts = [`Missing requirements`, heading];
  if (mandatory.length === 0 && desired.length === 0 && title.length === 0) {
    parts.push("", "No requirements are missing.");
    return parts.filter((part) => part !== undefined).join("\n");
  }
  if (mandatory.length) parts.push("", "Mandatory", ...mandatory.map((line) => `- ${line}`));
  if (desired.length) parts.push("", "Desired", ...desired.map((line) => `- ${line}`));
  if (title.length) {
    parts.push("", `The job title asks for ${title.join(", ")}, which is not on this résumé.`);
  }
  return parts.join("\n");
}

async function loadGaps(code: string, candidateId: string): Promise<{ job: JobRef; gaps: RequirementGaps } | null> {
  const response = await fetch(
    `/api/admin/review?${new URLSearchParams({ code, candidate_id: candidateId })}`,
    { cache: "no-store" },
  );
  if (!response.ok) return null;
  const data = await response.json().catch(() => null);
  if (!data) return null;
  const listing = data.job || {};
  return {
    job: {
      requisition_code: code,
      title: listing.title ?? null,
      location: listing.location ?? null,
    },
    gaps: {
      mandatory: data.mandatory_missing,
      desired: data.desired_missing,
      title: data.title_missing,
    },
  };
}

/** Copies the requirement lines this résumé does not cover for one job. */
export function CopyMissingRequirements({
  job,
  candidateId,
  gaps,
  dense = false,
  variant = "link",
  className,
}: {
  job: JobRef;
  candidateId?: string;
  gaps?: RequirementGaps;
  dense?: boolean;
  variant?: "link" | "button";
  className?: string;
}) {
  const [label, setLabel] = useState("Copy missing requirements");
  const id = candidateId?.trim() || "";
  if (!gaps && !id) return null;

  async function copy() {
    const loaded = gaps ? { job, gaps } : await loadGaps(job.requisition_code, id);
    if (!loaded) {
      setLabel("Could not copy");
      return;
    }
    const named = {
      requisition_code: loaded.job.requisition_code || job.requisition_code,
      title: loaded.job.title || job.title,
      location: loaded.job.location || job.location,
    };
    copyText(missingRequirementsText(named, loaded.gaps));
    setLabel("Copied");
  }

  if (variant === "button") {
    return (
      <Button type="button" size="sm" variant="outline" className={className || "h-11 whitespace-normal"} onClick={() => void copy()}>
        {label === "Copied" ? "Copied" : label === "Could not copy" ? "Could not copy" : "Copy missing requirements"}
      </Button>
    );
  }

  const look =
    className ||
    (dense
      ? "inline-flex items-center gap-1 text-[11px] font-medium text-pine hover:underline"
      : "inline-flex items-center gap-1 text-sm text-pine underline");
  return (
    <button type="button" className={look} aria-label={`Copy missing requirements for ${job.requisition_code}`} onClick={() => void copy()}>
      {label === "Copied" ? <Check className="h-3.5 w-3.5 shrink-0" aria-hidden /> : <Copy className="h-3.5 w-3.5 shrink-0" aria-hidden />}
      {label}
    </button>
  );
}
