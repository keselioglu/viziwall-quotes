export type ProductType = string;

export interface ProductTypeOption {
  key: string;
  label: string;
  sort_order: number;
  product_count: number;
}
export type QuoteStatus =
  | "draft"
  | "sent"
  | "follow_up_sent"
  | "new_version_sent"
  | "waiting"
  | "approved"
  | "declined"
  | "cancelled"
  | "expired"
  | "superseded"
  | "archived";

export interface Customer {
  id: string;
  external_id: string | null;
  company_name: string | null;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  country: string | null;
  invoice_address: string | null;
  vat_number: string | null;
  company_reg_number: string | null;
  contact2_name: string | null;
  contact2_email: string | null;
  contact2_phone: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export type CustomerInput = Omit<Customer, "id" | "created_at" | "updated_at">;

export interface Product {
  id: string;
  product_type: ProductType;
  name: string;
  description: string | null;
  unit_price: string;
  unit: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export type ProductInput = Omit<Product, "id" | "created_at" | "updated_at">;

export interface Event {
  id: string;
  name: string;
  venue: string | null;
  default_start_date: string | null;
  default_end_date: string | null;
  created_at: string;
  updated_at: string;
}

export type EventInput = Omit<Event, "id" | "created_at" | "updated_at">;

// Terms & Conditions template. Content markup: '# ' heading, '- ' bullet, blank line = new paragraph.
export interface TermsTemplate {
  id: string;
  name: string;
  title: string;
  content: string;
  is_default: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface TermsTemplateInput {
  name: string;
  title: string;
  content: string;
  is_default?: boolean;
  sort_order?: number;
}

// Reusable "Not Included" list item; quotations keep their own copies (QuotationNotIncludedItem).
export interface NotIncludedItem {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  sort_order: number;
  created_at: string;
  updated_at: string;
}

export interface NotIncludedItemInput {
  name: string;
  description: string | null;
  is_active: boolean;
}

export interface QuotationNotIncludedItem {
  id: string;
  item_id: string | null;
  name: string;
  description: string | null;
  sort_order: number;
}

export type QuotationNotIncludedItemInput = Omit<QuotationNotIncludedItem, "id">;

export interface QuoteLineItem {
  id: string;
  product_id: string | null;
  description: string;
  quantity: string;
  unit_price: string;
  sort_order: number;
  line_total: string;
  product_type: ProductType | null;
}

export type QuoteLineItemInput = Omit<QuoteLineItem, "id" | "line_total" | "product_type">;

export interface Quotation {
  id: string;
  quote_number: string;
  previous_version_id: string | null;
  customer_id: string;
  event_name: string | null;
  event_venue: string | null;
  event_start_date: string | null;
  event_end_date: string | null;
  event_dates_text: string | null;
  installation_days: number;
  status: QuoteStatus;
  currency: string;
  tax_rate_percent: string;
  advance_payment_percent: string | null;
  notes: string | null;
  valid_until: string | null;
  service_description: string | null;
  discount_amount: string | null;
  historical_total_amount: string | null;
  quotation_date_text: string | null;
  contact_name: string | null;
  contact_email: string | null;
  // The quotation's own copy of the terms (copied from a template, then editable per quotation).
  terms_template_id: string | null;
  terms_title: string | null;
  terms_content: string | null;
  created_at: string;
  updated_at: string;
  line_items: QuoteLineItem[];
  not_included_items: QuotationNotIncludedItem[];
  customer: Customer;
  subtotal: string;
  tax_amount: string;
  total: string;
  advance_payment_amount: string | null;
  project_year: number | null;
  remaining_payment_amount: string | null;
}

export interface QuotationListItem {
  id: string;
  quote_number: string;
  previous_version_id: string | null;
  status: QuoteStatus;
  event_name: string | null;
  event_venue: string | null;
  event_start_date: string | null;
  event_end_date: string | null;
  event_dates_text: string | null;
  created_at: string;
  customer: Customer;
  discount_amount: string | null;
  subtotal: string;
  net_total: string;
  total: string;
}

export interface QuotationInput {
  customer_id: string;
  event_name: string | null;
  event_venue: string | null;
  event_start_date: string | null;
  event_end_date: string | null;
  event_dates_text: string | null;
  installation_days: number;
  status: QuoteStatus;
  currency: string;
  tax_rate_percent: number;
  advance_payment_percent: number | null;
  notes: string | null;
  valid_until: string | null;
  service_description: string | null;
  discount_amount: number | null;
  historical_total_amount: number | null;
  quotation_date_text: string | null;
  contact_name: string | null;
  contact_email: string | null;
  terms_template_id: string | null;
  terms_title: string | null;
  terms_content: string | null;
  // Set when creating a new version of that quotation (backend numbers it <base>-V<n>).
  previous_version_id?: string | null;
  line_items: QuoteLineItemInput[];
  not_included_items: QuotationNotIncludedItemInput[];
}

export interface User {
  id: string;
  email: string;
  name: string;
  is_active: boolean;
}

export interface QuotationPdf {
  id: string;
  quotation_id: string;
  filename: string;
  size_bytes: number;
  created_at: string;
  created_by: User | null;
}

export interface QuotationDrawing {
  id: string;
  quotation_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sort_order: number;
  created_at: string;
  created_by: User | null;
}

export type ProjectDocType =
  | "approval_proof"
  | "advance_invoice"
  | "advance_payment_proof"
  | "final_invoice"
  | "final_payment_proof";

export type ProjectStepKey = "quotation_pdf" | ProjectDocType;

export type ProjectStepState = "done" | "missing" | "not_required";

export interface ProjectStep {
  key: ProjectStepKey;
  label: string;
  state: ProjectStepState;
  count: number;
}

export interface ProjectDocument {
  id: string;
  quotation_id: string;
  doc_type: ProjectDocType;
  filename: string;
  content_type: string | null;
  size_bytes: number;
  note: string | null;
  created_at: string;
  created_by: User | null;
}

export interface ProjectSummary {
  id: string; // the quotation id
  quote_number: string;
  status: QuoteStatus;
  customer: string | null;
  event_name: string | null;
  event_start_date: string | null;
  event_end_date: string | null;
  total: string;
  currency: string;
  advance_payment_percent: string | null;
  approved_at: string | null;
  project_year: number | null;
  remaining_payment_amount: string | null;
  steps: ProjectStep[];
  done_count: number;
  required_count: number;
  is_done: boolean;
  marked_done: boolean;
  moved_to_past: boolean; // kept out of the "Done" list; still listed under Past projects
}

export interface ProjectDetail extends ProjectSummary {
  documents: ProjectDocument[];
  pdfs: QuotationPdf[];
}
