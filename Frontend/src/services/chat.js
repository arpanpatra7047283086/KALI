// Streams a reply from the Upolabdhi assistant (api/chat.js).
export async function streamChat(messages, { onToken, signal }) {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages: messages.map(({ role, content }) => ({ role, content })) }),
    signal,
  });

  if (!response.ok || !response.body) {
    throw new Error("The assistant is unavailable right now. Please try again in a moment.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let full = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    full += decoder.decode(value, { stream: true });
    onToken(full);
  }
  return full;
}
