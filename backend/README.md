# KALI AI Backend

## Backend Progress

### Initial Backend Foundation & Document Management

Implemented and tested.

### Backend Foundation

- FastAPI
- MongoDB
- Configuration management
- Logging
- Global exception handling
- Pydantic schemas
- Dependency injection

### Authentication

- User registration
- User login
- JWT access tokens
- JWT refresh tokens
- Password hashing
- Current-user authentication
- Protected API routes
- Account active/inactive validation
- Google Apps Script email service
- Gmail-based email delivery through Google Apps Script
- OTP generation and hashing
- OTP repository
- OTP TTL index
- OTP configuration settings
- Unverified/inactive user creation
- Email verification
- Resend verification OTP
- 60-second OTP resend cooldown
- Previous OTP invalidation
- 5-attempt OTP verification limit
- OTP-specific exceptions
- Timezone-aware MongoDB datetime handling
- Registration rollback on OTP email delivery failure
- Forgot-password flow
- Password-reset OTP verification
- Short-lived password-reset tokens
- Hashed password-reset token storage
- One-time password-reset token consumption
- Previous reset-token invalidation
- Password-reset token TTL cleanup
- Password-reset token hash uniqueness
- Generic forgot-password responses

### Document Management

- Document upload (`.txt`, `.docx`, `.pdf`)
- Text-readable PDF support for the current phase
- Upload validation
- Supported PDF, Word, and TXT formats
- File-size validation
- Filename validation
- MongoDB document metadata storage
- MongoDB GridFS file storage
- Document listing
- Pagination
- Status filtering
- Ownership-aware document retrieval
- Raw file streaming
- Document title update
- Document deletion
- GridFS file cleanup on document deletion
- Document search by metadata (title, filename)

### RAG / GenAI Pipeline

Implemented and tested locally.

The backend now includes a Retrieval-Augmented Generation (RAG) pipeline for answering questions using uploaded documents.

#### RAG Pipeline

- Document ingestion integrated with the document management flow
- Text extraction from supported documents
- Token-aware document chunking
- Configurable chunk size and overlap
- Gemini embeddings using `gemini-embedding-001`
- 768-dimensional document embeddings
- Pinecone vector storage
- Batched Pinecone vector upserts for memory-safe ingestion
- Hybrid retrieval
- Configurable retrieval top-k
- Hugging Face reranking
- Configurable reranker model and timeout
- Retrieved-context construction
- Gemini-based answer generation
- Citation generation from retrieved document chunks
- Page-aware citations
- Answerability detection
- Confidence scoring
- Conversational chat memory
- Multi-turn chat sessions
- Document-aware chat sessions

#### RAG Components

The RAG implementation is organized into dedicated backend modules:

- `backend/rag/chunking.py` — document chunking
- `backend/rag/gemini.py` — Gemini embeddings and generation
- `backend/rag/pinecone_client.py` — Pinecone index and vector operations
- `backend/rag/retrieval.py` — vector retrieval
- `backend/rag/hybrid_search.py` — hybrid retrieval
- `backend/rag/reranking.py` — retrieved-result reranking
- `backend/rag/prompt_context.py` — prompt and context construction
- `backend/rag/citations.py` — citation generation
- `backend/rag/memory.py` — conversational memory
- `backend/rag/rag.py` — RAG pipeline orchestration

#### Chat Components

- `backend/api/chat.py` — chat API endpoints
- `backend/services/chat_service.py` — chat business logic
- `backend/repositories/chat_repository.py` — chat persistence
- `backend/schemas/ragschemas.py` — RAG/chat request and response schemas

## Verified API Flow

### Authentication

- `POST /api/auth/register`
- `POST /api/auth/verify-email`
- `POST /api/auth/resend-verification-otp`
- `POST /api/auth/login`
- `POST /api/auth/refresh`
- `POST /api/auth/forgot-password`
- `POST /api/auth/verify-reset-otp`
- `POST /api/auth/reset-password`
- `POST /api/auth/request-delete-account-otp`
- `DELETE /api/auth/delete-account`

### User

- `GET /api/me`

### Documents

- `POST /api/documents`
- `GET /api/documents`
- `GET /api/documents/{id}`
- `GET /api/documents/{id}/raw`
- `PATCH /api/documents/{id}`
- `DELETE /api/documents/{id}`
- `DELETE /api/documents`

### RAG / Chat

- `POST /api/chat/sessions`
- `GET /api/chat/sessions`
- `GET /api/chat/sessions/{session_id}`
- `DELETE /api/chat/sessions/{session_id}`
- `GET /api/chat/sessions/{session_id}/messages`
- `POST /api/chat/sessions/{session_id}/messages`

### System

- `GET /api/health/`

## RAG Verification

The RAG pipeline has been tested locally using Postman.

Verified flows include:

- Authenticated document upload
- Background document ingestion
- Gemini embedding generation
- Pinecone vector upsert
- Document readiness/status verification
- RAG question answering
- Retrieved-document citations
- Multiple questions against the same document
- Conversational chat sessions
- Chat message persistence
- Chat history retrieval
- Chat session retrieval
- Chat session listing
- Chat session deletion
- Unanswerable question handling
- Authentication protection for chat endpoints
- Backend stability during document ingestion and RAG queries

### Example RAG Validation

Test document contained:

```text
KALI AI RAG TEST DOCUMENT

Project Name: KALI AI

RAG Test Code: KALI-RAG-2026-TEST

The project uses Pinecone as its vector database.

The document ingestion pipeline creates chunks from uploaded documents.

The RAG system retrieves relevant chunks before generating an answer.

Special test fact:
The fictional project manager is named Arjun Mehta.