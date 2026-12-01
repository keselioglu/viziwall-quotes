import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import {
  createNotIncludedItem, deleteNotIncludedItem, getNotIncludedItems, updateNotIncludedItem,
} from "../api/endpoints";
import type { NotIncludedItem, NotIncludedItemInput } from "../types";

function apiErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string" && detail) return detail;
  }
  return fallback;
}

const emptyForm: NotIncludedItemInput = {
  name: "",
  description: "",
  is_active: true,
};

// The reusable list. Quotations copy an item's name/description, so changes here never alter saved quotations.
export default function NotIncludedItemsPage() {
  const [editing, setEditing] = useState<NotIncludedItem | null>(null);
  const [showForm, setShowForm] = useState(false);
  const queryClient = useQueryClient();

  const { data: items, isLoading, error } = useQuery({
    queryKey: ["not-included-items", true],
    queryFn: () => getNotIncludedItems(true),
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["not-included-items"] });

  const createMutation = useMutation({
    mutationFn: (input: NotIncludedItemInput) => createNotIncludedItem(input),
    onSuccess: () => { invalidate(); closeForm(); },
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, input }: { id: string; input: Partial<NotIncludedItemInput> }) =>
      updateNotIncludedItem(id, input),
    onSuccess: () => { invalidate(); closeForm(); },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteNotIncludedItem(id),
    onSuccess: invalidate,
    onError: (err) => alert(apiErrorMessage(err, "Failed to delete item.")),
  });

  const saveError = createMutation.error ?? updateMutation.error;

  function openCreate() {
    createMutation.reset();
    updateMutation.reset();
    setEditing(null);
    setShowForm(true);
  }

  function openEdit(item: NotIncludedItem) {
    createMutation.reset();
    updateMutation.reset();
    setEditing(item);
    setShowForm(true);
  }

  function closeForm() {
    setShowForm(false);
    setEditing(null);
  }

  function handleSubmit(input: NotIncludedItemInput) {
    const clean: NotIncludedItemInput = {
      name: input.name.trim(),
      description: input.description?.trim() || null,
      is_active: input.is_active,
    };
    if (editing) {
      updateMutation.mutate({ id: editing.id, input: clean });
    } else {
      createMutation.mutate(clean);
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1>Not Included Items &amp; Services</h1>
        <button onClick={openCreate}>+ New Item</button>
      </div>

      {isLoading && <p>Loading...</p>}
      {error && <p className="form-error">{apiErrorMessage(error, "Failed to load items.")}</p>}

      {items && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Description</th>
              <th>Active</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id}>
                <td>{item.name}</td>
                <td>{item.description || "—"}</td>
                <td>{item.is_active ? "Yes" : "No"}</td>
                <td className="row-actions">
                  <button onClick={() => openEdit(item)}>Edit</button>
                  <button
                    className="danger"
                    onClick={() => { if (confirm(`Delete "${item.name}"?`)) deleteMutation.mutate(item.id); }}
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr><td colSpan={4} className="empty-row">No items yet.</td></tr>
            )}
          </tbody>
        </table>
      )}

      {showForm && (
        <NotIncludedItemFormModal
          initial={editing ? { name: editing.name, description: editing.description, is_active: editing.is_active } : emptyForm}
          isEdit={!!editing}
          onCancel={closeForm}
          onSubmit={handleSubmit}
          saving={createMutation.isPending || updateMutation.isPending}
          error={saveError ? apiErrorMessage(saveError, "Failed to save item.") : null}
        />
      )}
    </div>
  );
}

function NotIncludedItemFormModal({
  initial, isEdit, onCancel, onSubmit, saving, error,
}: {
  initial: NotIncludedItemInput;
  isEdit: boolean;
  onCancel: () => void;
  onSubmit: (input: NotIncludedItemInput) => void;
  saving: boolean;
  error: string | null;
}) {
  const [form, setForm] = useState<NotIncludedItemInput>(initial);

  function set<K extends keyof NotIncludedItemInput>(key: K, value: NotIncludedItemInput[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <form
        className="modal-card"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit(form);
        }}
      >
        <h2>{isEdit ? "Edit Item" : "New Item"}</h2>

        <label>
          Name *
          <input required value={form.name} onChange={(e) => set("name", e.target.value)} />
        </label>

        <label>
          Description
          <textarea value={form.description || ""} onChange={(e) => set("description", e.target.value)} />
        </label>

        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={form.is_active}
            onChange={(e) => set("is_active", e.target.checked)}
          />
          Active (shown in the quotation editor)
        </label>

        {error && <p className="form-error">{error}</p>}

        <div className="modal-actions">
          <button type="button" onClick={onCancel}>Cancel</button>
          <button type="submit" disabled={saving}>{saving ? "Saving..." : "Save"}</button>
        </div>
      </form>
    </div>
  );
}
