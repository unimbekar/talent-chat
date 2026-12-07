"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";

import { copyCandidateJobLink } from "@/lib/posting";

/** Copies the public careers link. Pasted into email it reads JobId - Name - Location. */
export function CopyJobLink({
  code,
  title,
  location,
  dense = false,
  className,
}: {
  code: string;
  title?: string | null;
  location?: string | null;
  dense?: boolean;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);
  const id = code.trim();
  if (!id) return null;
  const look =
    className ||
    (dense
      ? "inline-flex items-center gap-1 text-[11px] font-medium text-pine hover:underline"
      : "inline-flex items-center gap-1 text-sm text-pine underline");
  return (
    <button
      type="button"
      className={look}
      aria-label={`Copy the ${id} job link`}
      onClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
        void copyCandidateJobLink({
          requisition_code: id,
          title: title ?? null,
          location: location ?? null,
        }).then(() => setCopied(true));
      }}
    >
      {copied ? <Check className="h-3.5 w-3.5 shrink-0" aria-hidden /> : <Copy className="h-3.5 w-3.5 shrink-0" aria-hidden />}
      {copied ? "Copied" : "Copy Job Link"}
    </button>
  );
}
