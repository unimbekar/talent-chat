export type LibraryFolder = {
  id: string;
  name: string;
  parent_id: string | null;
  path?: string;
};

export type LibraryDocument = {
  id: string;
  title: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  folder_id: string | null;
  folder: string;
  uploaded_by: string;
  updated_at: string | null;
  preview: boolean;
};

export type LibraryListing = {
  folder_id: string | null;
  path: { id: string; name: string }[];
  folders: LibraryFolder[];
  documents: LibraryDocument[];
  all_folders: LibraryFolder[];
  can_upload: boolean;
  can_edit: boolean;
  can_organize: boolean;
  can_delete: boolean;
};

export function libraryError(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object") return fallback;
  const detail = (data as { detail?: unknown }).detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
  return fallback;
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function fileKind(contentType: string, filename: string): string {
  const suffix = filename.split(".").pop()?.toUpperCase() || "";
  if (contentType === "application/pdf") return "PDF";
  if (contentType.startsWith("image/")) return suffix || "Image";
  if (contentType.includes("spreadsheet") || suffix === "XLSX") return "Excel";
  if (contentType.includes("word") || suffix === "DOC" || suffix === "DOCX") return "Word";
  if (contentType === "text/plain") return "Text";
  return suffix || "File";
}

export function downloadLibraryFile(id: string, filename: string) {
  const link = document.createElement("a");
  link.href = `/api/admin/library/documents/${id}/file`;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
}

export async function downloadLibraryFiles(documents: LibraryDocument[]) {
  for (const document of documents) {
    downloadLibraryFile(document.id, document.filename);
    await new Promise((resolve) => window.setTimeout(resolve, 250));
  }
}

export function attachmentNote(documents: LibraryDocument[]): string {
  if (documents.length === 0) return "";
  const names = documents.map((row) => row.filename);
  if (names.length === 1) return `Please find attached: ${names[0]}.`;
  return `Please find attached:\n${names.map((name) => `• ${name}`).join("\n")}`;
}
