import { useEffect, useMemo, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import {
  createEvent, createQuotation, createQuotationPdf, deleteQuotationDrawing, deleteQuotationPdf, downloadQuotationPdf,
  DRAWING_ACCEPT, getCustomers, getEvents, getNotIncludedItems, getProducts, getProductTypes, getQuotation, getQuotationPdfs, getQuotations,
  getTermsTemplates, listQuotationDrawings, updateQuotation, uploadQuotationDrawing,
} from "../api/endpoints";
import ApprovalProofModal from "../components/ApprovalProofModal";
import DrawingThumb from "../components/DrawingThumb";
import { confirmNavigation, setNavGuard } from "../navGuard";
import { TERMS_FORMAT_HELP } from "../terms";
import { openQuotationView } from "../viewQuotation";
import type {
  Product, ProductType, QuoteLineItemInput, QuoteStatus, QuotationDrawing, QuotationInput,
} from "../types";

const ADD_NEW_EVENT = "__add_new_event__";

// Used as the default line-item category until the product types have loaded.
const FALLBACK_CATEGORY: ProductType = "led_wall";

// A "Not Included" row: a copy of a list item (item_id) or a custom row. No quantity/price, no effect on totals.
interface DraftNotIncludedItem {
  key: string;
  item_id: string | null;
  name: string;
  description: string;
}

interface DraftLineItem extends QuoteLineItemInput {
  key: string;
  category: ProductType;
}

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
  return `${(bytes / 1024).toFixed(1)} KB`;
}

// Move up / move down / remove buttons at the end of an editor row.
function RowActions({ isFirst, isLast, onMove, onRemove }: {
  isFirst: boolean;
  isLast: boolean;
  onMove: (direction: -1 | 1) => void;
  onRemove: () => void;
}) {
  function move(e: MouseEvent<HTMLButtonElement>, direction: -1 | 1) {
    // React may move this row's DOM node, which drops the focus: give it back (keyboard users).
    const button = e.currentTarget;
    const hadFocus = document.activeElement === button;
    onMove(direction);
    if (hadFocus) {
      requestAnimationFrame(() => {
        if (!button.disabled && document.activeElement !== button) button.focus();
      });
    }
  }

  return (
    <div className="row-move-actions">
      <button
        type="button" className="move-btn" title="Move up" aria-label="Move up"
        disabled={isFirst} onClick={(e) => move(e, -1)}
      >
        ↑
      </button>
      <button
        type="button" className="move-btn" title="Move down" aria-label="Move down"
        disabled={isLast} onClick={(e) => move(e, 1)}
      >
        ↓
      </button>
      <button className="danger" onClick={onRemove}>×</button>
    </div>
  );
}

function newLineItem(category: ProductType): DraftLineItem {
  return {
    key: crypto.randomUUID(),
    product_id: null,
    description: "",
    quantity: "1",
    unit_price: "0",
    sort_order: 0,
    category,
  };
}

