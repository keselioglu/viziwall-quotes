import { useState } from "react";
import type { FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import {
  createQuotationPdf, deleteProjectDocument, deleteQuotationPdf, downloadProjectDocument,
  downloadQuotationPdf, getProject, updateProject, uploadProjectDocument,
} from "../api/endpoints";
import type { ProjectDocType, ProjectStep, ProjectStepState, User } from "../types";

const ACCEPTED_FILES =
  ".pdf,.png,.jpg,.jpeg,.gif,.webp,.heic,.eml,.msg,.txt,.doc,.docx";

const stateBadges: Record<ProjectStepState, { className: string; label: string }> = {
  done: { className: "status-accepted", label: "✓ Done" },
  missing: { className: "status-rejected", label: "Missing" },
  not_required: { className: "status-archived", label: "N/A" },
};

function apiErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string" && detail) return `${fallback} ${detail}`;
  }
  return fallback;
}

// Backend timestamps are naive UTC (datetime.utcnow); mark them as UTC so they show in local time.
function formatDateTime(iso: string): string {
  const hasZone = /(Z|[+-]\d{2}:?\d{2})$/.test(iso);
  return new Date(hasZone ? iso : `${iso}Z`).toLocaleString();
}

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / 1024).toFixed(1)} KB`;
}

const META_SAVED_MESSAGE = "Project year and remaining payment saved.";

// Empty input means null; otherwise a number (NaN is rejected by the caller).
function parseOptionalNumber(value: string): number | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : Number(trimmed);
}

// Keyed on the project's values by the parent, so its inputs re-initialise from fresh data
// without a state-syncing effect.
function ProjectMetaForm({
  projectYear, remainingPayment, busy, onSave,
}: {
  projectYear: number | null;
  remainingPayment: string | null;
  busy: boolean;
  onSave: (data: { project_year: number | null; remaining_payment_amount: number | null }) => void;
}) {
  const [year, setYear] = useState(projectYear === null ? "" : String(projectYear));
  const [remaining, setRemaining] = useState(
    remainingPayment === null ? "" : Number(remainingPayment).toFixed(2),
  );

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const project_year = parseOptionalNumber(year);
    const remaining_payment_amount = parseOptionalNumber(remaining);
    if (Number.isNaN(project_year) || Number.isNaN(remaining_payment_amount)) return;
    onSave({ project_year, remaining_payment_amount });
  }

  return (
    <form className="project-meta-form" onSubmit={handleSubmit}>
      <label>
        Project year
        <input
          type="number" min="2000" max="2100" step="1"
          value={year}
          onChange={(e) => setYear(e.target.value)}
        />
      </label>
      <label>
        Remaining payment
        <input
          type="number" min="0" step="0.01"
          value={remaining}
          onChange={(e) => setRemaining(e.target.value)}
        />
      </label>
      <button type="submit" disabled={busy}>{busy ? "Saving..." : "Save"}</button>
    </form>
  );
}

function formatEventDates(start: string | null, end: string | null) {
  if (!start) return "—";
  const s = new Date(start).toLocaleDateString();
  if (!end || end === start) return s;
  return `${s} – ${new Date(end).toLocaleDateString()}`;
}

interface StepFile {
  id: string;
  filename: string;
  size_bytes: number;
  created_at: string;
  created_by: User | null;
  note: string | null;
}

function FilesTable({
  files, emptyText, busy, onDownload, onDelete,
}: {
  files: StepFile[];
  emptyText: string;
  busy: boolean;
  onDownload: (f: StepFile) => void;
  onDelete: (f: StepFile) => void;
}) {
  if (files.length === 0) return <p className="muted">{emptyText}</p>;
  return (
    <table className="data-table">
      <thead>
        <tr>
          <th>File</th>
          <th>Size</th>
          <th>Uploaded</th>
          <th>By</th>
          <th>Note</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        {files.map((f) => (
          <tr key={f.id}>
            <td>{f.filename}</td>
            <td className="num-cell">{formatSize(f.size_bytes)}</td>
            <td>{formatDateTime(f.created_at)}</td>
            <td>{f.created_by?.name || <span className="muted">(unknown)</span>}</td>
            <td>{f.note || "—"}</td>
            <td className="row-actions">
              <button onClick={() => onDownload(f)}>Download</button>
              <button className="danger" onClick={() => onDelete(f)} disabled={busy}>Delete</button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function UploadForm({
  busy, onUpload,
}: {
  busy: boolean;
  onUpload: (file: File, note: string) => Promise<boolean>;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState("");
  const [inputKey, setInputKey] = useState(0);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    if (await onUpload(file, note.trim())) {
      setFile(null);
      setNote("");
      setInputKey((k) => k + 1); // clears the file input
    }
  }

  return (
    <form className="project-upload" onSubmit={handleSubmit}>
      <input
        key={inputKey}
        type="file"
        accept={ACCEPTED_FILES}
        onChange={(e) => setFile(e.target.files?.[0] ?? null)}
      />
      <input placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
      <button type="submit" disabled={!file || busy}>{busy ? "Uploading..." : "Upload"}</button>
    </form>
  );
}

export default function ProjectDetailPage() {
  const { id } = useParams();
  const queryClient = useQueryClient();
  const [message, setMessage] = useState<string | null>(null);
  const [uploadingStep, setUploadingStep] = useState<ProjectDocType | null>(null);

  const { data: project, isLoading, error } = useQuery({
    queryKey: ["projects", id],
    queryFn: () => getProject(id!),
    enabled: !!id,
    retry: (count, err) => !(axios.isAxiosError(err) && err.response?.status === 404) && count < 3,
  });

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ["projects"] });
    queryClient.invalidateQueries({ queryKey: ["projects", id] });
    queryClient.invalidateQueries({ queryKey: ["quotationPdfs", id] });
    // Saving a PDF can move the quotation from draft to waiting.
    queryClient.invalidateQueries({ queryKey: ["quotations"] });
    queryClient.invalidateQueries({ queryKey: ["quotation", id] });
  }

  const uploadMutation = useMutation({
    mutationFn: ({ docType, file, note }: { docType: ProjectDocType; file: File; note: string }) =>
      uploadProjectDocument(id!, docType, file, note || undefined),
    onSettled: invalidate,
  });

  const deleteDocMutation = useMutation({
    mutationFn: (docId: string) => deleteProjectDocument(id!, docId),
    onSettled: invalidate,
  });

  const createPdfMutation = useMutation({
    mutationFn: () => createQuotationPdf(id!),
    onSettled: invalidate,
  });

  const deletePdfMutation = useMutation({
    mutationFn: (pdfId: string) => deleteQuotationPdf(id!, pdfId),
    onSettled: invalidate,
  });

  const updateProjectMutation = useMutation({
    mutationFn: (data: { project_year: number | null; remaining_payment_amount: number | null }) =>
      updateProject(id!, data),
    onSuccess: () => {
      // Prefix match: covers the list and ["projects", id].
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      setMessage(META_SAVED_MESSAGE);
    },
    onError: (err) => setMessage(apiErrorMessage(err, "Failed to save the project year and payment.")),
  });

  const markDoneMutation = useMutation({
    mutationFn: (markedDone: boolean) => updateProject(id!, { marked_done: markedDone }),
    onSuccess: (_data, markedDone) => {
      // Prefix match: covers the list and ["projects", id].
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      setMessage(markedDone ? "Project marked as done." : "Project reopened.");
    },
    onError: (err) => setMessage(apiErrorMessage(err, "Failed to change the done state.")),
  });

  function handleSaveMeta(data: { project_year: number | null; remaining_payment_amount: number | null }) {
    setMessage(null);
    updateProjectMutation.mutate(data);
  }

  async function handleUpload(docType: ProjectDocType, file: File, note: string): Promise<boolean> {
    setMessage(null);
    setUploadingStep(docType);
    try {
      await uploadMutation.mutateAsync({ docType, file, note });
      return true;
    } catch (err) {
      setMessage(apiErrorMessage(err, "Failed to upload the file."));
      return false;
    } finally {
      setUploadingStep(null);
    }
  }

  async function handleDeleteDoc(docId: string, filename: string) {
    if (!confirm(`Delete ${filename}?`)) return;
    setMessage(null);
    try {
      await deleteDocMutation.mutateAsync(docId);
    } catch (err) {
      setMessage(apiErrorMessage(err, "Failed to delete the file."));
    }
  }

  async function handleDeletePdf(pdfId: string, filename: string) {
    if (!confirm(`Delete saved PDF ${filename}?`)) return;
    setMessage(null);
    try {
      await deletePdfMutation.mutateAsync(pdfId);
    } catch (err) {
      setMessage(apiErrorMessage(err, "Failed to delete the PDF."));
    }
  }

  async function handleSavePdf() {
    setMessage(null);
    try {
      await createPdfMutation.mutateAsync();
    } catch (err) {
      if (axios.isAxiosError(err) && err.response?.status === 503) {
        setMessage("PDF generation is not available on this server right now. Please try again later or save the PDF from the live site.");
      } else {
        setMessage(apiErrorMessage(err, "Failed to generate the PDF."));
      }
    }
  }

  async function handleDownload(download: () => Promise<void>) {
    setMessage(null);
    try {
      await download();
    } catch {
      setMessage("Failed to download the file.");
    }
  }

  if (isLoading) return <p>Loading...</p>;

  if (error || !project) {
    const notFound = axios.isAxiosError(error) && error.response?.status === 404;
    return (
      <div>
        <p className={notFound ? "" : "form-error"}>
          {notFound
            ? "This quotation is not an approved project (it does not exist or is not approved)."
            : "Failed to load the project."}
        </p>
        <Link to="/projects">← Back to Approved Projects</Link>
      </div>
    );
  }

  const deleteBusy = deleteDocMutation.isPending || deletePdfMutation.isPending;

  function renderStepBody(step: ProjectStep) {
    if (!project) return null;
    if (step.key === "quotation_pdf") {
      return (
        <>
          <FilesTable
            files={project.pdfs.map((p) => ({ ...p, note: null }))}
            emptyText={createPdfMutation.isPending ? "Generating..." : "No saved PDFs yet."}
            busy={deleteBusy}
            onDownload={(f) => handleDownload(() => downloadQuotationPdf(project.id, f.id, f.filename))}
            onDelete={(f) => handleDeletePdf(f.id, f.filename)}
          />
          <div className="project-upload">
            <button onClick={handleSavePdf} disabled={createPdfMutation.isPending}>
              {createPdfMutation.isPending ? "Generating..." : "Save PDF"}
            </button>
          </div>
        </>
      );
    }
    const docType = step.key;
    return (
      <>
        <FilesTable
          files={project.documents.filter((d) => d.doc_type === docType)}
          emptyText="No files uploaded yet."
          busy={deleteBusy}
          onDownload={(f) => handleDownload(() => downloadProjectDocument(project.id, f.id, f.filename))}
          onDelete={(f) => handleDeleteDoc(f.id, f.filename)}
        />
        <UploadForm
          busy={uploadingStep === docType}
          onUpload={(file, note) => handleUpload(docType, file, note)}
        />
      </>
    );
  }

  return (
    <div>
      <div className="page-header">
        <h1>
          <Link to={`/quotations/${project.id}`}>{project.quote_number}</Link>
        </h1>
        <div className="header-actions">
          <span className={`status-badge ${project.is_done ? "status-accepted" : "status-waiting"}`}>
            {project.is_done ? "Done" : "In progress"}
          </span>
          {project.marked_done && project.done_count < project.required_count && (
            <span className="muted">(marked by hand)</span>
          )}
          <button
            type="button"
            onClick={() => {
              setMessage(null);
              markDoneMutation.mutate(!project.marked_done);
            }}
            disabled={markDoneMutation.isPending}
          >
            {project.marked_done ? "Reopen" : "Mark as done"}
          </button>
          <Link to="/projects">← All projects</Link>
        </div>
      </div>

      <div className="project-summary">
        <div><span className="muted">Customer</span> {project.customer || "—"}</div>
        <div>
          <span className="muted">Event</span> {project.event_name || "—"}
          {" "}({formatEventDates(project.event_start_date, project.event_end_date)})
        </div>
        <div><span className="muted">Total</span> {Number(project.total).toFixed(2)} {project.currency}</div>
        <div><span className="muted">Progress</span> {project.done_count}/{project.required_count}</div>
      </div>

      <h2>Project year &amp; payment</h2>
      <ProjectMetaForm
        key={`${project.id}|${project.project_year}|${project.remaining_payment_amount}`}
        projectYear={project.project_year}
        remainingPayment={project.remaining_payment_amount}
        busy={updateProjectMutation.isPending}
        onSave={handleSaveMeta}
      />

      {message && (
        <p className={message === META_SAVED_MESSAGE ? "form-success" : "form-error"}>{message}</p>
      )}

      <ol className="project-steps">
        {project.steps.map((step, idx) => {
          const badge = stateBadges[step.state];
          return (
            <li key={step.key} className="project-step">
              <div className="project-step-header">
                <h2>{idx + 1}. {step.label}</h2>
                <span className={`status-badge ${badge.className}`}>{badge.label}</span>
              </div>
              {renderStepBody(step)}
            </li>
          );
        })}
        <li className="project-step">
          <div className="project-step-header">
            <h2>Done</h2>
            <span className={`status-badge ${project.is_done ? "status-accepted" : "status-archived"}`}>
              {project.is_done ? "✓ Done" : "Not yet"}
            </span>
          </div>
        </li>
      </ol>
    </div>
  );
}
