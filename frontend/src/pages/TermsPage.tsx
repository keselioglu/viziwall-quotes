import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import {
  createTermsTemplate, deleteTermsTemplate, getTermsTemplates, updateTermsTemplate,
} from "../api/endpoints";
import { TERMS_FORMAT_HELP } from "../terms";
import type { TermsTemplate, TermsTemplateInput } from "../types";

function apiErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string" && detail) return detail;
  }
  return fallback;
}

const emptyForm: TermsTemplateInput = { name: "", title: "Terms & Conditions", content: "" };

export default function TermsPage() {
  const [editing, setEditing] = useState<TermsTemplate | null>(null);
  const [showForm, setShowForm] = useState(false);
  const queryClient = useQueryClient();

  const { data: templates, isLoading, error } = useQuery({
    queryKey: ["terms-templates"],
    queryFn: () => getTermsTemplates(),
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["terms-templates"] });

  const saveMutation = useMutation({
    mutationFn: ({ id, input }: { id: string | null; input: TermsTemplateInput }) =>
      id ? updateTermsTemplate(id, input) : createTermsTemplate(input),
    onSuccess: () => { invalidate(); closeForm(); },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteTermsTemplate(id),
    onSuccess: invalidate,
    onError: (err) => alert(apiErrorMessage(err, "Failed to delete the template.")),
  });

  const defaultMutation = useMutation({
    mutationFn: (id: string) => updateTermsTemplate(id, { is_default: true }),
    onSuccess: invalidate,
    onError: (err) => alert(apiErrorMessage(err, "Failed to set the default template.")),
  });

  function openCreate() {
    saveMutation.reset();
    setEditing(null);
    setShowForm(true);
  }

  function openEdit(template: TermsTemplate) {
    saveMutation.reset();
    setEditing(template);
    setShowForm(true);
  }

  function closeForm() {
    setShowForm(false);
    setEditing(null);
  }

  return (
    <div>
      <div className="page-header">
        <h1>Terms &amp; Conditions</h1>
        <button onClick={openCreate}>+ New Template</button>
      </div>

      <p className="muted">
        A quotation keeps its own copy of the terms: editing or deleting a template here does not change
        existing quotations. The default template is preselected for new quotations.
      </p>

      {isLoading && <p>Loading...</p>}
      {error && <p className="form-error">Failed to load terms templates.</p>}

      {templates && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Title</th>
              <th></th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {templates.map((t) => (
              <tr key={t.id}>
                <td>{t.name}</td>
                <td>{t.title}</td>
                <td>{t.is_default && <span className="status-badge status-sent">Default</span>}</td>
                <td className="row-actions">
                  <button onClick={() => openEdit(t)}>Edit</button>
                  {!t.is_default && (
                    <button
                      disabled={defaultMutation.isPending}
                      onClick={() => defaultMutation.mutate(t.id)}
                    >
                      Set as default
                    </button>
                  )}
                  <button
                    className="danger"
                    disabled={deleteMutation.isPending}
                    onClick={() => { if (confirm(`Delete template "${t.name}"?`)) deleteMutation.mutate(t.id); }}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {templates.length === 0 && (
              <tr><td colSpan={4} className="empty-row">No templates yet.</td></tr>
            )}
          </tbody>
        </table>
      )}

      {showForm && (
        <TermsFormModal
          initial={editing ?? emptyForm}
          isEdit={!!editing}
          onCancel={closeForm}
          onSubmit={(input) => saveMutation.mutate({ id: editing ? editing.id : null, input })}
          saving={saveMutation.isPending}
          error={saveMutation.error ? apiErrorMessage(saveMutation.error, "Failed to save the template.") : null}
        />
      )}
    </div>
  );
}

function TermsFormModal({
  initial, isEdit, onCancel, onSubmit, saving, error,
}: {
  initial: TermsTemplateInput;
  isEdit: boolean;
  onCancel: () => void;
  onSubmit: (input: TermsTemplateInput) => void;
  saving: boolean;
  error: string | null;
}) {
  const [form, setForm] = useState<TermsTemplateInput>({
    name: initial.name, title: initial.title, content: initial.content,
  });

  function set<K extends keyof TermsTemplateInput>(key: K, value: TermsTemplateInput[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <form
        className="modal-card modal-card-wide"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit(form);
        }}
      >
        <h2>{isEdit ? "Edit Template" : "New Template"}</h2>

        <label>
          Name *
          <input
            required autoFocus value={form.name}
            placeholder="e.g. Standard LED rental terms"
            onChange={(e) => set("name", e.target.value)}
          />
        </label>

        <label>
          Title *
          <input required value={form.title} onChange={(e) => set("title", e.target.value)} />
        </label>

        <label>
          Content
          <textarea
            className="terms-content-input"
            value={form.content}
            onChange={(e) => set("content", e.target.value)}
          />
        </label>
        <p className="field-hint">{TERMS_FORMAT_HELP}</p>

        {error && <p className="form-error">{error}</p>}

        <div className="modal-actions">
          <button type="button" onClick={onCancel}>Cancel</button>
          <button type="submit" disabled={saving}>{saving ? "Saving..." : "Save"}</button>
        </div>
      </form>
    </div>
  );
}
