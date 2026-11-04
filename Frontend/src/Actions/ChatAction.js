import { apiRequest } from "./api.js";

export const listChatSessions = (page = 1, limit = 20) =>
  apiRequest(`/api/chat/sessions?page=${page}&limit=${limit}`);

export const createChatSession = (title = "New conversation", documentIds = []) =>
  apiRequest("/api/chat/sessions", {
    method: "POST",
    body: { title, document_ids: documentIds },
  });

export const getChatMessages = (sessionId) =>
  apiRequest(`/api/chat/sessions/${encodeURIComponent(sessionId)}/messages`);

export const askChatQuestion = (sessionId, question, documentIds = []) =>
  apiRequest(`/api/chat/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: "POST",
    body: { question, document_ids: documentIds },
  });

export const deleteChatSession = (sessionId) =>
  apiRequest(`/api/chat/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE" });
