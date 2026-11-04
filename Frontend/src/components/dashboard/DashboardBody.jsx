import { useEffect, useState } from "react";
import { ArrowRight, FileText, MessageSquareText, Upload } from "lucide-react";
import { listDocuments } from "../../Actions/DashboardAction.js";
import { listChatSessions } from "../../Actions/ChatAction.js";

const formatDate = (value) => {
  if (!value) return "";
  return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric" }).format(new Date(value));
};

const statusLabel = (status) => ({
  uploaded: "Uploaded",
  processing: "Processing",
  ready: "Ready",
  failed: "Failed",
}[status] || status || "Unknown");

const greeting = () => {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
};

export default function DashboardBody({ onNavigate, userName = "there", onSignOut }) {
  const [documents, setDocuments] = useState([]);
  const [chats, setChats] = useState([]);
  const [documentTotal, setDocumentTotal] = useState(0);
  const [chatTotal, setChatTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    Promise.all([listDocuments({ page: 1, limit: 100 }), listChatSessions(1, 100)])
      .then(([documentData, chatData]) => {
        if (!active) return;
        const documentRows = documentData?.documents || [];
        const chatRows = chatData?.sessions || [];
        setDocuments(documentRows);
        setChats(chatRows);
        setDocumentTotal(documentData?.total ?? documentRows.length);
        setChatTotal(chatData?.total ?? chatRows.length);
      })
      .catch((requestError) => {
        if (active) setError(requestError.message || "Unable to load workspace data.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => { active = false; };
  }, []);

  const readyCount = documents.filter((document) => document.status === "ready").length;
  const processingCount = documents.filter((document) => document.status === "processing").length;
  const recentDocuments = [...documents].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 4);
  const recentChats = [...chats].sort((a, b) => new Date(b.updated_at) - new Date(a.updated_at)).slice(0, 5);

  return (
    <main className="dashboard-main">
      <div className="dashboard-page-heading">
        <div>
          <p>Workspace overview</p>
          <h1>{greeting()}, {userName}</h1>
          <span>Here&apos;s what&apos;s happening across your knowledge workspace.</span>
        </div>
        <time dateTime={new Date().toISOString().slice(0, 10)}>
          {new Intl.DateTimeFormat(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(new Date())}
        </time>
      </div>

      <section className="dashboard-stats" aria-label="Workspace statistics">
        <article>
          <div className="dashboard-stat-top"><span>Total documents</span><FileText size={18} /></div>
          <strong>{documentTotal}</strong>
          <p>Documents in your library</p>
        </article>
        <article>
          <div className="dashboard-stat-top"><span>Ready to query</span><MessageSquareText size={18} /></div>
          <strong>{readyCount}</strong>
          <p>{processingCount ? `${processingCount} document${processingCount === 1 ? "" : "s"} being processed` : "Documents ready to query"}</p>
        </article>
        <article>
          <div className="dashboard-stat-top"><span>Conversations</span><MessageSquareText size={18} /></div>
          <strong>{chatTotal}</strong>
          <p>Saved workspace conversations</p>
        </article>
      </section>

      {error && <p className="dashboard-empty-state dashboard-error">{error}</p>}

      <section className="dashboard-content-grid">
        <article className="dashboard-panel dashboard-conversations">
          <div className="dashboard-panel-heading">
            <div><h2>Recent conversations</h2><p>Questions explored with your documents</p></div>
            <button type="button" onClick={() => onNavigate("Ask উপলব্ধি")}>View all <ArrowRight size={13} /></button>
          </div>
          <div>
            {loading && <p className="dashboard-empty-state">Loading workspace activity...</p>}
            {!loading && recentChats.map((chat) => (
              <button className="dashboard-conversation-row" type="button" key={chat.chat_id} onClick={() => onNavigate("Ask উপলব্ধি")}>
                <span className="dashboard-row-icon"><MessageSquareText size={17} /></span>
                <span><strong>{chat.title || "Untitled conversation"}</strong><small>Updated {formatDate(chat.updated_at)}</small></span>
                <ArrowRight size={16} />
              </button>
            ))}
            {!loading && !recentChats.length && !error && <p className="dashboard-empty-state">No conversations yet.</p>}
          </div>
        </article>

        <aside className="dashboard-panel dashboard-document-panel">
          <div className="dashboard-panel-heading">
            <div><h2>Recent documents</h2><p>Recently added to your library</p></div>
            <button type="button" onClick={() => onNavigate("Documents")}>View all <ArrowRight size={13} /></button>
          </div>
          <div>
            {recentDocuments.map((document) => (
              <button className="dashboard-document-row" type="button" key={document.id} onClick={() => onNavigate("Documents")}>
                <span className="dashboard-file-icon"><FileText size={18} /></span>
                <span><strong>{document.title || document.filename}</strong><small>{document.filename} · {formatDate(document.created_at)}</small></span>
                <em className={document.status === "processing" ? "processing" : ""}>{statusLabel(document.status)}</em>
              </button>
            ))}
            {!loading && !recentDocuments.length && !error && <p className="dashboard-empty-state">No documents yet.</p>}
          </div>
          <button className="dashboard-upload-button" type="button" onClick={() => onNavigate("Documents")}>
            <Upload size={16} /> Upload document
          </button>
        </aside>
      </section>

      {onSignOut && <button className="dashboard-mobile-signout" type="button" onClick={onSignOut}>Sign out</button>}
    </main>
  );
}
