import { api } from "./client";
import type {
  Customer, CustomerInput, Event, EventInput, NotIncludedItem, NotIncludedItemInput, Product, ProductInput, ProductTypeOption, Quotation, QuotationInput,
  QuotationDrawing, QuotationListItem, QuotationPdf, ProjectDetail, ProjectDocType, ProjectDocument, ProjectSummary,
  TermsTemplate, TermsTemplateInput,
} from "../types";

export async function login(email: string, password: string): Promise<string> {
  const form = new URLSearchParams();
  form.set("username", email);
  form.set("password", password);
  const { data } = await api.post("/auth/login", form, {
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
  });
  return data.access_token as string;
}

// Google Workspace SSO: Cloudflare Access already checked the user; the backend verifies its token.
export async function loginWithCloudflare(): Promise<string> {
  const { data } = await api.post("/auth/cloudflare");
  return data.access_token as string;
}

// --- Customers ---

export const getCustomers = (search?: string) =>
  api.get<Customer[]>("/customers", { params: search ? { search } : {} }).then((r) => r.data);

export const getCustomer = (id: string) =>
  api.get<Customer>(`/customers/${id}`).then((r) => r.data);

export const createCustomer = (input: Partial<CustomerInput>) =>
  api.post<Customer>("/customers", input).then((r) => r.data);

export const updateCustomer = (id: string, input: Partial<CustomerInput>) =>
  api.put<Customer>(`/customers/${id}`, input).then((r) => r.data);

export const deleteCustomer = (id: string) => api.delete(`/customers/${id}`);

// --- Products ---

export const getProducts = (includeInactive = false) =>
  api.get<Product[]>("/products", { params: { include_inactive: includeInactive } }).then((r) => r.data);

export const createProduct = (input: ProductInput) =>
  api.post<Product>("/products", input).then((r) => r.data);

export const updateProduct = (id: string, input: Partial<ProductInput>) =>
  api.put<Product>(`/products/${id}`, input).then((r) => r.data);

export const deleteProduct = (id: string) => api.delete(`/products/${id}`);

// --- Product types ---

export const getProductTypes = () =>
  api.get<ProductTypeOption[]>("/product-types").then((r) => r.data);

export const createProductType = (label: string) =>
  api.post<ProductTypeOption>("/product-types", { label }).then((r) => r.data);

export const deleteProductType = (key: string) =>
  api.delete(`/product-types/${encodeURIComponent(key)}`);

// --- Terms & Conditions templates ---

export const getTermsTemplates = () =>
  api.get<TermsTemplate[]>("/terms-templates").then((r) => r.data);

export const createTermsTemplate = (input: TermsTemplateInput) =>
  api.post<TermsTemplate>("/terms-templates", input).then((r) => r.data);

export const updateTermsTemplate = (id: string, input: Partial<TermsTemplateInput>) =>
  api.put<TermsTemplate>(`/terms-templates/${encodeURIComponent(id)}`, input).then((r) => r.data);

export const deleteTermsTemplate = (id: string) =>
  api.delete(`/terms-templates/${encodeURIComponent(id)}`);

// --- Events ---

export const getEvents = () => api.get<Event[]>("/events").then((r) => r.data);

export const createEvent = (input: EventInput) =>
  api.post<Event>("/events", input).then((r) => r.data);

export const updateEvent = (id: string, input: Partial<EventInput>) =>
  api.put<Event>(`/events/${id}`, input).then((r) => r.data);

export const deleteEvent = (id: string) => api.delete(`/events/${id}`);

// --- Not Included items & services (reusable list; quotations keep their own copies) ---

export const getNotIncludedItems = (includeInactive = false) =>
  api.get<NotIncludedItem[]>("/not-included-items", { params: { include_inactive: includeInactive } })
    .then((r) => r.data);

export const createNotIncludedItem = (input: NotIncludedItemInput) =>
  api.post<NotIncludedItem>("/not-included-items", input).then((r) => r.data);

export const updateNotIncludedItem = (id: string, input: Partial<NotIncludedItemInput>) =>
  api.put<NotIncludedItem>(`/not-included-items/${id}`, input).then((r) => r.data);

export const deleteNotIncludedItem = (id: string) => api.delete(`/not-included-items/${id}`);

// --- Quotations ---

export const getQuotations = (includeArchived = false) =>
  api.get<QuotationListItem[]>("/quotations", { params: { include_archived: includeArchived } }).then((r) => r.data);

export const getQuotation = (id: string) =>
  api.get<Quotation>(`/quotations/${id}`).then((r) => r.data);

export const createQuotation = (input: QuotationInput) =>
  api.post<Quotation>("/quotations", input).then((r) => r.data);

export const updateQuotation = (id: string, input: Partial<QuotationInput>) =>
  api.put<Quotation>(`/quotations/${id}`, input).then((r) => r.data);

