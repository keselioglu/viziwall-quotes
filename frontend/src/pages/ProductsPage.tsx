import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import {
  createProduct, createProductType, deleteProduct, deleteProductType, getProductTypes, getProducts, updateProduct,
} from "../api/endpoints";
import type { Product, ProductInput, ProductTypeOption } from "../types";

function apiErrorMessage(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string" && detail) return detail;
  }
  return fallback;
}

const emptyForm: ProductInput = {
  product_type: "",
  name: "",
  description: "",
  unit_price: "0",
  unit: "pcs",
  is_active: true,
};

// What the form submits: the product, plus a label when a new type must be created first.
interface ProductFormSubmit {
  input: ProductInput;
  newTypeLabel: string | null;
}

export default function ProductsPage() {
  const [editing, setEditing] = useState<Product | null>(null);
  const [showForm, setShowForm] = useState(false);
  const queryClient = useQueryClient();

  const { data: products, isLoading, error } = useQuery({
    queryKey: ["products"],
    queryFn: () => getProducts(),
  });

  const { data: productTypes, isLoading: typesLoading, error: typesError } = useQuery({
    queryKey: ["product-types"],
    queryFn: () => getProductTypes(),
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["products"] });
    queryClient.invalidateQueries({ queryKey: ["product-types"] });
  };

  // Creates the new type first (when asked to), then creates or updates the product with its key.
  const saveMutation = useMutation({
    mutationFn: async ({ id, input, newTypeLabel }: ProductFormSubmit & { id: string | null }) => {
      let productInput = input;
      if (newTypeLabel !== null) {
        const created = await createProductType(newTypeLabel);
        productInput = { ...input, product_type: created.key };
      }
      return id ? updateProduct(id, productInput) : createProduct(productInput);
    },
    onSuccess: () => { invalidate(); closeForm(); },
    // The type may have been created even if saving the product failed, so refresh anyway.
    onError: invalidate,
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteProduct(id),
    onSuccess: invalidate,
  });

  const deleteTypeMutation = useMutation({
    mutationFn: (key: string) => deleteProductType(key),
    onSuccess: invalidate,
    onError: (err) => alert(apiErrorMessage(err, "Failed to delete product type.")),
  });

  function openCreate() {
    saveMutation.reset();
    setEditing(null);
    setShowForm(true);
  }

  function openEdit(product: Product) {
    saveMutation.reset();
    setEditing(product);
    setShowForm(true);
  }

  function closeForm() {
    setShowForm(false);
    setEditing(null);
  }

  function handleSubmit({ input, newTypeLabel }: ProductFormSubmit) {
    saveMutation.mutate({ id: editing ? editing.id : null, input, newTypeLabel });
  }

  const types = productTypes ?? [];

  return (
    <div>
      <div className="page-header">
        <h1>Products</h1>
        <button onClick={openCreate}>+ New Product</button>
      </div>

      {(isLoading || typesLoading) && <p>Loading...</p>}
      {error && <p className="form-error">Failed to load products.</p>}
      {typesError && <p className="form-error">Failed to load product types.</p>}

      {products && productTypes && productTypes.map(({ key: type, label, product_count }) => {
        const items = products.filter((p) => p.product_type === type);
        return (
          <div key={type}>
            <div className="section-header">
              <h2 className="section-title">{label}</h2>
              {product_count === 0 && (
                <button
                  className="danger"
                  disabled={deleteTypeMutation.isPending}
                  onClick={() => { if (confirm(`Delete type "${label}"?`)) deleteTypeMutation.mutate(type); }}
                >
                  Delete type
                </button>
              )}
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Description</th>
                  <th>Unit</th>
                  <th>Price</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {items.map((p) => (
                  <tr key={p.id}>
                    <td>{p.name}</td>
                    <td>{p.description || "—"}</td>
                    <td>{p.unit}</td>
                    <td>{p.unit_price} €</td>
                    <td className="row-actions">
                      <button onClick={() => openEdit(p)}>Edit</button>
                      <button
                        className="danger"
                        onClick={() => { if (confirm(`Deactivate ${p.name}?`)) deleteMutation.mutate(p.id); }}
                      >
                        Deactivate
                      </button>
                    </td>
                  </tr>
                ))}
                {items.length === 0 && (
                  <tr><td colSpan={5} className="empty-row">No products in this category yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        );
      })}

      {showForm && (
        <ProductFormModal
          initial={editing ?? { ...emptyForm, product_type: types[0]?.key ?? "" }}
          existingUnits={Array.from(new Set(products?.map((p) => p.unit) ?? [])).sort()}
          types={types}
          onCancel={closeForm}
          onSubmit={handleSubmit}
          saving={saveMutation.isPending}
          error={saveMutation.error ? apiErrorMessage(saveMutation.error, "Failed to save product.") : null}
        />
      )}
    </div>
  );
}

const ADD_NEW_UNIT = "__add_new_unit__";
const ADD_NEW_TYPE = "__add_new_type__";

function ProductFormModal({
  initial, existingUnits, types, onCancel, onSubmit, saving, error,
}: {
  initial: ProductInput;
  existingUnits: string[];
  types: ProductTypeOption[];
  onCancel: () => void;
  onSubmit: (submit: ProductFormSubmit) => void;
  saving: boolean;
  error: string | null;
}) {
  const [form, setForm] = useState<ProductInput>(initial);
  const [addingUnit, setAddingUnit] = useState(!initial.unit || !existingUnits.includes(initial.unit));
  const [addingType, setAddingType] = useState(types.length === 0);
  const [newTypeLabel, setNewTypeLabel] = useState("");

  function set<K extends keyof ProductInput>(key: K, value: ProductInput[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <form
        className="modal-card"
        onClick={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit({ input: form, newTypeLabel: addingType ? newTypeLabel.trim() : null });
        }}
      >
        <h2>{initial.name ? "Edit Product" : "New Product"}</h2>

        <label>
          Type *
          {addingType ? (
            <div className="inline-field-with-action">
              <input
                required autoFocus value={newTypeLabel}
                placeholder="New type name, e.g. Lighting"
                onChange={(e) => setNewTypeLabel(e.target.value)}
              />
              {types.length > 0 && (
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    setAddingType(false);
                    setNewTypeLabel("");
                    if (!types.some((t) => t.key === form.product_type)) set("product_type", types[0].key);
                  }}
                >
                  Choose existing
                </button>
              )}
            </div>
          ) : (
            <select
              value={form.product_type}
              onChange={(e) => {
                if (e.target.value === ADD_NEW_TYPE) {
                  setAddingType(true);
                } else {
                  set("product_type", e.target.value);
                }
              }}
            >
              {types.map(({ key, label }) => (
                <option key={key} value={key}>{label}</option>
              ))}
              <option value={ADD_NEW_TYPE}>+ Add new type...</option>
            </select>
          )}
        </label>

        <label>
          Name *
          <input required value={form.name} onChange={(e) => set("name", e.target.value)} />
        </label>

        <label>
          Description
          <textarea value={form.description || ""} onChange={(e) => set("description", e.target.value)} />
        </label>

        <div className="form-row">
          <label>
            Unit *
            {addingUnit ? (
              <div className="inline-field-with-action">
                <input
                  required autoFocus value={form.unit}
                  placeholder="m2, pcs, day, man, km..."
                  onChange={(e) => set("unit", e.target.value)}
                />
                {existingUnits.length > 0 && (
                  <button
                    type="button"
                    className="link-button"
                    onClick={() => {
                      setAddingUnit(false);
                      set("unit", existingUnits[0]);
                    }}
                  >
                    Choose existing
                  </button>
                )}
              </div>
            ) : (
              <select
                value={form.unit}
                onChange={(e) => {
                  if (e.target.value === ADD_NEW_UNIT) {
                    set("unit", "");
                    setAddingUnit(true);
                  } else {
                    set("unit", e.target.value);
                  }
                }}
              >
                {existingUnits.map((u) => (
                  <option key={u} value={u}>{u}</option>
                ))}
                <option value={ADD_NEW_UNIT}>+ Add new unit...</option>
              </select>
            )}
          </label>
          <label>
            Unit Price (€) *
            <input
              required type="number" step="0.01"
              value={form.unit_price}
              onChange={(e) => set("unit_price", e.target.value)}
            />
          </label>
        </div>

        {error && <p className="form-error">{error}</p>}

        <div className="modal-actions">
          <button type="button" onClick={onCancel}>Cancel</button>
          <button type="submit" disabled={saving}>{saving ? "Saving..." : "Save"}</button>
        </div>
      </form>
    </div>
  );
}
