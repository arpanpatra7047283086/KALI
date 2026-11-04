import { useEffect, useRef, useState } from "react";
import { Bot, FileText, Plus, Send, Sparkles, Trash2 } from "lucide-react";
import { listDocuments } from "../Actions/DashboardAction.js";
import { askChatQuestion, createChatSession, deleteChatSession, getChatMessages, listChatSessions } from "../Actions/ChatAction.js";
import { CircularLoader } from "../components/Loader.jsx";

export default function AskWorkspace({ initialDocumentId = null }) {
  const [chats, setChats] = useState([]);
  const [activeChat, setActiveChat] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [context, setContext] = useState([]);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [documentPickerOpen, setDocumentPickerOpen] = useState(false);
  const messagesEnd = useRef(null);

  const latestCitations = [...messages].reverse().find((message) => message.role === "assistant")?.citations || [];

  useEffect(() => {
    messagesEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  useEffect(() => {
    Promise.all([listChatSessions(1, 100), listDocuments({ page: 1, limit: 100 })])
      .then(([chatData, documentData]) => {
        const sessions = chatData.sessions || chatData.data || [];
        const docs = documentData.documents || documentData.data || [];
        setChats(sessions.map((session) => ({ ...session, id: session.chat_id || session.id })));
        setDocuments(docs);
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
        if (active) setMessages((data.messages || []).map((message) => ({
          role: message.role,
          text: message.content ?? message.text ?? message.answer ?? "",
          citations: message.citations || [],
        })));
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

  const sendMessage = async (event) => {
    event?.preventDefault?.();
    const value = question.trim();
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

      setMessages((current) => [...current, { role: "user", text: value }]);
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
      setMessages((current) => [...current, { role: "assistant", text: answer, citations: response.citations || [] }]);
      try {
        const savedMessages = await getChatMessages(sessionId);
        setMessages((savedMessages.messages || savedMessages.data || []).map((message) => ({
          role: message.role,
          text: message.content ?? message.text ?? message.answer ?? "",
          citations: message.citations || [],
        })));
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
      const session = await createChatSession("New conversation", context);
      setChats((current) => [{ ...session, id: session.chat_id }, ...current]);
      setActiveChat(session.chat_id);
      setMessages([]);
    } catch (requestError) {
      setError(requestError.message || "Unable to create a conversation.");
    }
  };

  const removeChat = async (sessionId) => {
    await deleteChatSession(sessionId);
    setChats((current) => current.filter((chat) => chat.chat_id !== sessionId));
    if (activeChat === sessionId) setActiveChat(null);
  };

  return (
    <main className="workspace-page ask-workspace-page">
      <div className="workspace-page-heading ask-page-heading">
        <div>
          <p>Grounded answers / Workspace assistant</p>
          <h1>Ask উপলব্ধি</h1>
          <span>Ask questions across your documents and inspect the sources behind each answer.</span>
        </div>
        <button className="workspace-primary-button" type="button" onClick={newChat}><Plus size={15} /> New chat</button>
      </div>

      <section className="workspace-context-bar">
        <strong><Sparkles size={15} /> In context</strong>
        <div>
          {context.map((id) => (
            <span key={id}><FileText size={13} /> {documents.find((document) => document.id === id)?.title || "Document"}<button type="button" onClick={() => setContext((current) => current.filter((item) => item !== id))}>×</button></span>
          ))}
        </div>
        <div className="workspace-document-picker">
          <button type="button" className="workspace-picker-trigger" onClick={() => setDocumentPickerOpen((open) => !open)}><Plus size={14} /> Add Ready document</button>
          {documentPickerOpen && (
            <div className="workspace-picker-menu">
              {documents.filter((document) => document.status === "ready").map((document) => (
                <label key={document.id}>
                  <input type="checkbox" checked={context.includes(document.id)} onChange={() => setContext((current) => current.includes(document.id) ? current.filter((id) => id !== document.id) : [...current, document.id])} />
                  <FileText size={14} />
                  <span>{document.title || document.filename}</span>
                </label>
              ))}
              {!documents.some((document) => document.status === "ready") && <p>No Ready documents yet.</p>}
            </div>
          )}
        </div>
      </section>

      <section className="workspace-ask-grid">
        <aside className="workspace-panel workspace-chat-history">
          <div className="workspace-history-heading"><h2>Chat History</h2><button type="button" onClick={newChat} aria-label="New chat"><Plus size={17} /></button></div>
          <div className="workspace-history-list">
            {!chats.length && <p className="workspace-empty">No conversations yet.</p>}
            {chats.map((chat) => (
                    <article key={chat.id} className={activeChat === chat.id ? "active" : ""}>
                      <button type="button" onClick={() => { setActiveChat(chat.id); setContext(chat.document_ids || []); }}>
                        <strong>{chat.title || "Untitled conversation"}</strong>
                        <span>{new Date(chat.updated_at).toLocaleDateString()}</span>
                      </button>
                      <button type="button" aria-label={`Delete ${chat.title}`} onClick={() => removeChat(chat.id)}><Trash2 size={13} /></button>
                    </article>
                  ))}
          </div>
        </aside>

        <section className="workspace-panel workspace-chat-panel">
          <div className="workspace-chat-heading">
            <div><strong>{chats.find((chat) => chat.id === activeChat)?.title || "New conversation"}</strong><span>Answers reference the documents selected above</span></div>
          </div>
          {error && <p className="workspace-chat-error" role="alert">{error}</p>}
          <div className="workspace-chat-messages">
            {!messages.length && (
              <div className="workspace-ask-empty"><span><Bot size={20} /></span><div><strong>Welcome to Ask উপলব্ধি</strong><p>Select documents and ask a question about their contents.</p></div></div>
            )}
            {messages.map((message, index) => (
              <div key={`${message.role}-${index}`} className={`workspace-message ${message.role}`}>
                {message.role === "assistant" && <span className="workspace-message-mark"><Bot size={17} /></span>}
                <div>
                  {message.role === "assistant" && <strong>উপলব্ধি</strong>}
                  <p>{message.text}</p>
                </div>
              </div>
            ))}
            {sending && (
              <div className="workspace-message assistant workspace-thinking">
                <span className="workspace-message-mark"><Bot size={17} /></span>
                <div><strong>উপলব্ধি</strong><span><i /><i /><i /></span></div>
              </div>
            )}
            <div ref={messagesEnd} />
          </div>
          <div className="workspace-ask-prompts">
            {["Give me a 30-second overview", "Create a study plan", "Explain step by step"].map((prompt) => (
              <button type="button" key={prompt} onClick={() => setQuestion(prompt)}>{prompt}</button>
            ))}
          </div>
          <form className="workspace-composer" onSubmit={sendMessage}>
            <textarea rows="2" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask anything about your documents..." onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                sendMessage(event);
              }
            }} />
            <button type="submit" aria-label={sending ? "Sending message" : "Send message"} disabled={!question.trim() || sending}>
              {sending ? <CircularLoader label="Sending" /> : <Send size={18} />}
            </button>
          </form>
        </section>

        <aside className="workspace-panel workspace-sources-panel">
          <div className="workspace-sources-heading"><h2>Sources</h2><span>{latestCitations.length} citations</span></div>
          {latestCitations.length ? (
            <div className="workspace-source-list">
              {latestCitations.map((citation, index) => {
                const document = documents.find((item) => String(item.id) === String(citation.document_id));
                const name = document?.title || document?.filename || `Document ${index + 1}`;
                const extension = name.split(".").pop()?.toUpperCase() || "DOC";
                return (
                  <article key={citation.chunk_id || `${citation.document_id}-${index}`}>
                    <span>{extension}</span>
                    <div><strong>{name}</strong><small>{citation.page ? `Page ${citation.page}` : `Chunk ${citation.chunk_id || index + 1}`}</small></div>
                    <p>{citation.text}</p>
                  </article>
                );
              })}
            </div>
          ) : <p className="workspace-empty">Sources cited by the current answer will appear here.</p>}
        </aside>
      </section>
    </main>
  );
}