export const archiveQuotation = (id: string) => api.delete(`/quotations/${id}`);

export const restoreQuotation = (id: string) =>
  api.post<Quotation>(`/quotations/${id}/restore`).then((r) => r.data);

export const getQuotationPdfUrl = (id: string) =>
  `${import.meta.env.VITE_API_URL}/quotations/${id}/pdf`;

// --- Saved quotation PDFs ---

export const getQuotationPdfs = (id: string) =>
  api.get<QuotationPdf[]>(`/quotations/${id}/pdfs`).then((r) => r.data);

export const createQuotationPdf = (id: string) =>
  api.post<QuotationPdf>(`/quotations/${id}/pdfs`).then((r) => r.data);

export const deleteQuotationPdf = (id: string, pdfId: string) =>
  api.delete(`/quotations/${id}/pdfs/${pdfId}`);

// Downloads go through the authenticated axios client (a plain link would not send the token).
async function downloadFile(path: string, filename: string) {
  const { data } = await api.get<Blob>(path, { responseType: "blob" });
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// Filename from a Content-Disposition header (RFC 5987 filename* first, then plain filename).
function filenameFromDisposition(header: unknown): string | null {
  if (typeof header !== "string") return null;
  const star = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)/.exec(header);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim());
    } catch {
      // malformed encoding: fall through to the plain filename
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/.exec(header);
  return plain ? plain[1].trim() : null;
}

function timestampedBackupName(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `viziwall-backup-${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-`
    + `${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}.zip`;
}

// Full database backup (zip with all tables, including uploaded files and drawings).
export async function downloadBackup(): Promise<void> {
  const response = await api.get<Blob>("/backup", { responseType: "blob" });
  const filename = filenameFromDisposition(response.headers["content-disposition"]) ?? timestampedBackupName();
  const url = URL.createObjectURL(response.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const downloadQuotationPdf = (id: string, pdfId: string, filename: string) =>
  downloadFile(`/quotations/${id}/pdfs/${pdfId}`, filename);

// --- Quotation drawings (images shown in the quotation above the terms) ---

export const listQuotationDrawings = (id: string) =>
  api.get<QuotationDrawing[]>(`/quotations/${id}/drawings`).then((r) => r.data);

export function uploadQuotationDrawing(id: string, file: File) {
  const form = new FormData();
  form.set("file", file);
  return api.post<QuotationDrawing>(`/quotations/${id}/drawings`, form).then((r) => r.data);
}

export const deleteQuotationDrawing = (id: string, drawingId: string) =>
  api.delete(`/quotations/${id}/drawings/${drawingId}`);

// The image is fetched through axios (Bearer auth), so a plain <img src> to the API would not work.
export const fetchQuotationDrawingBlob = (id: string, drawingId: string) =>
  api.get<Blob>(`/quotations/${id}/drawings/${drawingId}`, { responseType: "blob" }).then((r) => r.data);

// Image types the backend accepts for drawings.
export const DRAWING_ACCEPT = "image/png,image/jpeg,image/gif,image/webp";

// --- Approved projects (id is the quotation id) ---

export const getProjects = () => api.get<ProjectSummary[]>("/projects").then((r) => r.data);

export const getProject = (id: string) =>
  api.get<ProjectDetail>(`/projects/${id}`).then((r) => r.data);

export const updateProject = (
  id: string,
  data: { project_year?: number | null; remaining_payment_amount?: number | null; marked_done?: boolean },
) => api.patch<ProjectDetail>(`/projects/${id}`, data).then((r) => r.data);

export function uploadProjectDocument(id: string, docType: ProjectDocType, file: File, note?: string) {
  const form = new FormData();
  form.set("doc_type", docType);
  form.set("file", file);
  if (note) form.set("note", note);
  return api.post<ProjectDocument>(`/projects/${id}/documents`, form).then((r) => r.data);
}

export const downloadProjectDocument = (id: string, docId: string, filename: string) =>
  downloadFile(`/projects/${id}/documents/${docId}`, filename);

export const deleteProjectDocument = (id: string, docId: string) =>
  api.delete(`/projects/${id}/documents/${docId}`);

// File types the backend accepts for approval proofs and project documents (backend/app/project_files.py).
export const PROJECT_FILE_ACCEPT = ".pdf,.png,.jpg,.jpeg,.gif,.webp,.heic,.eml,.msg,.txt,.doc,.docx";

// Multipart body: axios sets the Content-Type (with boundary) itself for FormData.
export function approveQuotation(id: string, file: File, note?: string) {
  const form = new FormData();
  form.set("file", file);
  if (note && note.trim()) form.set("note", note.trim());
  return api.post<Quotation>(`/quotations/${id}/approve`, form).then((r) => r.data);
}
