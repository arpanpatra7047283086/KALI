import { useEffect, useRef, useState } from "react";
import { FileText, Plus, Sparkles } from "lucide-react";
import { listDocuments } from "../Actions/DashboardAction.js";
import { askChatQuestion, createChatSession, deleteChatSession, getChatMessages, listChatSessions } from "../Actions/ChatAction.js";
import { ChatHistoryPanel, ConversationPanel, SourcesPanel } from "../components/dashboard/AskWorkspacePanels.jsx";

const normalizeChatMessage = (message) => ({
  role: message.role,
  text: message.content ?? message.text ?? message.answer ?? "",
  citations: Array.isArray(message.citations) ? message.citations : [],
  createdAt: message.created_at ?? message.timestamp ?? message.createdAt ?? null,
});

const getDocumentId = (document) => document.id ?? document.document_id ?? document._id;

export default function AskWorkspace({ initialDocumentId = null }) {
  const [chats, setChats] = useState([]);
  const [activeChat, setActiveChat] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [context, setContext] = useState([]);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [selectedDocumentId, setSelectedDocumentId] = useState("");
  const [historyCollapsed, setHistoryCollapsed] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(true);
  const [activeSourceIndex, setActiveSourceIndex] = useState(0);
  const [sourceCitations, setSourceCitations] = useState(null);
  const messagesEnd = useRef(null);
  const contextBarRef = useRef(null);
  const documentSelectRef = useRef(null);

  const latestCitations = [...messages].reverse().find((message) => message.role === "assistant")?.citations || [];
  const displayedCitations = sourceCitations ?? latestCitations;
  const readyDocuments = documents.filter((document) => String(document.status).toLowerCase() === "ready");

  useEffect(() => {
    messagesEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  useEffect(() => {
    Promise.all([listChatSessions(1, 100), listDocuments({ page: 1, limit: 100 })])
      .then(([chatData, documentData]) => {
        const sessions = chatData.sessions || chatData.data || [];
        const docs = documentData.documents || documentData.data || [];
        const normalizedDocuments = docs.map((document) => ({ ...document, id: getDocumentId(document) }));
        setChats(sessions.map((session) => ({ ...session, id: session.chat_id || session.id })));
        setDocuments(normalizedDocuments);
        if (initialDocumentId) setContext([initialDocumentId]);
        else if (sessions.length) {
          setActiveChat(sessions[0].chat_id || sessions[0].id);
          setContext(sessions[0].document_ids || []);
        }
      })
      .catch((requestError) => setError(requestError.message || "Unable to load workspace chats."));
  }, [initialDocumentId]);

  useEffect(() => {
    if (!activeChat) return;
    let active = true;
    getChatMessages(activeChat)
      .then((data) => {
        if (active) setMessages((data.messages || []).map(normalizeChatMessage));
      })
      .catch((requestError) => {
        if (requestError.status === 404) {
          setChats((current) => current.filter((chat) => (chat.chat_id || chat.id) !== activeChat));
          setActiveChat(null);
          setMessages([]);
          setError("");
          return;
        }
        setError(requestError.message || "Unable to load messages.");
      });
    return () => { active = false; };
  }, [activeChat]);

  const sendMessage = async (event, messageOverride) => {
    event?.preventDefault?.();
    const value = (messageOverride ?? question).trim();
    if (!value) return;
    if (sending) return;

    try {
      setSending(true);
      setError("");

      let sessionId = activeChat;
      if (!sessionId || sessionId === "undefined" || sessionId === "null") {
        const session = await createChatSession("New conversation", context);
        sessionId = session.chat_id || session.id;
        if (!sessionId) throw new Error("The chat session could not be created.");
        setChats((current) => [{ ...session, id: sessionId }, ...current]);
        setActiveChat(sessionId);
        setMessages([]);
      }

      setMessages((current) => [...current, { role: "user", text: value, createdAt: new Date().toISOString() }]);
      setQuestion("");
      let response;
      try {
        response = await askChatQuestion(sessionId, value, context);
      } catch (requestError) {
        if (requestError.status !== 404) throw requestError;
        const session = await createChatSession("New conversation", context);
        sessionId = session.chat_id || session.id;
        setChats((current) => [{ ...session, id: sessionId }, ...current.filter((chat) => chat.id !== activeChat)]);
        setActiveChat(sessionId);
        response = await askChatQuestion(sessionId, value, context);
      }
      const answer = response.answer ?? response.content ?? response.text ?? response.data?.answer;
      if (!answer) throw new Error("The assistant returned an empty answer.");
      const responseCitations = response.citations ?? response.data?.citations;
      const citations = Array.isArray(responseCitations) ? responseCitations : [];
      setMessages((current) => [...current, { role: "assistant", text: answer, citations, createdAt: new Date().toISOString() }]);
      setActiveSourceIndex(0);
      setSourceCitations(null);
      try {
        const savedMessages = await getChatMessages(sessionId);
        setMessages((savedMessages.messages || savedMessages.data || []).map(normalizeChatMessage));
      } catch (messageError) {
        if (messageError.status !== 404) throw messageError;
      }
    } catch (requestError) {
      setError(requestError.message || "Unable to answer your question.");
      setMessages((current) => current.filter((message, index) => index !== current.length - 1 || message.role !== "user"));
    } finally {
      setSending(false);
    }
  };

  const newChat = async () => {
    try {
      setError("");
      const session = await createChatSession("New conversation", context);
      const sessionId = session.chat_id || session.id;
      if (!sessionId) throw new Error("The chat session could not be created.");
      setChats((current) => [{ ...session, id: sessionId }, ...current]);
      setActiveChat(sessionId);
      setMessages([]);
      setSourceCitations(null);
      setActiveSourceIndex(0);
    } catch (requestError) {
      setError(requestError.message || "Unable to create a conversation.");
    }
  };

  const removeChat = async (sessionId) => {
    try {
      await deleteChatSession(sessionId);
      setChats((current) => current.filter((chat) => String(chat.chat_id || chat.id) !== String(sessionId)));
      if (String(activeChat) === String(sessionId)) {
        setActiveChat(null);
        setMessages([]);
        setSourceCitations(null);
        setActiveSourceIndex(0);
      }
    } catch (requestError) {
      setError(requestError.message || "Unable to delete this conversation.");
    }
  };

  const selectChat = (chat) => {
    setMessages([]);
    setSourceCitations(null);
    setActiveSourceIndex(0);
    setError("");
    setActiveChat(chat.chat_id || chat.id);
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
      <div className="workspace-page-heading ask-page-heading">
        <div>
          <p>Grounded answers / Workspace assistant</p>
          <h1>Ask উপলব্ধি</h1>
          <span>Ask questions across your selected documents and inspect the sources behind each answer.</span>
        </div>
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
          title={chats.find((chat) => String(chat.chat_id || chat.id) === String(activeChat))?.title || "New conversation"}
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
