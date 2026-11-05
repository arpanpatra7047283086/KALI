import { apiRequest } from "./api.js";

export const WORKSPACE_CHAT_SESSIONS_CACHE_KEY = "workspace-chat-sessions";

export const listChatSessions = (page = 1, limit = 20) => {
  const query = new URLSearchParams({ page: String(page), limit: String(limit) });
  return apiRequest(`/api/chat/sessions?${query.toString()}`);
};

export const createChatSession = async (title = "New conversation", documentIds = []) => {
  const response = await apiRequest("/api/chat/sessions", {
    method: "POST",
    body: { title, document_ids: documentIds },
  });
  return response?.session ?? response?.data?.session ?? response?.data ?? response;
};

export const getChatMessages = (sessionId) =>
  apiRequest(`/api/chat/sessions/${encodeURIComponent(sessionId)}/messages`);

export const askChatQuestion = (sessionId, question, documentIds = []) =>
  apiRequest(`/api/chat/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: "POST",
    body: { question, document_ids: documentIds },
  });

export const deleteChatSession = (sessionId) =>
  apiRequest(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
