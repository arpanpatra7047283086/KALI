import { useEffect, useRef, useState } from "react";
import { Check, FileText, MoreVertical, Search, Trash2, Upload, X } from "lucide-react";
import { deleteAllDocuments, deleteDocument, listDocuments, uploadDocument } from "../Actions/DashboardAction.js";
import { CircularLoader } from "../components/Loader.jsx";

const formatBytes = (bytes) => {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
};

const normalizeDocument = (document) => ({
  id: document.id || document.document_id || document._id,
  name: document.title || document.name || document.filename || "Untitled document",
  filename: document.filename || document.name || document.title || "document",

  type: (document.filename?.split(".").pop() || "file").toUpperCase(),
  size: formatBytes(document.size),
  pages: "—",
  uploaded: document.created_at ? new Date(document.created_at).toLocaleDateString() : "",
  uploadedAt: document.created_at ? new Date(document.created_at).getTime() : 0,
  status: ({ uploaded: "Uploaded", processing: "Processing", ready: "Ready", failed: "Failed" })[String(document.status).toLowerCase()] || String(document.status),
  chunks: 0,
  progress: String(document.status).toLowerCase() === "ready" ? 100 : String(document.status).toLowerCase() === "processing" ? 50 : 0,
  summary: "Document metadata is loaded from your workspace library.",
});

const getDocumentRows = (data) => Array.isArray(data) ? data : data?.documents || data?.data || [];

const DELETED_DOCUMENTS_KEY = "kali_deleted_document_ids";

const getDeletedDocumentIds = () => {
  try {
    return new Set(JSON.parse(localStorage.getItem(DELETED_DOCUMENTS_KEY) || "[]").map(String));
  } catch {
    return new Set();
  }
};

const rememberDeletedDocumentIds = (ids) => {
  const deleted = getDeletedDocumentIds();
  ids.forEach((id) => deleted.add(String(id)));
  localStorage.setItem(DELETED_DOCUMENTS_KEY, JSON.stringify([...deleted]));
};

const getUploadedDocuments = (data) => {
  if (Array.isArray(data)) return data;
  if (data?.documents) return data.documents;
  if (data?.document) return data.document;
  if (data?.data) return getUploadedDocuments(data.data);
  return data;
};

const mergeDocumentRows = (listedRows, currentRows) => {
  const listedIds = new Set(listedRows.map((item) => String(item.id)));
  const pendingRows = currentRows.filter((item) =>
    ["Uploading", "Uploaded", "Processing"].includes(item.status) && !listedIds.has(String(item.id))
  );
  return [...listedRows, ...pendingRows];
};

