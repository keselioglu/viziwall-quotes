import { useState } from "react";
import axios from "axios";
import { downloadBackup } from "../api/endpoints";

// The request uses responseType "blob", so an error body arrives as a Blob, not parsed JSON.
async function backupErrorMessage(err: unknown): Promise<string> {
  const fallback = "Failed to create the backup. Please try again.";
  if (axios.isAxiosError(err)) {
    const data: unknown = err.response?.data;
    try {
      const body = data instanceof Blob ? JSON.parse(await data.text()) : data;
      const detail = (body as { detail?: unknown } | null)?.detail;
      if (typeof detail === "string" && detail) return detail;
    } catch {
      // not JSON: use the fallback
    }
  }
  return fallback;
}

export default function BackupPage() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload() {
    setLoading(true);
    setError(null);
    try {
      await downloadBackup();
    } catch (err) {
      setError(await backupErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <h1>Backup</h1>
      </div>

      <p>
        The backup is a zip file with all database data: customers, quotations, projects, products,
        events, terms, and all uploaded files and drawings.
      </p>
      <p>
        The application code is not included. It is versioned separately in GitHub.
      </p>
      <p>
        The backup holds all customer data. Store it somewhere safe off-site (for example Google
        Drive), not only on this computer.
      </p>

      <button onClick={handleDownload} disabled={loading}>
        {loading ? "Preparing backup…" : "Download full backup"}
      </button>
      {loading && <p className="muted">This can take a moment with many uploaded files.</p>}
      {error && <p className="form-error">{error}</p>}
    </div>
  );
}
