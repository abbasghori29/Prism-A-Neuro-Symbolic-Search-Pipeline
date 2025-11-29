# Prism - A Neuro-Symbolic Search Pipeline

<div align="center">

![Prism Logo](https://img.shields.io/badge/Prism-Neuro--Symbolic%20Search-blue?style=for-the-badge)

**Universal AI-powered search that combines semantic understanding with logical constraints**

[Features](#features) • [Quick Start](#quick-start) • [Architecture](#architecture) • [Examples](#examples)

</div>

---

## What is Prism?

Prism is a production-ready **Neuro-Symbolic Search Pipeline** that solves a critical limitation of traditional search systems: **the inability to combine semantic similarity with logical constraints**.

### The Problem

Traditional semantic search has a critical flaw: it can't understand logical constraints.

**Example query:** *"Pakistani poets who lived in countries other than Pakistan, born after 1900"*

**Pure semantic search would return:**
- Poets from 1900 or even before (because "1900" appears in the text)
- Doesn't understand "after" as a logical operator
- Can't filter by exact metadata values
- Results based only on text similarity

**Prism gives you:**
- Extracts logical filters: `{nationality: "Pakistani", birth_year: {$gt: 1900}}`
- Uses semantic search for: "poets who lived in countries other than Pakistan"
- Combines both → Only returns poets born **AFTER** 1900 who match the semantic query
- Precise, accurate results that respect both meaning AND logic

## Features

### Neuro-Symbolic Search
- **Semantic Understanding**: Finds conceptually similar content using vector embeddings
- **Logical Filtering**: Applies exact constraints (dates, categories, metadata)
- **Hybrid Approach**: Combines both for precise, accurate results

### Multi-Tenant Architecture
- Each user can create isolated projects with their own schemas
- Isolated Pinecone namespaces for data security
- Project-based access control

### Dynamic Schema Builder
- Define custom metadata fields for **any domain**
- No code changes needed - fully dynamic
- Support for: strings, integers, floats, booleans, lists, dates
- AI automatically adapts extraction logic based on your schema

### AI-Powered Metadata Extraction
- LLM (Groq) automatically extracts structured metadata from documents
- Context-aware extraction based on domain description
- Handles PDF, TXT, CSV, DOCX, MD files
- Automatic text chunking for optimal search

### Universal Domain Support
Works with any domain:
- **Medical**: Patient records, symptoms, diagnoses
- **E-commerce**: Products, prices, categories
- **Legal**: Cases, jurisdictions, dates
- **Research**: Papers, authors, citations
- **Literary**: Poets, themes, movements
- **And more...**

### Search Modes
- **Neuro-Symbolic**: AI filters + semantic search (default)
- **Naive**: Pure semantic search (no filters)
- **Compare Mode**: Side-by-side comparison of both approaches

## Tech Stack

- **Backend**: FastAPI (Python 3.10+)
- **Database**: PostgreSQL 14+ (Async SQLAlchemy)
- **Vector Store**: Pinecone (Serverless)
- **AI/LLM**: 
  - LangChain for orchestration
  - Groq for fast LLM inference
  - HuggingFace Embeddings (`all-MiniLM-L6-v2`)
- **Frontend**: Jinja2 Templates + Tailwind CSS
- **Authentication**: JWT tokens with bcrypt password hashing

## Quick Start

### Prerequisites

- Python 3.10+
- PostgreSQL 14+
- Pinecone account ([free tier available](https://www.pinecone.io/))
- Groq API key ([free tier available](https://console.groq.com/))

### 1. Clone the Repository

```bash
git clone <your-repo-url>
cd "NLP Heavy Project"
```

### 2. Database Setup

Create a PostgreSQL database:

```sql
CREATE DATABASE "NSS";
```

### 3. Environment Configuration

Create a `.env` file in the `app/` directory:

```env
# PostgreSQL Database
DB_HOST=localhost
DB_PORT=5432
DB_NAME=NSS
DB_USER=postgres
DB_PASSWORD=your_password

# Pinecone Vector Database
PINECONE_API_KEY=your-pinecone-api-key
PINECONE_ENVIRONMENT=us-east-1
PINECONE_INDEX_NAME=nss-universal-index

# Groq LLM
GROQ_API_KEY=your-groq-api-key
GROQ_MODEL=llama-3.1-8b-instant

# Application Settings
APP_HOST=0.0.0.0
APP_PORT=8080
DEBUG=True

# Security
SECRET_KEY=your-super-secret-key-minimum-32-characters-long
```

### 4. Install Dependencies

```bash
cd app
pip install -r requirements.txt
```

### 5. Initialize Database

The database tables will be created automatically on first run.

### 6. Run the Application

```bash
# From the app directory
python main.py
```

Or using uvicorn directly:

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8080
```

### 7. Access the Application

Open [http://localhost:8080](http://localhost:8080) in your browser.

## Usage Workflow

### Step 1: Create Account & Project

1. Register a new account
2. Create a project (e.g., "Poets", "Medical Records", "Product Catalog")
3. AI will auto-generate a domain context description (you can edit it)

### Step 2: Define Schema

Add metadata fields that match your domain. For example, for a **Poets** project:

| Field Name | Type | Description |
|------------|------|-------------|
| `nationality` | string | Legal citizenship or country of origin |
| `birth_year` | integer | 4-digit year of birth |
| `genre` | string | Primary literary genre (poet, novelist, etc.) |
| `cities` | list[string] | Major cities they lived in |
| `countries_associated` | list[string] | Countries connected through birth/residence/work |
| `literary_movement` | list[string] | Literary movements or periods |
| `themes` | list[string] | Key themes in their work |
| `writing_topics` | list[string] | Specific subjects they wrote about |

### Step 3: Upload Documents

- Upload files: **PDF, TXT, CSV, DOCX, MD**
- Or paste raw text directly
- AI automatically extracts metadata based on your schema
- Documents are chunked and embedded into Pinecone

### Step 4: Search

Use natural language queries with logical constraints:

**Example queries:**
- `"Pakistani poets born after 1900"`
- `"Poets in London who wrote about love"`
- `"British authors NOT in London, born before 1950"`
- `"Novelists who wrote about revolution or identity"`

**What happens:**
1. LLM analyzes your query
2. Extracts logical filters: `{nationality: "Pakistani", birth_year: {$gt: 1900}}`
3. Extracts semantic query: "poets"
4. Executes hybrid search combining both
5. Returns precise results

## Architecture

```
┌─────────────────┐
│   User Browser  │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│   FastAPI App   │
│  (Jinja2 UI)    │
└────────┬────────┘
         │
    ┌────┴────┐
    │         │
    ▼         ▼
┌─────────┐ ┌──────────┐
│PostgreSQL│ │ Pinecone │
│(Metadata)│ │ (Vectors)│
└─────────┘ └──────────┘
    │
    ▼
┌──────────┐
│   Groq   │
│   LLM    │
└──────────┘
```

### Project Structure

```
app/
├── core/
│   ├── config.py          # Settings & environment variables
│   ├── database.py        # Async SQLAlchemy setup
│   └── security.py        # JWT authentication & password hashing
├── models/
│   ├── user.py            # User model
│   ├── project.py         # Project model (multi-tenant)
│   ├── schema_definition.py # Dynamic schema fields
│   └── document.py        # Uploaded documents metadata
├── routers/
│   ├── auth.py            # Login/Register/Logout
│   ├── projects.py        # Project & schema management
│   └── search.py          # Neuro-symbolic search endpoints
├── services/
│   ├── dynamic_logic.py   # LLM-based extraction & query routing
│   ├── vector_service.py  # Pinecone operations (embed, upsert, search)
│   └── file_processor.py  # File handling & text chunking
├── templates/             # Jinja2 HTML templates
│   ├── base.html
│   ├── auth/
│   ├── projects/
│   └── search/
├── static/                # Static assets (CSS, JS)
├── requirements.txt
└── main.py               # FastAPI application entry point
```

## Examples

### Example 1: Medical Records

**Schema:**
- `symptom` (list[string])
- `severity` (string)
- `patient_age` (integer)
- `diagnosis` (string)

**Query:** `"Patients with fever NOT allergic to penicillin and age > 30"`

**Filter Generated:**
```json
{
  "symptom": {"$in": ["fever"]},
  "allergies": {"$nin": ["penicillin"]},
  "patient_age": {"$gt": 30}
}
```

### Example 2: Product Catalog

**Schema:**
- `category` (string)
- `price` (float)
- `brand` (string)
- `tags` (list[string])

**Query:** `"Laptops under $1000 with good reviews"`

**Filter Generated:**
```json
{
  "category": {"$in": ["laptop"]},
  "price": {"$lt": 1000}
}
```

**Semantic Query:** "good reviews"

### Example 3: Literary Collection (Poets)

**Query:** `"Pakistani poets who lived in countries other than Pakistan, born after 1900"`

**Filter Generated:**
```json
{
  "nationality": "Pakistani",
  "birth_year": {"$gt": 1900},
  "genre": {"$in": ["poet"]}
}
```

**Semantic Query:** "poets who lived in countries other than Pakistan"

**Result:** Only poets born **after** 1900 (not before), matching the semantic query.

## API Endpoints

### Authentication
- `GET /auth/login` - Login page
- `POST /auth/login` - Process login
- `GET /auth/register` - Registration page
- `POST /auth/register` - Process registration
- `GET /auth/logout` - Logout

### Projects
- `GET /projects` - List user's projects
- `GET /projects/create` - Create project page
- `POST /projects/create` - Create new project
- `GET /projects/{id}` - Project detail
- `GET /projects/{id}/schema` - Schema builder
- `POST /projects/{id}/schema/add` - Add schema field
- `POST /projects/{id}/schema/delete/{field_id}` - Delete schema field
- `POST /projects/{id}/schema/reindex` - Re-index documents with updated schema
- `GET /projects/{id}/upload` - Upload page
- `POST /projects/{id}/upload` - Upload file
- `POST /projects/{id}/upload/text` - Upload raw text

### Search
- `GET /search/{project_id}` - Search interface
- `POST /search/{project_id}` - Execute search
- `GET /search/{project_id}/api` - JSON API for search
- `GET /search/{project_id}/compare` - Compare search modes
- `POST /search/{project_id}/compare` - Compare search modes (POST)
- `GET /search/{project_id}/debug` - Debug metadata (see stored data)

## Security Features

- JWT-based authentication
- Bcrypt password hashing
- Multi-tenant isolation (project namespaces)
- Session management
- CSRF protection ready

## UI Features

- Modern, responsive design with Tailwind CSS
- Dark theme optimized
- Loading animations for long operations
- Real-time progress indicators
- Debug tools for metadata inspection
- Side-by-side search mode comparison

## Key Concepts

### Neuro-Symbolic Search

**Neuro** = Neural networks (semantic similarity via embeddings)
**Symbolic** = Logical rules (exact filters, constraints)

Combining both gives you:
- **Semantic**: "Find similar meaning"
- **Symbolic**: "Filter by exact rules"
- **Result**: Precise, contextually relevant results

### Dynamic Schema

Unlike traditional systems with fixed schemas, Prism allows you to:
1. Define any metadata fields
2. AI automatically adapts extraction logic
3. No code changes needed
4. Works for any domain

### Multi-Tenancy

Each user's projects are completely isolated:
- Separate Pinecone namespaces
- Isolated database records
- No data leakage between users

## Troubleshooting

### No search results?

1. Check if documents are uploaded: Go to project detail page
2. Verify schema fields match your query
3. Use debug endpoint: `/search/{project_id}/debug` to see stored metadata
4. Check console logs for filter generation

### Filter not working?

1. Ensure schema fields are marked as "Filterable"
2. Check field types match (e.g., `birth_year` should be `integer`, not `string`)
3. For list fields with "other than" queries, the system uses semantic search (Pinecone limitation)

### Re-indexing needed?

If you add new schema fields after uploading documents:
1. Go to Schema Builder
2. Click "Re-index All Documents"
3. System will re-process all documents with updated schema

## License

MIT License

## Acknowledgments

- FastAPI for the excellent async framework
- Pinecone for vector database infrastructure
- Groq for fast LLM inference
- LangChain for LLM orchestration
- HuggingFace for embeddings

## Contact

For questions, issues, or contributions, please open an issue on GitHub.

---

<div align="center">

**Built with FastAPI, Pinecone, and Groq**

[Star this repo](https://github.com) • [Documentation](#) • [Report Bug](#)

</div>

