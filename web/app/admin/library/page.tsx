"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Download,
  FileText,
  Folder,
  FolderPlus,
  MoreHorizontal,
  Paperclip,
  Search,
  Upload,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useCan, useDesk } from "@/lib/desk";
import {
  attachmentNote,
  downloadLibraryFile,
  downloadLibraryFiles,
  fileKind,
  fileSize,
  libraryError,
  type LibraryDocument,
  type LibraryFolder,
  type LibraryListing,
} from "@/lib/library";

const ACCEPT = ".pdf,.doc,.docx,.txt,.xlsx,.png,.jpg,.jpeg";

function folderInside(tree: LibraryFolder[], folderId: string, ancestorId: string): boolean {
  const byId = new Map(tree.map((folder) => [folder.id, folder]));
  let current = byId.get(folderId);
  const seen = new Set<string>();
  while (current && !seen.has(current.id)) {
    if (current.id === ancestorId) return true;
    seen.add(current.id);
    current = current.parent_id ? byId.get(current.parent_id) : undefined;
  }
  return false;
}

function when(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export default function LibraryPage() {
  const router = useRouter();
  const desk = useDesk();
  const canOrganize = useCan("library_edit");
  const canDelete = useCan("delete");
  const fileInput = useRef<HTMLInputElement>(null);
  const replaceInput = useRef<HTMLInputElement>(null);
  const [listing, setListing] = useState<LibraryListing | null>(null);
  const [folderId, setFolderId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<LibraryDocument | null>(null);
  const [picked, setPicked] = useState<Record<string, LibraryDocument>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [dragging, setDragging] = useState(false);
  const [folderName, setFolderName] = useState("");
  const [creating, setCreating] = useState(false);
  const [rename, setRename] = useState("");
  const [menu, setMenu] = useState<string | null>(null);
  const [previewText, setPreviewText] = useState("");
  const [folderEdit, setFolderEdit] = useState<{ id: string; name: string; parent_id: string; mode: "rename" | "move" } | null>(null);

  const load = useCallback(async () => {
    const params = new URLSearchParams();
    if (query.trim()) params.set("q", query.trim());
    else if (folderId) params.set("folder_id", folderId);
    const response = await fetch(`/api/admin/library?${params}`, { cache: "no-store" });
    if (response.status === 401) {
      router.push("/admin/login");
      return;
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      setError(libraryError(data, "The library could not be opened."));
      return;
    }
    setListing(data as LibraryListing);
    setError("");
  }, [folderId, query, router]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    setSelected(null);
    setMenu(null);
    setPreviewText("");
  }, [folderId, query]);

  useEffect(() => {
    if (!selected) {
      setRename("");
      setPreviewText("");
      return;
    }
    setRename(selected.title);
    if (selected.content_type !== "text/plain") {
      setPreviewText("");
      return;
    }
    let gone = false;
    fetch(`/api/admin/library/documents/${selected.id}/file?inline=true`)
      .then((response) => (response.ok ? response.text() : ""))
      .then((text) => {
        if (!gone) setPreviewText(text);
      })
      .catch(() => undefined);
    return () => {
      gone = true;
    };
  }, [selected]);

  const chosen = useMemo(() => Object.values(picked), [picked]);
  const searching = Boolean(query.trim());
  const tree = listing?.all_folders || [];

  async function send(path: string, init: RequestInit, fallback: string) {
    setBusy(path);
    setError("");
    setNotice("");
    try {
      const response = await fetch(path, init);
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        setError(libraryError(data, fallback));
        return null;
      }
      await load();
      return data;
    } catch {
      setError("The server did not answer. Try again.");
      return null;
    } finally {
      setBusy("");
    }
  }

  async function createFolder(event: FormEvent) {
    event.preventDefault();
    const name = folderName.trim();
    if (!name) return;
    const created = await send(
      "/api/admin/library/folders",
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, parent_id: folderId }) },
      "The folder was not created.",
    );
    if (created) {
      setFolderName("");
      setCreating(false);
      setNotice(`Created ${name}.`);
    }
  }

  async function uploadFiles(files: FileList | File[]) {
    const list = Array.from(files);
    if (list.length === 0) return;
    setBusy("upload");
    setError("");
    setNotice("");
    try {
      for (const file of list) {
        const form = new FormData();
        form.set("file", file);
        if (folderId) form.set("folder_id", folderId);
        const response = await fetch("/api/admin/library/documents", { method: "POST", body: form });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          setError(libraryError(data, `${file.name} was not uploaded.`));
          await load();
          return;
        }
      }
      setNotice(list.length === 1 ? `${list[0].name} is in the library.` : `${list.length} files are in the library.`);
      await load();
    } catch {
      setError("The server did not answer. Try again.");
    } finally {
      setBusy("");
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function saveTitle() {
    if (!selected) return;
    const title = rename.trim();
    if (!title || title === selected.title) return;
    const saved = await send(
      `/api/admin/library/documents/${selected.id}`,
      { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title }) },
      "The name was not saved.",
    );
    if (saved) {
      setSelected(saved as LibraryDocument);
      setNotice("Name saved.");
    }
  }

  async function moveDocument(nextFolder: string) {
    if (!selected) return;
    const saved = await send(
      `/api/admin/library/documents/${selected.id}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ folder_id: nextFolder || null }),
      },
      "The document was not moved.",
    );
    if (saved) {
      setSelected(saved as LibraryDocument);
      setNotice("Moved.");
    }
  }

  async function replaceFile(file: File | undefined) {
    if (!selected || !file) return;
    const form = new FormData();
    form.set("file", file);
    const saved = await send(`/api/admin/library/documents/${selected.id}/file`, { method: "PUT", body: form }, "The file was not replaced.");
    if (saved) {
      setSelected(saved as LibraryDocument);
      setNotice("File replaced.");
    }
    if (replaceInput.current) replaceInput.current.value = "";
  }

  async function removeDocument(document: LibraryDocument) {
    if (!window.confirm(`Delete ${document.title}? This cannot be undone.`)) return;
    const gone = await send(`/api/admin/library/documents/${document.id}`, { method: "DELETE" }, "The document was not deleted.");
    if (gone) {
      setSelected(null);
      setPicked((current) => {
        const next = { ...current };
        delete next[document.id];
        return next;
      });
      setNotice("Deleted.");
    }
  }

  async function saveFolderEdit(event: FormEvent) {
    event.preventDefault();
    if (!folderEdit) return;
    const body = folderEdit.mode === "rename" ? { name: folderEdit.name.trim() } : { parent_id: folderEdit.parent_id || null };
    const saved = await send(
      `/api/admin/library/folders/${folderEdit.id}`,
      { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
      folderEdit.mode === "rename" ? "The folder was not renamed." : "The folder was not moved.",
    );
    if (saved) {
      setFolderEdit(null);
      setNotice(folderEdit.mode === "rename" ? "Folder renamed." : "Folder moved.");
    }
  }

  async function removeFolder(folder: LibraryFolder) {
    if (!window.confirm(`Delete the empty folder ${folder.name}?`)) return;
    const gone = await send(`/api/admin/library/folders/${folder.id}`, { method: "DELETE" }, "The folder was not deleted.");
    if (gone) {
      if (folderId === folder.id) setFolderId(folder.parent_id);
      setNotice("Folder deleted.");
    }
  }

  async function attachChosen() {
    if (chosen.length === 0) return;
    await downloadLibraryFiles(chosen);
    try {
      await navigator.clipboard.writeText(attachmentNote(chosen));
      setNotice("Files downloaded. The attachment line is copied, ready to paste into the email.");
    } catch {
      setNotice("Files downloaded. Attach them in your mail app.");
    }
  }

  function togglePick(document: LibraryDocument) {
    setPicked((current) => {
      const next = { ...current };
      if (next[document.id]) delete next[document.id];
      else next[document.id] = document;
      return next;
    });
  }

  return (
    <main
      className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6"
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        if (event.dataTransfer.files.length) void uploadFiles(event.dataTransfer.files);
      }}
    >
      <p className="careers-kicker">Company</p>
      <div className="mt-2 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="page-title">Document library</h1>
          <p className="page-lead">
            Keep the files the desk sends with an offer or a follow-up. Open a folder, search, download, or attach a document to an email.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" onClick={() => setCreating((open) => !open)}>
            <FolderPlus />
            New folder
          </Button>
          <Button type="button" onClick={() => fileInput.current?.click()} disabled={busy === "upload"}>
            <Upload />
            {busy === "upload" ? "Uploading…" : "Upload"}
          </Button>
          <input ref={fileInput} className="hidden" type="file" accept={ACCEPT} multiple onChange={(event) => event.target.files && void uploadFiles(event.target.files)} />
        </div>
      </div>

      <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center">
        <label className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink/40" />
          <Input className="pl-9" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search the whole library" />
        </label>
        {chosen.length > 0 && (
          <Button type="button" onClick={() => void attachChosen()}>
            <Paperclip />
            Attach {chosen.length} {chosen.length === 1 ? "file" : "files"}
          </Button>
        )}
      </div>

      {creating && (
        <form onSubmit={createFolder} className="panel mt-4 flex flex-col gap-3 p-4 sm:flex-row sm:items-end">
          <div className="min-w-0 flex-1">
            <Label htmlFor="folder-name">Folder name</Label>
            <Input id="folder-name" className="mt-1.5" value={folderName} onChange={(event) => setFolderName(event.target.value)} placeholder="Onboarding" autoFocus />
          </div>
          <Button type="submit" disabled={!folderName.trim() || Boolean(busy)}>
            Create folder
          </Button>
        </form>
      )}

      {folderEdit && (
        <form onSubmit={saveFolderEdit} className="panel mt-4 flex flex-col gap-3 p-4 sm:flex-row sm:items-end">
          {folderEdit.mode === "rename" ? (
            <div className="min-w-0 flex-1">
              <Label htmlFor="folder-rename">Rename folder</Label>
              <Input id="folder-rename" className="mt-1.5" value={folderEdit.name} onChange={(event) => setFolderEdit({ ...folderEdit, name: event.target.value })} autoFocus />
            </div>
          ) : (
            <div className="min-w-0 flex-1">
              <Label htmlFor="folder-move">Move folder into</Label>
              <select
                id="folder-move"
                className="field mt-1.5 h-10"
                value={folderEdit.parent_id}
                onChange={(event) => setFolderEdit({ ...folderEdit, parent_id: event.target.value })}
              >
                <option value="">Library</option>
                {tree
                  .filter((folder) => !folderInside(tree, folder.id, folderEdit.id))
                  .map((folder) => (
                    <option key={folder.id} value={folder.id}>
                      {folder.path || folder.name}
                    </option>
                  ))}
              </select>
            </div>
          )}
          <div className="flex gap-2">
            <Button type="submit" disabled={folderEdit.mode === "rename" && !folderEdit.name.trim()}>
              Save
            </Button>
            <Button type="button" variant="outline" onClick={() => setFolderEdit(null)}>
              Cancel
            </Button>
          </div>
        </form>
      )}

      {error && (
        <p className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800" role="alert">
          {error}
        </p>
      )}
      {notice && <p className="mt-4 rounded-xl border border-line bg-card px-4 py-3 text-sm text-ink/75">{notice}</p>}

      <div className={`mt-6 grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)_20rem] ${dragging ? "rounded-2xl ring-4 ring-pine/30" : ""}`}>
        <aside className="panel hidden p-3 lg:block">
          <p className="px-2 text-xs uppercase tracking-wide text-ink/45">Folders</p>
          <button
            type="button"
            className={`mt-2 flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm ${!folderId && !searching ? "bg-pine/10 text-pine-deep" : "hover:bg-desk"}`}
            onClick={() => {
              setQuery("");
              setFolderId(null);
            }}
          >
            <Folder className="size-4" />
            Library
          </button>
          {tree.map((folder) => (
            <button
              key={folder.id}
              type="button"
              className={`mt-1 flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm ${folderId === folder.id && !searching ? "bg-pine/10 text-pine-deep" : "hover:bg-desk"}`}
              style={{ paddingLeft: `${0.5 + (folder.path?.split(" / ").length || 1) * 0.55}rem` }}
              onClick={() => {
                setQuery("");
                setFolderId(folder.id);
              }}
            >
              <Folder className="size-4 shrink-0" />
              <span className="truncate">{folder.name}</span>
            </button>
          ))}
        </aside>

        <section className="panel min-h-[28rem] p-4 sm:p-5">
          {!searching && (
            <nav className="mb-4 flex flex-wrap items-center gap-1 text-sm text-ink/60" aria-label="Folder path">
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
          {searching && <p className="mb-4 text-sm text-ink/55">Results for “{query.trim()}”</p>}

          <div className="grid gap-3 sm:grid-cols-2">
            {!searching &&
              (listing?.folders || []).map((folder) => (
                <article key={folder.id} className="relative rounded-2xl border border-line bg-desk/40 p-4">
                  <button type="button" className="flex w-full items-start gap-3 text-left" onClick={() => setFolderId(folder.id)}>
                    <span className="grid size-10 place-items-center rounded-xl bg-pine/10 text-pine">
                      <Folder className="size-5" />
                    </span>
                    <span>
                      <span className="block font-medium">{folder.name}</span>
                      <span className="mt-1 block text-xs text-ink/50">Folder</span>
                    </span>
                  </button>
                  <div className="absolute right-2 top-2">
                    <Button type="button" size="icon" variant="ghost" aria-label={`Actions for ${folder.name}`} onClick={() => setMenu(menu === folder.id ? null : folder.id)}>
                      <MoreHorizontal />
                    </Button>
                    {menu === folder.id && (
                      <div className="absolute right-0 z-10 mt-1 w-40 rounded-xl border border-line bg-card p-1 shadow-lift">
                        <button
                          type="button"
                          className="block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-desk"
                          onClick={() => {
                            setMenu(null);
                            setFolderEdit({ id: folder.id, name: folder.name, parent_id: folder.parent_id || "", mode: "rename" });
                          }}
                        >
                          Rename
                        </button>
                        {canOrganize && (
                          <button
                            type="button"
                            className="block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-desk"
                            onClick={() => {
                              setMenu(null);
                              setFolderEdit({ id: folder.id, name: folder.name, parent_id: folder.parent_id || "", mode: "move" });
                            }}
                          >
                            Move
                          </button>
                        )}
                        {canDelete && (
                          <button type="button" className="block w-full rounded-lg px-3 py-2 text-left text-sm text-red-700 hover:bg-red-50" onClick={() => void removeFolder(folder)}>
                            Delete
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </article>
              ))}
            {(listing?.documents || []).map((document) => {
              const active = selected?.id === document.id;
              return (
                <article key={document.id} className={`rounded-2xl border p-4 ${active ? "border-pine bg-pine/10" : "border-line bg-card"}`}>
                  <div className="flex items-start gap-3">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={Boolean(picked[document.id])}
                      onChange={() => togglePick(document)}
                      aria-label={`Select ${document.title}`}
                    />
                    <button type="button" className="min-w-0 flex-1 text-left" onClick={() => setSelected(document)}>
                      <span className="flex items-start gap-3">
                        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-pine/10 text-pine">
                          <FileText className="size-5" />
                        </span>
                        <span className="min-w-0">
                          <span className="block font-medium leading-5">{document.title}</span>
                          <span className="mt-1 block text-xs text-ink/50">
                            {fileKind(document.content_type, document.filename)} · {fileSize(document.size_bytes)}
                            {searching ? ` · ${document.folder}` : ""}
                          </span>
                        </span>
                      </span>
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
          {!listing && <p className="py-16 text-center text-sm text-ink/50">Opening the library…</p>}
          {listing && listing.folders.length === 0 && listing.documents.length === 0 && (
            <div className="grid min-h-64 place-items-center text-center">
              <div>
                <p className="font-medium">{searching ? "No documents match that search." : "This folder is empty."}</p>
                <p className="mt-2 text-sm text-ink/55">Drop files here, or use Upload. PDF, Word, Excel, text, and images up to 25 MB.</p>
              </div>
            </div>
          )}
        </section>

        <aside className="panel p-4 sm:p-5">
          {selected ? (
            <div className="flex flex-col gap-4">
              <div>
                <p className="text-xs uppercase tracking-wide text-ink/45">{fileKind(selected.content_type, selected.filename)}</p>
                <h2 className="mt-1 font-serif text-2xl leading-tight">{selected.title}</h2>
                <p className="mt-2 text-xs leading-5 text-ink/55">
                  {selected.filename}
                  <br />
                  {fileSize(selected.size_bytes)} · {selected.folder}
                  {selected.updated_at ? ` · ${when(selected.updated_at)}` : ""}
                </p>
              </div>
              {selected.preview && selected.content_type.startsWith("image/") && (
                <img src={`/api/admin/library/documents/${selected.id}/file?inline=true`} alt="" className="max-h-56 w-full rounded-xl border border-line object-contain" />
              )}
              {selected.preview && selected.content_type === "application/pdf" && (
                <iframe title={selected.title} src={`/api/admin/library/documents/${selected.id}/file?inline=true`} className="h-56 w-full rounded-xl border border-line bg-white" />
              )}
              {selected.preview && selected.content_type === "text/plain" && (
                <pre className="max-h-56 overflow-auto rounded-xl border border-line bg-desk/50 p-3 text-xs leading-5 whitespace-pre-wrap">{previewText || "No text in this file."}</pre>
              )}
              {!selected.preview && <p className="text-sm leading-6 text-ink/60">This file opens in the app that handles {fileKind(selected.content_type, selected.filename)} documents. Download it to read or attach it.</p>}
              <div className="flex flex-col gap-2">
                <Button type="button" onClick={() => downloadLibraryFile(selected.id, selected.filename)}>
                  <Download />
                  Download
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    togglePick(selected);
                    setNotice(picked[selected.id] ? "Removed from the attach list." : "Added to the attach list.");
                  }}
                >
                  <Paperclip />
                  {picked[selected.id] ? "Remove from attach list" : "Add to attach list"}
                </Button>
              </div>
              <div>
                <Label htmlFor="doc-title">Name</Label>
                <div className="mt-1.5 flex gap-2">
                  <Input id="doc-title" value={rename} onChange={(event) => setRename(event.target.value)} />
                  <Button type="button" variant="outline" onClick={() => void saveTitle()} disabled={!rename.trim() || rename.trim() === selected.title}>
                    Save
                  </Button>
                </div>
              </div>
              {canOrganize && (
                <div>
                  <Label htmlFor="doc-folder">Folder</Label>
                  <select
                    id="doc-folder"
                    className="field mt-1.5 h-10"
                    value={selected.folder_id || ""}
                    onChange={(event) => void moveDocument(event.target.value)}
                  >
                    <option value="">Library</option>
                    {tree.map((folder) => (
                      <option key={folder.id} value={folder.id}>
                        {folder.path || folder.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              {canOrganize && (
                <div>
                  <Label htmlFor="doc-replace">Replace file</Label>
                  <Input id="doc-replace" ref={replaceInput} className="mt-1.5" type="file" accept={ACCEPT} onChange={(event) => void replaceFile(event.target.files?.[0])} />
                </div>
              )}
              {canDelete && (
                <Button type="button" variant="danger" onClick={() => void removeDocument(selected)}>
                  Delete document
                </Button>
              )}
            </div>
          ) : (
            <div className="grid min-h-64 place-items-center text-center">
              <div>
                <p className="font-medium">Select a document</p>
                <p className="mt-2 text-sm leading-6 text-ink/55">Preview it, download it, or add it to an email. Tick several files to attach them together.</p>
                {desk.ready && !canDelete && <p className="mt-3 text-xs leading-5 text-ink/45">Recruiters can add and rename files. Only an admin can move or delete them.</p>}
              </div>
            </div>
          )}
        </aside>
      </div>
    </main>
  );
}
