"use client";

import { useEffect, useMemo, useState } from "react";
import { FileText, Folder, Search } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  downloadLibraryFiles,
  fileKind,
  fileSize,
  libraryError,
  type LibraryDocument,
  type LibraryListing,
} from "@/lib/library";

export function LibraryPicker({
  open,
  onClose,
  onAttach,
}: {
  open: boolean;
  onClose: () => void;
  onAttach: (documents: LibraryDocument[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [listing, setListing] = useState<LibraryListing | null>(null);
  const [folderId, setFolderId] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<string, LibraryDocument>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setFolderId(null);
    setPicked({});
    setError("");
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let gone = false;
    const params = new URLSearchParams();
    if (query.trim()) params.set("q", query.trim());
    else if (folderId) params.set("folder_id", folderId);
    fetch(`/api/admin/library?${params}`)
      .then(async (response) => {
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(libraryError(data, "The library could not be opened."));
        return data as LibraryListing;
      })
      .then((data) => {
        if (!gone) setListing(data);
      })
      .catch((reason: Error) => {
        if (!gone) setError(reason.message);
      });
    return () => {
      gone = true;
    };
  }, [open, query, folderId]);

  const chosen = useMemo(() => Object.values(picked), [picked]);

  if (!open) return null;

  function toggle(document: LibraryDocument) {
    setPicked((current) => {
      const next = { ...current };
      if (next[document.id]) delete next[document.id];
      else next[document.id] = document;
      return next;
    });
  }

  async function attach() {
    if (chosen.length === 0) return;
    setBusy(true);
    setError("");
    try {
      await downloadLibraryFiles(chosen);
      onAttach(chosen);
      onClose();
    } catch {
      setError("Those files could not be downloaded.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-night/55 p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby="library-picker-title">
      <div className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-line bg-card shadow-lift">
        <div className="border-b border-line px-5 py-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 id="library-picker-title" className="font-serif text-2xl">
                Attach from the library
              </h2>
              <p className="mt-1 text-sm leading-6 text-ink/65">
                Choose the files, then attach the downloads in your mail app. The message will name them.
              </p>
            </div>
            <Button type="button" variant="ghost" onClick={onClose}>
              Close
            </Button>
          </div>
          <label className="relative mt-4 block">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink/40" />
            <Input className="pl-9" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search documents" />
          </label>
          {!query.trim() && (
            <nav className="mt-3 flex flex-wrap items-center gap-1 text-sm text-ink/60" aria-label="Folder path">
              <button type="button" className="rounded-md px-1.5 py-0.5 hover:bg-desk hover:text-ink" onClick={() => setFolderId(null)}>
                Library
              </button>
              {(listing?.path || []).map((step) => (
                <span key={step.id} className="inline-flex items-center gap-1">
                  <span>/</span>
                  <button type="button" className="rounded-md px-1.5 py-0.5 hover:bg-desk hover:text-ink" onClick={() => setFolderId(step.id)}>
                    {step.name}
                  </button>
                </span>
              ))}
            </nav>
          )}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {error && (
            <p className="mb-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" role="alert">
              {error}
            </p>
          )}
          {!query.trim() &&
            (listing?.folders || []).map((folder) => (
              <button
                key={folder.id}
                type="button"
                className="mb-2 flex w-full items-center gap-3 rounded-xl border border-line px-3 py-3 text-left hover:border-pine/40 hover:bg-desk"
                onClick={() => setFolderId(folder.id)}
              >
                <Folder className="size-5 text-pine" />
                <span className="font-medium">{folder.name}</span>
              </button>
            ))}
          {(listing?.documents || []).map((document) => {
            const selected = Boolean(picked[document.id]);
            return (
              <label
                key={document.id}
                className={`mb-2 flex cursor-pointer items-start gap-3 rounded-xl border px-3 py-3 ${
                  selected ? "border-pine bg-pine/10" : "border-line hover:border-pine/40"
                }`}
              >
                <input type="checkbox" className="mt-1" checked={selected} onChange={() => toggle(document)} />
                <FileText className="mt-0.5 size-5 shrink-0 text-pine" />
                <span className="min-w-0">
                  <span className="block font-medium">{document.title}</span>
                  <span className="mt-0.5 block text-xs text-ink/55">
                    {fileKind(document.content_type, document.filename)} · {fileSize(document.size_bytes)}
                    {query.trim() ? ` · ${document.folder}` : ""}
                  </span>
                </span>
              </label>
            );
          })}
          {listing && listing.folders.length === 0 && listing.documents.length === 0 && (
            <p className="py-8 text-center text-sm text-ink/50">{query.trim() ? "No documents match that search." : "This folder is empty."}</p>
          )}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-4">
          <p className="text-sm text-ink/60">{chosen.length === 0 ? "No files selected" : `${chosen.length} selected`}</p>
          <div className="flex gap-2">
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button type="button" disabled={busy || chosen.length === 0} onClick={() => void attach()}>
              {busy ? "Preparing…" : "Download and attach"}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
