import { useEffect, useState } from "react";
import { fetchQuotationDrawingBlob } from "../api/endpoints";
import type { QuotationDrawing } from "../types";

interface Props {
  quotationId: string;
  drawing: QuotationDrawing;
  deleting: boolean;
  onDelete: (drawing: QuotationDrawing) => void;
}

// Thumbnail of a quotation drawing. The image is loaded through the authenticated API client
// into an object URL, which is revoked again on unmount.
export default function DrawingThumb({ quotationId, drawing, deleting, onDelete }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    fetchQuotationDrawingBlob(quotationId, drawing.id)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [quotationId, drawing.id]);

  return (
    <div className="drawing-thumb">
      <div className="drawing-thumb-image">
        {url ? (
          <img src={url} alt={drawing.filename} />
        ) : (
          <span className="muted">{failed ? "Could not load image" : "Loading..."}</span>
        )}
      </div>
      <div className="drawing-thumb-footer">
        <span className="drawing-thumb-name" title={drawing.filename}>{drawing.filename}</span>
        <button type="button" className="danger" onClick={() => onDelete(drawing)} disabled={deleting}>
          Delete
        </button>
      </div>
    </div>
  );
}
