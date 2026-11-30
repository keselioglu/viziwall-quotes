import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import axios from "axios";
import { approveQuotation, PROJECT_FILE_ACCEPT } from "../api/endpoints";
import type { Quotation } from "../types";

function approveErrorMessage(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string" && detail) return detail;
    if (err.response?.status === 413) return "File is too large.";
  }
  return "Failed to approve the quotation.";
}

// Setting a quotation to Approved needs a proof file; this posts it to POST /quotations/{id}/approve.
export default function ApprovalProofModal({
  quotationId,
  quoteNumber,
  onApproved,
  onCancel,
}: {
  quotationId: string;
  quoteNumber: string;
  onApproved: (quotation: Quotation) => void;
  onCancel: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState("");

  const approveMutation = useMutation({
    mutationFn: () => approveQuotation(quotationId, file!, note),
    onSuccess: (updated) => onApproved(updated),
  });

  const pending = approveMutation.isPending;

  function cancel() {
    if (!pending) onCancel();
  }

  return (
    <div className="modal-backdrop" onClick={cancel}>
      <form
        className="modal-card"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          if (file && !pending) approveMutation.mutate();
        }}
      >
        <h2>Approve {quoteNumber}</h2>
        <label>
          Approval proof *
          <input
            type="file"
            accept={PROJECT_FILE_ACCEPT}
            disabled={pending}
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              approveMutation.reset();
            }}
          />
          <span className="modal-hint">Signed offer, approval e-mail, message screenshot…</span>
        </label>
        <label>
          Note
          <textarea value={note} disabled={pending} onChange={(e) => setNote(e.target.value)} />
        </label>
        {approveMutation.isError && (
          <p className="form-error">{approveErrorMessage(approveMutation.error)}</p>
        )}
        <div className="modal-actions">
          <button type="button" onClick={cancel} disabled={pending}>Cancel</button>
          <button type="submit" disabled={!file || pending}>{pending ? "Approving..." : "Approve"}</button>
        </div>
      </form>
    </div>
  );
}
