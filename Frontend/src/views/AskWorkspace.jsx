import { useEffect, useRef, useState } from "react";
import useSWR, { mutate as mutateSWR } from "swr";
import { FileText, Plus, Sparkles } from "lucide-react";
import {
  listWorkspaceDocuments,
  WORKSPACE_DOCUMENTS_CACHE_KEY,
} from "../Actions/DashboardAction.js";
import {
  askChatQuestion,
  createChatSession,
  deleteChatSession,
  getChatMessages,
  listChatSessions,
  WORKSPACE_CHAT_SESSIONS_CACHE_KEY,
} from "../Actions/ChatAction.js";
import { ChatHistoryPanel, ConversationPanel, SourcesPanel } from "../components/dashboard/AskWorkspacePanels.jsx";

const getSessionId = (session) => session.chat_id ?? session.id;
const getDocumentId = (document) => document.id ?? document.document_id ?? document._id;

const getRows = (response, key) => {
  const payload = response?.data ?? response;
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload?.[key])) return payload[key];
  if (Array.isArray(payload?.items)) return payload.items;
  return [];
};

const normalizeChatMessage = (message) => ({
  role: String(message.role ?? message.sender ?? message.message_type ?? "assistant").toLowerCase(),
  text: message.content ?? message.text ?? message.answer ?? message.question ?? "",
  citations: Array.isArray(message.citations)
    ? message.citations
    : Array.isArray(message.sources)
      ? message.sources
      : [],
  createdAt: message.created_at ?? message.timestamp ?? message.createdAt ?? null,
});

const withSessions = (currentData, update) => {
  const sessions = getRows(currentData, "sessions");
  return { ...(currentData && !Array.isArray(currentData) ? currentData : {}), sessions: update(sessions) };
};