export default function QuotationEditorPage() {
  const { id } = useParams();
  const isNew = !id || id === "new";
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  // "New Version" flow: an unsaved new quote pre-filled from this source quotation.
  const versionOf = isNew ? searchParams.get("versionOf") : null;

  const { data: existing } = useQuery({
    queryKey: ["quotation", id],
    queryFn: () => getQuotation(id!),
    enabled: !isNew,
  });

  const { data: versionSource } = useQuery({
    queryKey: ["quotation", versionOf],
    queryFn: () => getQuotation(versionOf!),
    enabled: !!versionOf,
  });

  // Only needed to link a superseded quote to its newer version.
  const { data: quotationList } = useQuery({
    queryKey: ["quotations", false],
    queryFn: () => getQuotations(false),
    enabled: existing?.status === "superseded",
  });
  const newerVersion = existing
    ? quotationList?.find((q) => q.previous_version_id === existing.id)
    : undefined;

  const { data: savedPdfs, isLoading: pdfsLoading } = useQuery({
    queryKey: ["quotationPdfs", id],
    queryFn: () => getQuotationPdfs(id!),
    enabled: !isNew,
  });

  const { data: drawings, isLoading: drawingsLoading } = useQuery({
    queryKey: ["quotation-drawings", id],
    queryFn: () => listQuotationDrawings(id!),
    enabled: !isNew,
  });

  const { data: customers } = useQuery({ queryKey: ["customers"], queryFn: () => getCustomers() });
  const { data: products } = useQuery({ queryKey: ["products"], queryFn: () => getProducts() });
  const { data: events } = useQuery({ queryKey: ["events"], queryFn: () => getEvents() });
  const { data: productTypes } = useQuery({ queryKey: ["product-types"], queryFn: () => getProductTypes() });
  const { data: termsTemplates } = useQuery({ queryKey: ["terms-templates"], queryFn: () => getTermsTemplates() });
  const { data: notIncludedList } = useQuery({
    queryKey: ["not-included-items", false],
    queryFn: () => getNotIncludedItems(false),
  });
  const categories = useMemo(
    () => (productTypes ?? []).map((t) => ({ type: t.key, label: t.label })),
    [productTypes]
  );
  const defaultCategory: ProductType = productTypes?.[0]?.key ?? FALLBACK_CATEGORY;
  // Read by the load effect without making product types a dependency (that would reset edited items).
  const defaultCategoryRef = useRef(defaultCategory);
  useEffect(() => {
    defaultCategoryRef.current = defaultCategory;
  }, [defaultCategory]);

  const [customerId, setCustomerId] = useState("");
  const [eventId, setEventId] = useState("");
  const [addingEvent, setAddingEvent] = useState(false);
  const [eventName, setEventName] = useState("");
  const [eventVenue, setEventVenue] = useState("");
  const [eventStart, setEventStart] = useState("");
  const [eventEnd, setEventEnd] = useState("");
  const [installationDays, setInstallationDays] = useState("2");
  const [status, setStatus] = useState<QuoteStatus>("draft");
  const [currency, setCurrency] = useState("EUR");
  const [taxRate, setTaxRate] = useState("0");
  const [advancePayment, setAdvancePayment] = useState(isNew ? "50" : "");
  const [discountAmount, setDiscountAmount] = useState("");
  const [contactName, setContactName] = useState(isNew ? "Tugberk Keselioglu" : "");
  const [contactEmail, setContactEmail] = useState(isNew ? "tugberk@viziwall.com" : "");
  const [serviceDescription, setServiceDescription] = useState("");
  const [notes, setNotes] = useState("");
  const [validUntil, setValidUntil] = useState("");
  // The quotation's own copy of the terms: copied from a template, then editable for this quotation only.
  const [termsTemplateId, setTermsTemplateId] = useState("");
  const [termsTitle, setTermsTitle] = useState("");
  const [termsContent, setTermsContent] = useState("");
  const [items, setItems] = useState<DraftLineItem[]>([newLineItem(FALLBACK_CATEGORY)]);
  const [notIncluded, setNotIncluded] = useState<DraftNotIncludedItem[]>([]);
  const [viewError, setViewError] = useState<string | null>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [drawingError, setDrawingError] = useState<string | null>(null);
  const drawingInputRef = useRef<HTMLInputElement>(null);
  // Unsaved-changes tracking: compare the editable form against a baseline taken after load/save.
  // Line item keys are left out so new object references never count as a change.
  const snapshot = useMemo(
    () =>
      JSON.stringify({
        customerId, eventId, addingEvent, eventName, eventVenue, eventStart, eventEnd,
        installationDays, status, currency, taxRate, advancePayment, discountAmount, contactName, contactEmail,
        serviceDescription, notes, validUntil, termsTemplateId, termsTitle, termsContent,
        items: items.map((it) => ({
          product_id: it.product_id,
          description: it.description,
          quantity: it.quantity,
          unit_price: it.unit_price,
          category: it.category,
        })),
        notIncluded: notIncluded.map((it) => ({ item_id: it.item_id, name: it.name, description: it.description })),
      }),
    [
      customerId, eventId, addingEvent, eventName, eventVenue, eventStart, eventEnd,
      installationDays, status, currency, taxRate, advancePayment, discountAmount, contactName, contactEmail,
      serviceDescription, notes, validUntil, termsTemplateId, termsTitle, termsContent, items, notIncluded,
    ]
  );
  const [baseline, setBaseline] = useState<string | null>(isNew ? snapshot : null);
  const [loadTick, setLoadTick] = useState(0);
  // Load counter and the tick at which to take the baseline. The baseline is only taken once the
  // render carrying that tick has committed, i.e. after the loaded values are in state (even when
  // the data was already cached at mount and the load effect runs in the very first commit).
  const loadCountRef = useRef(0);
  const captureAtTickRef = useRef<number | null>(null);
  const saveSnapshotRef = useRef<string | null>(null);
  const dirty = baseline !== null && snapshot !== baseline;

  const [approving, setApproving] = useState(false);
  // Set after a successful approval so the refetched quotation doesn't wipe unsaved form edits.
  const keepFormOnApprovedRef = useRef(false);

  useEffect(() => {
    // A new version is filled like a loaded quote, but starts as a draft with no valid-until date.
    const isVersion = !existing && !!versionSource;
    const source = existing ?? versionSource;
    if (!source) return;
    if (existing && keepFormOnApprovedRef.current && existing.status === "approved") {
      keepFormOnApprovedRef.current = false;
      return;
    }
    setCustomerId(source.customer_id);
    const matched = events?.find(
      (ev) => ev.name === source.event_name && ev.venue === source.event_venue
    );
    setEventId(matched ? matched.id : "");
    setAddingEvent(!matched && !!source.event_name);
    setEventName(source.event_name || "");
    setEventVenue(source.event_venue || "");
    setEventStart(source.event_start_date || "");
    setEventEnd(source.event_end_date || "");
    setInstallationDays(String(source.installation_days ?? 2));
    setStatus(isVersion ? "draft" : source.status);
    setCurrency(source.currency);
    setTaxRate(source.tax_rate_percent);
    setAdvancePayment(source.advance_payment_percent ?? "");
    setDiscountAmount(source.discount_amount ?? "");
    setContactName(source.contact_name ?? "Tugberk Keselioglu");
    setContactEmail(source.contact_email ?? "tugberk@viziwall.com");
    setServiceDescription(source.service_description || "");
    setNotes(source.notes || "");
    setValidUntil(isVersion ? "" : source.valid_until || "");
    // A new version keeps the source's (possibly edited) terms, not the current default template.
    setTermsTemplateId(source.terms_template_id ?? "");
    setTermsTitle(source.terms_title ?? "");
    setTermsContent(source.terms_content ?? "");
    setItems(
      source.line_items.length
        ? source.line_items.map((li) => ({
            ...li,
            key: isVersion ? crypto.randomUUID() : li.id,
            category: products?.find((p) => p.id === li.product_id)?.product_type ?? defaultCategoryRef.current,
          }))
        : [newLineItem(defaultCategoryRef.current)]
    );
    setNotIncluded(
      (source.not_included_items ?? []).map((it) => ({
        key: isVersion ? crypto.randomUUID() : it.id,
        item_id: it.item_id,
        name: it.name,
        description: it.description ?? "",
      }))
    );
    // Take the baseline once the loaded values have rendered (loadTick forces this even when unchanged).
    loadCountRef.current += 1;
    captureAtTickRef.current = loadCountRef.current;
    setLoadTick(loadCountRef.current);
  }, [existing, versionSource, events, products]);

  // A brand-new quote (no source) starts with the default template's terms, once, when the templates
  // have loaded. Done during render (not in an effect) so the prefill and the baseline update land together;
  // the baseline gets the same terms, so the prefill alone does not count as a change.
  const [termsPrefilled, setTermsPrefilled] = useState(false);
  if (isNew && !versionOf && !termsPrefilled && termsTemplates) {
    setTermsPrefilled(true);
    const template = termsTemplates.find((t) => t.is_default) ?? termsTemplates[0];
    if (template) {
      const terms = { termsTemplateId: template.id, termsTitle: template.title, termsContent: template.content };
      setTermsTemplateId(terms.termsTemplateId);
      setTermsTitle(terms.termsTitle);
      setTermsContent(terms.termsContent);
      setBaseline((prev) => (prev === null ? prev : JSON.stringify({ ...JSON.parse(prev), ...terms })));
    }
  }

  useEffect(() => {
    if (captureAtTickRef.current === null || captureAtTickRef.current !== loadTick) return;
    captureAtTickRef.current = null;
    setBaseline(snapshot);
  }, [snapshot, loadTick]);

  useEffect(() => {
    if (!dirty) {
      setNavGuard(null);
      return;
    }
    setNavGuard(() => confirm("You have unsaved changes. Leave without saving?"));
    return () => setNavGuard(null);
  }, [dirty]);

  useEffect(() => {
    function handleBeforeUnload(e: BeforeUnloadEvent) {
      if (!dirty) return;
      e.preventDefault();
    }
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [dirty]);

  const saveMutation = useMutation({
    mutationFn: (input: QuotationInput) =>
      isNew ? createQuotation(input) : updateQuotation(id!, input),
    onSuccess: (saved) => {
      if (saveSnapshotRef.current !== null) setBaseline(saveSnapshotRef.current);
      queryClient.invalidateQueries({ queryKey: ["quotations"] });
      queryClient.invalidateQueries({ queryKey: ["quotation", saved.id] });
      // The source of a new version is now marked superseded by the backend.
      if (isNew && versionOf) queryClient.invalidateQueries({ queryKey: ["quotation", versionOf] });
      navigate(`/quotations/${saved.id}`);
    },
  });

  const createPdfMutation = useMutation({
    mutationFn: () => createQuotationPdf(id!),
    onSuccess: () => {
      // Saving a PDF moves a draft quotation to waiting on the server, so reload the quotation too.
      queryClient.invalidateQueries({ queryKey: ["quotationPdfs", id] });
      queryClient.invalidateQueries({ queryKey: ["quotation", id] });
      queryClient.invalidateQueries({ queryKey: ["quotations"] });
    },
  });

  const uploadDrawingMutation = useMutation({
    mutationFn: (file: File) => uploadQuotationDrawing(id!, file),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["quotation-drawings", id] }),
  });

  const deleteDrawingMutation = useMutation({
    mutationFn: (drawingId: string) => deleteQuotationDrawing(id!, drawingId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["quotation-drawings", id] }),
  });

  const deletePdfMutation = useMutation({
    mutationFn: (pdfId: string) => deleteQuotationPdf(id!, pdfId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["quotationPdfs", id] }),
  });

  function updateItem(key: string, patch: Partial<DraftLineItem>) {
    setItems((prev) => prev.map((it) => (it.key === key ? { ...it, ...patch } : it)));
  }

  function removeItem(key: string) {
    setItems((prev) => prev.filter((it) => it.key !== key));
  }

  // Swap a line item with its nearest neighbour of the same category (one table on screen, one group in
  // the PDF). Items of other categories keep their positions, and buildInput saves the array order.
  function moveItem(key: string, direction: -1 | 1) {
    setItems((prev) => {
      const from = prev.findIndex((it) => it.key === key);
      if (from === -1) return prev;
      let to = from + direction;
      while (to >= 0 && to < prev.length && prev[to].category !== prev[from].category) to += direction;
      if (to < 0 || to >= prev.length) return prev;
      const next = [...prev];
      [next[from], next[to]] = [next[to], next[from]];
      return next;
    });
  }

  function addItem(category: ProductType) {
    setItems((prev) => [...prev, newLineItem(category)]);
  }

  function addNotIncludedFromList(itemId: string) {
    const item = notIncludedList?.find((it) => it.id === itemId);
    if (!item) return;
    setNotIncluded((prev) => [
      ...prev,
      { key: crypto.randomUUID(), item_id: item.id, name: item.name, description: item.description ?? "" },
    ]);
  }

  function addCustomNotIncluded() {
    setNotIncluded((prev) => [...prev, { key: crypto.randomUUID(), item_id: null, name: "", description: "" }]);
  }

  function updateNotIncluded(key: string, patch: Partial<DraftNotIncludedItem>) {
    setNotIncluded((prev) => prev.map((it) => (it.key === key ? { ...it, ...patch } : it)));
  }

  function removeNotIncluded(key: string) {
    setNotIncluded((prev) => prev.filter((it) => it.key !== key));
  }

  function moveNotIncluded(key: string, direction: -1 | 1) {
    setNotIncluded((prev) => {
      const from = prev.findIndex((it) => it.key === key);
      const to = from + direction;
      if (from === -1 || to < 0 || to >= prev.length) return prev;
      const next = [...prev];
      [next[from], next[to]] = [next[to], next[from]];
      return next;
    });
  }

  function pickEvent(selection: string) {
    if (selection === ADD_NEW_EVENT) {
      setEventId("");
      setAddingEvent(true);
      setEventName("");
      setEventVenue("");
      setEventStart("");
      setEventEnd("");
      return;
    }
    setAddingEvent(false);
    setEventId(selection);
    const event = events?.find((ev) => ev.id === selection);
    if (!event) return;
    setEventName(event.name);
    setEventVenue(event.venue || "");
    setEventStart(event.default_start_date || "");
    setEventEnd(event.default_end_date || "");
  }

  function pickTermsTemplate(selection: string) {
    const template = termsTemplates?.find((t) => t.id === selection);
    if (!template) {
      // "Custom": keep the current text, just unlink it from any template.
      setTermsTemplateId("");
      return;
    }
    const current = termsTemplates?.find((t) => t.id === termsTemplateId);
    const edited =
      termsContent.trim() !== "" &&
      (termsContent !== (current?.content ?? "") || termsTitle !== (current?.title ?? ""));
    if (edited && !confirm("The terms text was edited for this quotation. Replace it with the selected template?")) {
      return;
    }
    setTermsTemplateId(template.id);
    setTermsTitle(template.title);
    setTermsContent(template.content);
  }

  function pickProduct(key: string, productId: string) {
    const product = products?.find((p) => p.id === productId);
    if (!product) {
      updateItem(key, { product_id: null });
      return;
    }
    updateItem(key, {
      product_id: product.id,
      description: product.description || product.name,
      unit_price: product.unit_price,
    });
  }

  function computeTotals() {
    const subtotal = items.reduce((sum, it) => {
      const qty = parseFloat(it.quantity) || 0;
      const price = parseFloat(it.unit_price) || 0;
      return sum + qty * price;
    }, 0);
    const discount = parseFloat(discountAmount) || 0;
    const discountedSubtotal = subtotal - discount;
    const tax = discountedSubtotal * ((parseFloat(taxRate) || 0) / 100);
    const total = discountedSubtotal + tax;
    const advance = advancePayment ? total * (parseFloat(advancePayment) / 100) : null;
    return { subtotal, discount, tax, total, advance };
  }

  async function buildInput(): Promise<QuotationInput | null> {
    if (!customerId) {
      alert("Please select a customer.");
      return null;
    }
    // Remember what is being saved so the form counts as clean once the save succeeds.
    saveSnapshotRef.current = snapshot;

    if (addingEvent && eventName.trim()) {
      const alreadyExists = events?.some(
        (ev) => ev.name === eventName.trim() && (ev.venue || "") === eventVenue.trim()
      );
      if (!alreadyExists) {
        try {
          await createEvent({
            name: eventName.trim(),
            venue: eventVenue.trim() || null,
            default_start_date: eventStart || null,
            default_end_date: eventEnd || null,
          });
          queryClient.invalidateQueries({ queryKey: ["events"] });
        } catch {
          // Non-fatal — the quote still saves with this event name/venue as free text.
        }
      }
    }

    return {
      customer_id: customerId,
      event_name: eventName || null,
      event_venue: eventVenue || null,
      event_start_date: eventStart || null,
      event_end_date: eventEnd || null,
      event_dates_text: (existing ?? versionSource)?.event_dates_text ?? null,
      installation_days: parseInt(installationDays, 10) || 2,
      status,
      currency,
      tax_rate_percent: parseFloat(taxRate) || 0,
      advance_payment_percent: advancePayment.trim() ? parseFloat(advancePayment) : null,
      notes: notes || null,
      valid_until: validUntil || null,
      service_description: serviceDescription.trim() || null,
      discount_amount: discountAmount.trim() ? parseFloat(discountAmount) : null,
      historical_total_amount: existing?.historical_total_amount ? Number(existing.historical_total_amount) : null,
      quotation_date_text: existing?.quotation_date_text ?? null,
      contact_name: contactName.trim() || null,
      contact_email: contactEmail.trim() || null,
      terms_template_id: termsTemplateId || null,
      terms_title: termsTitle.trim() || null,
      terms_content: termsContent.trim() ? termsContent : null,
      ...(isNew && versionOf ? { previous_version_id: versionOf } : {}),
      line_items: items
        .filter((it) => it.description.trim() || it.product_id || parseFloat(it.unit_price) !== 0)
        .map((it, idx) => ({
          product_id: it.product_id,
          description: it.description,
          quantity: it.quantity,
          unit_price: it.unit_price,
          sort_order: idx,
        })),
      not_included_items: notIncluded
        .filter((it) => it.name.trim())
        .map((it, idx) => ({
          item_id: it.item_id,
          name: it.name.trim(),
          description: it.description.trim() || null,
          sort_order: idx,
        })),
    };
  }

  function handleStatusChange(newStatus: QuoteStatus) {
    // Approving needs a proof file: it goes through the modal (POST /approve), never through Save (PUT).
    if (newStatus === "approved" && !isNew && existing?.status !== "approved") {
      setApproving(true);
      return;
    }
    setStatus(newStatus);
  }

  function handleApproved() {
    setApproving(false);
    keepFormOnApprovedRef.current = true;
    setStatus("approved");
    // The status is already saved by POST /approve, so it must not count as an unsaved change.
    setBaseline((prev) => (prev === null ? prev : JSON.stringify({ ...JSON.parse(prev), status: "approved" })));
    queryClient.invalidateQueries({ queryKey: ["quotation", id] });
    queryClient.invalidateQueries({ queryKey: ["quotations"] });
    queryClient.invalidateQueries({ queryKey: ["quotationPdfs", id] });
    queryClient.invalidateQueries({ queryKey: ["projects"] });
  }

  async function handleSave() {
    const input = await buildInput();
    if (!input) return;
    saveMutation.mutate(input);
  }

  function handleNewVersion() {
    if (!id || !confirmNavigation()) return;
    navigate(`/quotations/new?versionOf=${id}`);
  }

  async function handleView() {
    setViewError(null);
    try {
      if (isNew) {
        const input = await buildInput();
        if (!input) return;
        const saved = await saveMutation.mutateAsync(input);
        openQuotationView(saved.quote_number);
      } else if (existing) {
        openQuotationView(existing.quote_number);
      }
    } catch {
      setViewError("Could not open the quotation preview. Please try again.");
    }
  }

  async function handleSavePdf() {
    if (isNew) return;
    setPdfError(null);
    const input = await buildInput();
    if (!input) return;
    try {
      // Save first so the stored PDF matches what is on screen.
      await saveMutation.mutateAsync(input);
    } catch {
      setPdfError("Could not save the quotation, so no PDF was generated.");
      return;
    }
    try {
      await createPdfMutation.mutateAsync();
    } catch (err) {
      setPdfError(apiErrorMessage(err, "Failed to generate the PDF."));
    }
  }

  async function handleDownloadPdf(pdfId: string, filename: string) {
    setPdfError(null);
    try {
      await downloadQuotationPdf(id!, pdfId, filename);
    } catch {
      setPdfError("Failed to download the PDF.");
    }
  }

  async function handleDeletePdf(pdfId: string, filename: string) {
    if (!window.confirm(`Delete saved PDF "${filename}"?`)) return;
    setPdfError(null);
    try {
      await deletePdfMutation.mutateAsync(pdfId);
    } catch (err) {
      setPdfError(apiErrorMessage(err, "Failed to delete the PDF."));
    }
  }

  async function handleDrawingFiles(files: FileList | null) {
    const list = files ? Array.from(files) : [];
    if (drawingInputRef.current) drawingInputRef.current.value = ""; // allow picking the same file again
    if (!list.length) return;
    setDrawingError(null);
    for (const file of list) {
      try {
        await uploadDrawingMutation.mutateAsync(file);
      } catch (err) {
        setDrawingError(apiErrorMessage(err, `Failed to upload "${file.name}".`));
        return;
      }
    }
  }

  async function handleDeleteDrawing(drawing: QuotationDrawing) {
    if (!window.confirm(`Delete drawing "${drawing.filename}"?`)) return;
    setDrawingError(null);
    try {
      await deleteDrawingMutation.mutateAsync(drawing.id);
    } catch (err) {
      setDrawingError(apiErrorMessage(err, "Failed to delete the drawing."));
    }
  }

  const pdfBusy = saveMutation.isPending || createPdfMutation.isPending;
  const { subtotal, discount, tax, total, advance } = computeTotals();

  return (
    <div>
      <div className="page-header">
        <h1>
          {isNew
            ? versionOf
              ? `New version of ${versionSource?.quote_number ?? "..."}`
              : "New Quotation"
            : existing?.quote_number || "Quotation"}
        </h1>
        <div className="header-actions">
          <button onClick={handleView} disabled={saveMutation.isPending}>
            {isNew ? "Save & View" : "View"}
          </button>
          <button onClick={handleSave} disabled={saveMutation.isPending}>
            {saveMutation.isPending ? "Saving..." : "Save"}
          </button>
          {!isNew && (
            <button onClick={handleSavePdf} disabled={pdfBusy}>
              {createPdfMutation.isPending ? "Generating..." : "Save PDF"}
            </button>
          )}
          {!isNew && existing && existing.status !== "archived" && (
            <button onClick={handleNewVersion} disabled={saveMutation.isPending}>
              New Version
            </button>
          )}
        </div>
      </div>
      {existing?.status === "superseded" && (
        <p className="muted">
          This quotation has a newer version
          {newerVersion && (
            <>: <Link to={`/quotations/${newerVersion.id}`}>{newerVersion.quote_number}</Link></>
          )}
          .
        </p>
      )}
      {viewError && <p className="form-error">{viewError}</p>}
      {saveMutation.isError && <p className="form-error">Failed to save quotation.</p>}
      {pdfError && <p className="form-error">{pdfError}</p>}

      <div className="quote-form-grid">
        <label>
          Customer *
          <select value={customerId} onChange={(e) => setCustomerId(e.target.value)} required>
            <option value="">Select a customer...</option>
            {customers?.map((c) => (
              <option key={c.id} value={c.id}>{c.company_name}</option>
            ))}
          </select>
        </label>
        <label>
          Status
          <select value={status} onChange={(e) => handleStatusChange(e.target.value as QuoteStatus)}>
            <option value="draft">Draft</option>
            <option value="sent">Sent</option>
            <option value="follow_up_sent">Follow up sent</option>
            <option value="new_version_sent">Active</option>
            <option value="waiting">Waiting</option>
            <option value="approved" disabled={isNew} title={isNew ? "Save the quotation first" : undefined}>
              Approved
            </option>
            <option value="declined">Declined</option>
            <option value="cancelled">Cancelled</option>
            <option value="expired">Expired</option>
            <option value="superseded">Has a newer version</option>
            <option value="archived">Archived</option>
          </select>
        </label>
        <label>
          Event
          {addingEvent ? (
            <div className="inline-field-with-action">
              <input
                autoFocus value={eventName}
                placeholder="New event name..."
                onChange={(e) => setEventName(e.target.value)}
              />
              {events && events.length > 0 && (
                <button
                  type="button"
                  className="link-button"
                  onClick={() => pickEvent(events[0].id)}
                >
                  Choose existing
                </button>
              )}
            </div>
          ) : (
            <select value={eventId} onChange={(e) => pickEvent(e.target.value)}>
              <option value="">Select an event...</option>
              {events?.map((ev) => (
                <option key={ev.id} value={ev.id}>{ev.name}{ev.venue ? ` — ${ev.venue}` : ""}</option>
              ))}
              <option value={ADD_NEW_EVENT}>+ Add new event...</option>
            </select>
          )}
        </label>
        <label>
          Venue
          <input value={eventVenue} onChange={(e) => setEventVenue(e.target.value)} />
        </label>
        <label>
          Event Start
          <input type="date" value={eventStart} onChange={(e) => setEventStart(e.target.value)} />
        </label>
        <label>
          Event End
          <input type="date" value={eventEnd} onChange={(e) => setEventEnd(e.target.value)} />
        </label>
        <label>
          Installation Days
          <input
            type="number" step="1" min="0"
            value={installationDays}
            onChange={(e) => setInstallationDays(e.target.value)}
          />
        </label>
        <label className="service-description-field">
          Service Description
          <textarea
            value={serviceDescription}
            onChange={(e) => setServiceDescription(e.target.value)}
            placeholder="Leave blank to auto-generate from the line items (e.g. &quot;End-to-End LED Wall Rental and Setup&quot;)"
          />
        </label>
        <label>
          Currency
          <select value={currency} onChange={(e) => setCurrency(e.target.value)}>
            <option value="EUR">EUR</option>
            <option value="USD">USD</option>
            <option value="GBP">GBP</option>
          </select>
        </label>
        <label>
          Tax Rate (%)
          <input type="number" step="0.01" value={taxRate} onChange={(e) => setTaxRate(e.target.value)} />
        </label>
        <label>
          Advance Payment (%)
          <input
            type="number" step="0.01" min="0" max="100"
            placeholder="e.g. 30"
            value={advancePayment}
            onChange={(e) => setAdvancePayment(e.target.value)}
          />
        </label>
        <label>
          Discount ({currency})
          <input
            type="number" step="0.01" min="0"
            placeholder="0.00"
            value={discountAmount}
            onChange={(e) => setDiscountAmount(e.target.value)}
          />
        </label>
        <label>
          Valid Until
          <input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
        </label>
        <label>
          Contact Name
          <input value={contactName} onChange={(e) => setContactName(e.target.value)} />
        </label>
        <label>
          Contact Email
          <input type="email" value={contactEmail} onChange={(e) => setContactEmail(e.target.value)} />
        </label>
      </div>

      <h2 className="section-title">Line Items</h2>
      {categories.map(({ type: category, label }) => {
        const categoryItems = items.filter((it) => it.category === category);
        const categoryProducts = products?.filter((p) => p.product_type === category) ?? [];
        return (
          <div key={category} className="line-items-category">
            <h3 className="line-items-category-title">{label}</h3>
            {categoryItems.length > 0 && (
              <table className="data-table line-items-table">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>Description</th>
                    <th>Qty</th>
                    <th>Unit Price</th>
                    <th>Line Total</th>
                    <th className="col-actions"></th>
                  </tr>
                </thead>
                <tbody>
                  {categoryItems.map((item, idx) => {
                    const qty = parseFloat(item.quantity) || 0;
                    const price = parseFloat(item.unit_price) || 0;
                    const lineTotal = qty * price;
                    const unit = products?.find((p) => p.id === item.product_id)?.unit;
                    return (
                      <tr key={item.key}>
                        <td className="col-product">
                          <select
                            value={item.product_id || ""}
                            onChange={(e) => pickProduct(item.key, e.target.value)}
                          >
                            <option value="">Custom line item</option>
                            {categoryProducts.map((p: Product) => (
                              <option key={p.id} value={p.id}>{p.name}</option>
                            ))}
                          </select>
                        </td>
                        <td className="col-description">
                          <input
                            value={item.description}
                            onChange={(e) => updateItem(item.key, { description: e.target.value })}
                          />
                        </td>
                        <td>
                          <div className="qty-with-unit">
                            <input
                              type="number" step="0.01" className="num-input"
                              value={item.quantity}
                              onChange={(e) => updateItem(item.key, { quantity: e.target.value })}
                            />
                            {unit && <span className="unit-label">{unit}</span>}
                          </div>
                        </td>
                        <td>
                          <input
                            type="number" step="0.01" className="num-input"
                            value={item.unit_price}
                            onChange={(e) => updateItem(item.key, { unit_price: e.target.value })}
                          />
                        </td>
                        <td className="num-cell">{lineTotal.toFixed(2)} {currency}</td>
                        <td className="col-actions">
                          <RowActions
                            isFirst={idx === 0}
                            isLast={idx === categoryItems.length - 1}
                            onMove={(direction) => moveItem(item.key, direction)}
                            onRemove={() => removeItem(item.key)}
                          />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
            <button onClick={() => addItem(category)}>+ Add {label} Item</button>
          </div>
        );
      })}

      <div className="quote-totals">
        <div><span>Subtotal</span><span>{subtotal.toFixed(2)} {currency}</span></div>
        {discount > 0 && (
          <div><span>Discount</span><span>-{discount.toFixed(2)} {currency}</span></div>
        )}
        <div><span>Tax ({taxRate || 0}%)</span><span>{tax.toFixed(2)} {currency}</span></div>
        <div className="total-line"><span>Total</span><span>{total.toFixed(2)} {currency}</span></div>
        {advance !== null && (
          <div><span>Advance Payment ({advancePayment}%)</span><span>{advance.toFixed(2)} {currency}</span></div>
        )}
      </div>

      <h2 className="section-title">Not Included</h2>
      <div className="not-included-section">
        {notIncluded.length > 0 && (
          <table className="data-table not-included-table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Description</th>
                <th className="col-actions"></th>
              </tr>
            </thead>
            <tbody>
              {notIncluded.map((it, idx) => (
                <tr key={it.key}>
                  <td className="col-product">
                    <input
                      value={it.name}
                      placeholder="Name"
                      onChange={(e) => updateNotIncluded(it.key, { name: e.target.value })}
                    />
                  </td>
                  <td className="col-description">
                    <input
                      value={it.description}
                      placeholder="Description (optional)"
                      onChange={(e) => updateNotIncluded(it.key, { description: e.target.value })}
                    />
                  </td>
                  <td className="col-actions">
                    <RowActions
                      isFirst={idx === 0}
                      isLast={idx === notIncluded.length - 1}
                      onMove={(direction) => moveNotIncluded(it.key, direction)}
                      onRemove={() => removeNotIncluded(it.key)}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="not-included-actions">
          <select value="" onChange={(e) => addNotIncludedFromList(e.target.value)}>
            <option value="">Add from list...</option>
            {notIncludedList?.map((it) => (
              <option key={it.id} value={it.id}>{it.name}</option>
            ))}
          </select>
          <button type="button" onClick={addCustomNotIncluded}>+ Add custom item</button>
        </div>
      </div>

      <label className="notes-field">
        Notes
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>

      <h2 className="section-title">Drawings</h2>
      {isNew ? (
        <p className="muted">Save the quotation first to add drawings.</p>
      ) : (
        <>
          <div className="drawings-actions">
            <button
              type="button"
              onClick={() => drawingInputRef.current?.click()}
              disabled={uploadDrawingMutation.isPending}
            >
              {uploadDrawingMutation.isPending ? "Uploading..." : "Upload drawing"}
            </button>
            <input
              ref={drawingInputRef}
              type="file"
              accept={DRAWING_ACCEPT}
              multiple
              hidden
              onChange={(e) => handleDrawingFiles(e.target.files)}
            />
          </div>
          {drawingError && <p className="form-error">{drawingError}</p>}
          {drawingsLoading ? (
            <p className="muted">Loading...</p>
          ) : !drawings?.length ? (
            <p className="muted">No drawings yet.</p>
          ) : (
            <div className="drawings-grid">
              {drawings.map((drawing) => (
                <DrawingThumb
                  key={drawing.id}
                  quotationId={id!}
                  drawing={drawing}
                  deleting={deleteDrawingMutation.isPending}
                  onDelete={handleDeleteDrawing}
                />
              ))}
            </div>
          )}
        </>
      )}

      <h2 className="section-title">Terms &amp; Conditions</h2>
      <div className="terms-section">
        <label>
          Template
          <select value={termsTemplateId} onChange={(e) => pickTermsTemplate(e.target.value)}>
            <option value="">(Custom / no template)</option>
            {termsTemplates?.map((t) => (
              <option key={t.id} value={t.id}>{t.name}{t.is_default ? " (default)" : ""}</option>
            ))}
          </select>
        </label>
        <label>
          Title
          <input value={termsTitle} onChange={(e) => setTermsTitle(e.target.value)} />
        </label>
        <label>
          Content
          <textarea
            className="terms-content-input"
            value={termsContent}
            onChange={(e) => setTermsContent(e.target.value)}
          />
        </label>
        <p className="field-hint">
          These terms are for this quotation only: changes here do not affect the template. Leave the content
          empty to show no terms. {TERMS_FORMAT_HELP}
        </p>
      </div>

      {!isNew && (
        <>
          <h2 className="section-title">Saved PDFs</h2>
          <table className="data-table">
            <thead>
              <tr>
                <th>File</th>
                <th>Created</th>
                <th>Size</th>
                <th>Created By</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {pdfsLoading ? (
                <tr><td colSpan={5} className="empty-row">Loading...</td></tr>
              ) : !savedPdfs?.length ? (
                <tr>
                  <td colSpan={5} className="empty-row">
                    {createPdfMutation.isPending ? "Generating..." : "No saved PDFs yet. Use Save PDF to store one."}
                  </td>
                </tr>
              ) : (
                savedPdfs.map((pdf) => (
                  <tr key={pdf.id}>
                    <td>{pdf.filename}</td>
                    <td>{formatDateTime(pdf.created_at)}</td>
                    <td>{formatSize(pdf.size_bytes)}</td>
                    <td>{pdf.created_by?.name || <span className="muted">(unknown)</span>}</td>
                    <td className="row-actions">
                      <button onClick={() => handleDownloadPdf(pdf.id, pdf.filename)}>Download</button>
                      <button
                        className="danger"
                        onClick={() => handleDeletePdf(pdf.id, pdf.filename)}
                        disabled={deletePdfMutation.isPending}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </>
      )}

      {approving && id && (
        <ApprovalProofModal
          quotationId={id}
          quoteNumber={existing?.quote_number ?? ""}
          onCancel={() => setApproving(false)}
          onApproved={handleApproved}
        />
      )}
    </div>
  );
}