export default function DocumentsWorkspace({ onAskDocument }) {
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("All");
  const [sort, setSort] = useState("Newest");
  const [menuId, setMenuId] = useState(null);
  const [pendingUpload, setPendingUpload] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const fileInput = useRef(null);
  const selected = [...pendingUpload, ...documents].find((item) => item.id === selectedId);

  useEffect(() => {
    let active = true;
    listDocuments({ page: 1, limit: 100 })
      .then((data) => {
        if (!active) return;
        const deletedIds = getDeletedDocumentIds();
        const rows = getDocumentRows(data).map(normalizeDocument).filter((row) => !deletedIds.has(String(row.id)));
        setDocuments(rows);
        if (rows.length) setSelectedId((current) => current && rows.some((row) => row.id === current) ? current : rows[0].id);
      })
      .catch((requestError) => {
        if (active) setError(requestError.message || "Unable to load documents.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  const visibleDocuments = [...pendingUpload, ...documents]
    .filter((item) => item.name.toLowerCase().includes(query.toLowerCase()))
    .filter((item) => {
      if (status === "All") return true;
      if (status === "Processing") return item.status === "Processing" || item.status === "Uploaded" || item.status === "Uploading";
      return item.status === status;
    })
    .sort((a, b) => {
      if (sort === "Name") {
        const byName = a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true });
        return byName || String(b.id).localeCompare(String(a.id));
      }
      return (b.uploadedAt || 0) - (a.uploadedAt || 0) || String(b.id).localeCompare(String(a.id));
    });

  const addFiles = async (files) => {
    const accepted = Array.from(files).filter((file) => /\.(pdf|doc|docx|txt)$/i.test(file.name));
    if (!accepted.length) return;
    try {
      setError("");
      setUploading(true);
      const optimistic = accepted.map((file, index) => ({
        id: `uploading-${Date.now()}-${index}`,
        name: file.name.replace(/\.[^.]+$/, ""),
        filename: file.name,
        type: (file.name.split(".").pop() || "file").toUpperCase(),
        size: formatBytes(file.size),
        pages: "—",
        uploaded: new Date().toLocaleDateString(),
        uploadedAt: Date.now(),
        status: "Uploading",
        chunks: 0,
        progress: 20,
        summary: "Your document is being uploaded securely.",
      }));
      setPendingUpload((current) => [...optimistic, ...current]);
      const uploaded = await Promise.all(accepted.map((file) => uploadDocument(file.name.replace(/\.[^.]+$/, ""), file)));
      let rows = uploaded.flatMap((response) => {
        const payload = getUploadedDocuments(response);
        return (Array.isArray(payload) ? payload : [payload]).filter(Boolean);
      }).map(normalizeDocument);
      try {
        const data = await listDocuments({ page: 1, limit: 100 });
        const listedRows = getDocumentRows(data).map(normalizeDocument);
        const deletedIds = getDeletedDocumentIds();
        const listedIds = new Set(listedRows.map((item) => String(item.id)));
        rows = [...listedRows.filter((item) => !deletedIds.has(String(item.id))), ...rows.filter((item) => !listedIds.has(String(item.id)))];
      } catch {
        // The upload response is enough to keep the new card visible.
      }
      setDocuments((current) => {
        const uploadedIds = new Set(rows.map((item) => String(item.id)));
        return [...rows.filter((item) => uploadedIds.has(String(item.id))), ...current.filter((item) =>
          !uploadedIds.has(String(item.id)) && !rows.some((uploaded) => uploaded.name === item.name)
        )];
      });
      setPendingUpload([]);
      if (rows.length) setSelectedId(rows[0].id);
    } catch (requestError) {
      setError(requestError.message || "Document upload failed.");
      setPendingUpload([]);
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  useEffect(() => {
    if (!documents.some((document) => document.status === "Uploaded" || document.status === "Processing")) return undefined;
    const timer = window.setInterval(async () => {
      try {
        const data = await listDocuments({ page: 1, limit: 100 });
        const deletedIds = getDeletedDocumentIds();
        setDocuments((current) => mergeDocumentRows(
          getDocumentRows(data).map(normalizeDocument).filter((item) => !deletedIds.has(String(item.id))),
          current.filter((item) => !deletedIds.has(String(item.id)))
        ));
      } catch {
        // Keep the last successful document state while polling.
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [documents]);

  const removeDocument = async (document) => {
    if (!window.confirm(`Delete "${document.name}" from your workspace?`)) return;
    setDeleting(true);
    try {
      await deleteDocument(document.id);
      rememberDeletedDocumentIds([document.id]);
      setDocuments((current) => current.filter((item) => item.id !== document.id));
      if (selectedId === document.id) setSelectedId(null);
      setMenuId(null);
    } catch (requestError) {
      // The API may still have removed the metadata before its storage cleanup.
      try {
        const data = await listDocuments({ page: 1, limit: 100 });
        const deletedIds = getDeletedDocumentIds();
        const refreshed = getDocumentRows(data).map(normalizeDocument).filter((item) => !deletedIds.has(String(item.id)));
        setDocuments(refreshed);
        if (!refreshed.some((item) => item.id === document.id)) {
          if (selectedId === document.id) setSelectedId(null);
          setMenuId(null);
          return;
        }
      } catch {
        // Preserve the original delete error when the library cannot be refreshed.
      }
      setError(requestError.message || "Unable to delete the document.");
    } finally {
      setDeleting(false);
    }
  };

  const removeAllDocuments = async () => {
    if (!window.confirm("Delete all documents from your workspace?")) return;
    setDeleting(true);
    try {
      await deleteAllDocuments();
      rememberDeletedDocumentIds(documents.map((document) => document.id));
      setDocuments([]);
      setPendingUpload([]);
      setSelectedId(null);
      setMenuId(null);
      setError("");
    } catch (requestError) {
      setError(requestError.message || "Unable to delete all documents.");
    } finally {
      setDeleting(false);
    }
  };

  const uploadingCount = documents.filter((item) => item.status === "Uploaded").length + pendingUpload.length;
  const processingCount = documents.filter((item) => item.status === "Processing").length;
  const readyCount = documents.filter((item) => item.status === "Ready").length;
  const processingDocuments = [...pendingUpload, ...documents].filter((item) =>
    item.status === "Uploading" || item.status === "Uploaded" || item.status === "Processing"
  );
  const readyDocuments = documents.filter((item) => item.status === "Ready");

  return (
    <main className={`workspace-page ${uploading || deleting ? "workspace-operation-loading" : ""}`}>
      {(uploading || deleting) && (
        <div className="workspace-operation-overlay" role="status" aria-live="polite">
          <CircularLoader label={uploading ? "Uploading documents" : "Deleting documents"} />
        </div>
      )}
      <div className="workspace-page-heading">
        <div>
          <p>Knowledge workspace / Library</p>
          <h1>Documents</h1>
          <span>Keep your knowledge organized and ready to explore.</span>
        </div>
        <small>Your library</small>
      </div>

      <input ref={fileInput} className="workspace-visually-hidden" type="file" accept=".pdf,.doc,.docx,.txt" multiple onChange={(event) => addFiles(event.target.files)} />
      <div className="workspace-document-controls">
        <label>
          <Search size={18} />
          <input value={query} onChange={(event) => setQuery(event.target.value)} type="search" placeholder="Search by filename or keyword..." />
        </label>
        <select value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Filter by status">
          <option>All</option><option>Ready</option><option>Processing</option>
        </select>
        <select value={sort} onChange={(event) => setSort(event.target.value)} aria-label="Sort documents">
          <option>Newest</option><option>Name</option>
        </select>
        <button type="button" className="workspace-danger-button" disabled={!documents.length || deleting || uploading} onClick={removeAllDocuments}>
          <Trash2 size={15} /> {deleting ? "Deleting..." : "Delete all"}
        </button>
        <button type="button" className="workspace-primary-button" disabled={uploading || deleting} onClick={() => fileInput.current?.click()}>
          {uploading ? <CircularLoader label="Uploading" /> : <Upload size={15} />} Upload document
        </button>
      </div>

      <section className="workspace-document-lifecycle" aria-label="Document processing status">
        <div className={uploadingCount ? "active" : ""}>
          <span>{uploadingCount ? uploadingCount : <Check size={14} />}</span>
          <strong>1. Uploading</strong>
          <small>{uploadingCount ? "Files received" : "Waiting for files"}</small>
        </div>
        <i />
        <div className={processingCount ? "active" : ""}>
          <span>{processingCount ? processingCount : <Check size={14} />}</span>
          <strong>2. Processing</strong>
          <small>{processingCount ? "Indexing content" : "No files processing"}</small>
        </div>
        <i />
        <div className={readyCount ? "active" : ""}>
          <span>{readyCount || 0}</span>
          <strong>3. Ready</strong>
          <small>{readyCount ? "Available to ask" : "Nothing ready yet"}</small>
        </div>
      </section>

      <section className="workspace-document-layout">
        <article className="workspace-panel">
          <div className="workspace-panel-heading">
            <h2>All documents</h2>
            <span>{visibleDocuments.length} documents</span>
          </div>
          <div className="workspace-document-grid">
            {visibleDocuments.map((item) => (
              <article key={item.id} className={`workspace-document-card ${selected?.id === item.id ? "selected" : ""}`}>
                <div className="workspace-document-card-menu">
                  <button type="button" aria-label={`Actions for ${item.name}`} onClick={() => setMenuId(menuId === item.id ? null : item.id)}>
                    <MoreVertical size={17} />
                  </button>
                  {menuId === item.id && (
                    <div className="workspace-document-menu">
                      <button type="button" onClick={() => removeDocument(item)} disabled={deleting || `${item.id}`.startsWith("uploading-")}><Trash2 size={14} /> Delete document</button>
                    </div>
                  )}
                </div>
                <button type="button" className="workspace-document-card-main" onClick={() => setSelectedId(item.id)}>
                  <span className={`workspace-file-icon ${item.type.toLowerCase()}`}><FileText size={24} /></span>
                  <span>
                    <strong>{item.name}</strong>
                    <small>{item.type} · {item.size} · {item.uploaded}</small>
                  </span>
                </button>
                <p>{item.summary}</p>
                <span className="workspace-card-status">
                  <em className={item.status === "Processing" ? "processing" : ""}>{item.status}</em>
                  <small>{item.status === "Preview only" ? "Not indexed" : `${item.chunks} chunks`}</small>
                </span>
                <div className="workspace-card-actions">
                  <button type="button" className="workspace-outline-button" disabled={item.status !== "Ready"} onClick={() => onAskDocument(item)}>Ask about this</button>
                  <button type="button" className="workspace-dark-button" onClick={() => setSelectedId(item.id)}>View details</button>
                </div>
              </article>
            ))}
          </div>
          {!visibleDocuments.length && <p className="workspace-empty">No documents match your search or filter.</p>}
        </article>

        <aside className="workspace-panel workspace-document-details">
          <div className="workspace-details-heading">
            <h2>Document details</h2>
            <button type="button" aria-label="Close document details" onClick={() => setSelectedId(null)}><X size={18} /></button>
          </div>
          {selected ? (
            <div className="workspace-details-content">
              <div className="workspace-detail-file">
                <span className={`workspace-file-icon ${selected.type.toLowerCase()}`}><FileText size={24} /></span>
                <div><strong>{selected.name}</strong><small>{selected.type}</small></div>
              </div>
              <section><h3>Summary</h3><p>{selected.summary}</p></section>
              <section className="workspace-metadata">
                <div><small>File size</small><strong>{selected.size}</strong></div>
                <div><small>Page count</small><strong>{selected.pages}</strong></div>
                <div><small>Uploaded</small><strong>{selected.uploaded}</strong></div>
                <div><small>Status</small><strong>{selected.status}</strong></div>
              </section>
              <section>
                <div className="workspace-progress-heading"><h3>Processing progress</h3><strong>{selected.status === "Preview only" ? "Not processed" : `${selected.progress}%`}</strong></div>
                <div className="workspace-progress-track"><span style={{ width: `${selected.progress}%` }} /></div>
              </section>
              <button className="workspace-primary-button workspace-details-ask" type="button" disabled={selected.status !== "Ready"} onClick={() => onAskDocument(selected)}>Ask about this</button>
            </div>
          ) : <p className="workspace-empty">Select a document to see its details.</p>}
        </aside>
      </section>
      {loading && <CircularLoader overlay label="Loading documents" />}
      {error && <p className="workspace-preview-note dashboard-error">{error}</p>}
    </main>
  );
}