export default function AskWorkspace({ initialDocumentId = null, initialChatId = null }) {
  const [activeChat, setActiveChat] = useState(null);
  const [context, setContext] = useState([]);
  const [question, setQuestion] = useState("");
  const [actionError, setActionError] = useState("");
  const [sending, setSending] = useState(false);
  const [pendingMessage, setPendingMessage] = useState(null);
  const [selectedDocumentId, setSelectedDocumentId] = useState("");
  const [historyCollapsed, setHistoryCollapsed] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(true);
  const [activeSourceIndex, setActiveSourceIndex] = useState(0);
  const [sourceCitations, setSourceCitations] = useState(null);
  const messagesEnd = useRef(null);
  const contextBarRef = useRef(null);
  const documentSelectRef = useRef(null);
  const appliedInitialChatId = useRef(null);

  const {
    data: chatData,
    error: chatError,
    mutate: mutateSessions,
  } = useSWR(
    WORKSPACE_CHAT_SESSIONS_CACHE_KEY,
    () => listChatSessions(1, 100),
    { revalidateOnFocus: true },
  );
  const {
    data: documentData,
    error: documentError,
  } = useSWR(
    WORKSPACE_DOCUMENTS_CACHE_KEY,
    () => listWorkspaceDocuments({ page: 1, limit: 100 }),
    {
      refreshInterval: (currentData) => getRows(currentData, "documents").some((document) =>
        ["uploaded", "processing"].includes(String(document.status || "").toLowerCase())
      ) ? 2500 : 0,
    },
  );
  const chats = getRows(chatData, "sessions").map((session) => ({ ...session, id: String(getSessionId(session)) }));
  const documents = getRows(documentData, "documents").map((document) => ({ ...document, id: getDocumentId(document) }));
  const readyDocuments = documents.filter((document) => String(document.status).toLowerCase() === "ready");
  const messagesKey = activeChat ? ["chat-messages", String(activeChat)] : null;
  const {
    data: messageData,
    error: messageError,
  } = useSWR(
    messagesKey,
    ([, sessionId]) => getChatMessages(sessionId),
  );
  const persistedMessages = getRows(messageData, "messages").map(normalizeChatMessage);
  const visiblePendingMessages = pendingMessage && String(pendingMessage.sessionId) === String(activeChat)
    ? [pendingMessage.user, pendingMessage.assistant].filter(Boolean)
    : [];
  const messages = [...persistedMessages, ...visiblePendingMessages];
  const latestCitations = [...messages].reverse().find((message) => message.role === "assistant")?.citations || [];
  const displayedCitations = sourceCitations ?? latestCitations;
  const messageLoadError = messageError?.status === 404
    ? "This conversation could not be found. Start a new chat to continue."
    : messageError?.message;
  const error = actionError || messageLoadError || chatError?.message || documentError?.message || "";

  useEffect(() => {
    messagesEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  useEffect(() => {
    if (!initialDocumentId) return;
    setContext([initialDocumentId]);
  }, [initialDocumentId]);

  useEffect(() => {
    if (!chats.length) return;
    const requestedSession = initialChatId == null
      ? null
      : chats.find((session) => String(getSessionId(session)) === String(initialChatId));
    if (requestedSession && appliedInitialChatId.current !== String(initialChatId)) {
      const sessionId = String(getSessionId(requestedSession));
      appliedInitialChatId.current = sessionId;
      setActiveChat(sessionId);
      if (!initialDocumentId) setContext(Array.isArray(requestedSession.document_ids) ? requestedSession.document_ids : []);
      return;
    }
    if (initialChatId == null) appliedInitialChatId.current = null;
    if (!activeChat) {
      const firstSession = requestedSession || chats[0];
      setActiveChat(String(getSessionId(firstSession)));
      if (!initialDocumentId) setContext(Array.isArray(firstSession.document_ids) ? firstSession.document_ids : []);
    }
  }, [activeChat, chats, initialChatId, initialDocumentId]);

  const updateSessionCache = async (session, sessionId) => {
    await mutateSessions((current) => withSessions(current, (sessions) => [
      { ...session, id: sessionId },
      ...sessions.filter((item) => String(getSessionId(item)) !== String(sessionId)),
    ]), { revalidate: false });
  };

  const sendMessage = async (event, messageOverride) => {
    event?.preventDefault?.();
    const value = (messageOverride ?? question).trim();
    if (!value || sending) return;

    const userMessage = { role: "user", text: value, createdAt: new Date().toISOString() };
    let sessionId = activeChat;

    try {
      setSending(true);
      setActionError("");

      if (!sessionId || sessionId === "undefined" || sessionId === "null") {
        const session = await createChatSession("New conversation", context);
        sessionId = String(getSessionId(session) ?? "");
        if (!sessionId) throw new Error("The chat session could not be created.");
        await updateSessionCache(session, sessionId);
        setActiveChat(sessionId);
        setPendingMessage(null);
      }

      setPendingMessage({ sessionId, user: userMessage, assistant: null });
      setQuestion("");
      let response;
      try {
        response = await askChatQuestion(sessionId, value, context);
      } catch (requestError) {
        if (requestError.status !== 404) throw requestError;
        const session = await createChatSession("New conversation", context);
        sessionId = String(getSessionId(session) ?? "");
        if (!sessionId) throw new Error("The chat session could not be created.");
        await updateSessionCache(session, sessionId);
        setActiveChat(sessionId);
        setPendingMessage({ sessionId, user: userMessage, assistant: null });
        response = await askChatQuestion(sessionId, value, context);
      }

      const payload = response?.data ?? response?.result ?? response;
      const answer = payload?.answer ?? payload?.content ?? payload?.text ?? payload?.message?.content;
      if (!answer) throw new Error("The assistant returned an empty answer.");
      const responseCitations = payload?.citations ?? payload?.sources ?? payload?.message?.citations;
      const citations = Array.isArray(responseCitations) ? responseCitations : [];
      const assistantMessage = { role: "assistant", text: answer, citations, createdAt: new Date().toISOString() };
      setPendingMessage({ sessionId, user: userMessage, assistant: assistantMessage });
      setActiveSourceIndex(0);
      setSourceCitations(null);

      try {
        const savedMessages = await getChatMessages(sessionId);
        await mutateSWR(["chat-messages", String(sessionId)], savedMessages, { revalidate: false });
        setPendingMessage(null);
      } catch {
        // Keep the answer visible if the message history endpoint is temporarily unavailable.
      }
      void mutateSessions().catch(() => {});
    } catch (requestError) {
      setActionError(requestError.message || "Unable to answer your question.");
      setPendingMessage(null);
    } finally {
      setSending(false);
    }
  };

  const newChat = async () => {
    try {
      setActionError("");
      const session = await createChatSession("New conversation", context);
      const sessionId = String(getSessionId(session) ?? "");
      if (!sessionId) throw new Error("The chat session could not be created.");
      await updateSessionCache(session, sessionId);
      setActiveChat(sessionId);
      setPendingMessage(null);
      setSourceCitations(null);
      setActiveSourceIndex(0);
    } catch (requestError) {
      setActionError(requestError.message || "Unable to create a conversation.");
    }
  };

  const removeChat = async (sessionId) => {
    try {
      setActionError("");
      await deleteChatSession(sessionId);
      await mutateSessions((current) => withSessions(current, (sessions) =>
        sessions.filter((chat) => String(getSessionId(chat)) !== String(sessionId))
      ), { revalidate: false });
      if (String(activeChat) === String(sessionId)) {
        setActiveChat(null);
        setPendingMessage(null);
        setSourceCitations(null);
        setActiveSourceIndex(0);
      }
    } catch (requestError) {
      setActionError(requestError.message || "Unable to delete this conversation.");
    }
  };

  const selectChat = (chat) => {
    setPendingMessage(null);
    setSourceCitations(null);
    setActiveSourceIndex(0);
    setActionError("");
    setActiveChat(String(getSessionId(chat)));
    setContext(Array.isArray(chat.document_ids) ? chat.document_ids : []);
  };

  const addDocumentToContext = () => {
    const selectedDocument = readyDocuments.find((document) => String(document.id) === selectedDocumentId);
    if (!selectedDocument) return;
    setContext((current) => current.some((id) => String(id) === String(selectedDocument.id)) ? current : [...current, selectedDocument.id]);
    setSelectedDocumentId("");
  };

  const focusDocumentPicker = () => {
    contextBarRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    documentSelectRef.current?.focus();
  };

  return (
    <main className="workspace-page ask-workspace-page">
      <div className="workspace-page-heading ask-page-heading workspace-action-heading">
        <button className="workspace-primary-button" type="button" onClick={newChat}><Plus size={15} /> New chat</button>
      </div>

      <section className="workspace-context-bar" aria-label="Selected documents in context" ref={contextBarRef}>
        <strong><Sparkles size={15} /> In context</strong>
        <div className="workspace-context-documents">
          {context.length ? context.map((id) => {
            const document = documents.find((item) => String(item.id) === String(id));
            return (
              <span className="workspace-context-item" key={id}>
                <FileText size={13} />
                <span>{document?.title || document?.filename || "Document"}</span>
                <button type="button" aria-label={`Remove ${document?.title || "document"} from context`} onClick={() => setContext((current) => current.filter((item) => String(item) !== String(id)))}>×</button>
              </span>
            );
          }) : <p className="workspace-context-empty">No documents selected. Add a ready document to ask questions.</p>}
        </div>
        <div className="workspace-document-picker">
          <label className="workspace-visually-hidden" htmlFor="ask-context-select">Choose a document to add to context</label>
          <select id="ask-context-select" ref={documentSelectRef} value={selectedDocumentId} onChange={(event) => setSelectedDocumentId(event.target.value)}>
            <option value="">Add a document...</option>
            {readyDocuments.filter((document) => !context.some((id) => String(id) === String(document.id))).map((document) => (
              <option key={document.id} value={String(document.id)}>{document.title || document.filename || "Untitled document"}</option>
            ))}
          </select>
          <button type="button" onClick={addDocumentToContext} disabled={!selectedDocumentId}>
            <Plus size={14} /> Add
          </button>
        </div>
      </section>

      <section className={`workspace-ask-grid ${historyCollapsed ? "history-collapsed" : ""} ${sourcesOpen ? "" : "sources-hidden"}`}>
        <ChatHistoryPanel
          chats={chats}
          activeChat={activeChat}
          collapsed={historyCollapsed}
          onToggleCollapsed={() => setHistoryCollapsed((collapsed) => !collapsed)}
          onNewChat={newChat}
          onSelectChat={selectChat}
          onRemoveChat={removeChat}
        />
        <ConversationPanel
          title={chats.find((chat) => String(getSessionId(chat)) === String(activeChat))?.title || "New conversation"}
          contextCount={context.length}
          messages={messages}
          citations={latestCitations}
          error={error}
          sending={sending}
          question={question}
          setQuestion={setQuestion}
          onSendMessage={sendMessage}
          onClearContext={() => setContext([])}
          sourcesOpen={sourcesOpen}
          onShowSources={() => setSourcesOpen(true)}
          onAddDocuments={focusDocumentPicker}
          onCitationSelect={(index, citationList) => {
            setActiveSourceIndex(index);
            setSourceCitations(citationList);
            setSourcesOpen(true);
          }}
          messagesEndRef={messagesEnd}
        />
        {sourcesOpen && (
          <SourcesPanel
            citations={displayedCitations}
            documents={documents}
            activeSourceIndex={activeSourceIndex}
            onSelectSource={setActiveSourceIndex}
            onClose={() => setSourcesOpen(false)}
          />
        )}
      </section>
    </main>
  );
}
