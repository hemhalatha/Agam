# Agam — Effortless Home Discovery

**Less searching. More finding.**

Agam is a multi-agent home discovery platform designed to simplify house hunting by reducing manual searches, repetitive enquiries and appointment scheduling efforts. It enables users to discover properties based on their budget, location and personal preferences through a unified conversational interface.

Powered by specialized AI agents, Agam coordinates property discovery, contextual interactions and appointment management through web chat, with optional SMS and voice channels.

---

## Overview

Finding a home often involves browsing multiple property platforms, repeatedly applying search filters, comparing listings, contacting property representatives and coordinating site visits.

Agam aims to streamline this fragmented experience by allowing users to describe their requirements naturally and letting specialized agents handle the underlying discovery and coordination workflows.

The platform combines agentic AI, structured property retrieval, real-time communication and human-in-the-loop execution to provide a more convenient home-finding experience.

## Problem Statement

Traditional home discovery platforms require users to:

- Manually browse numerous property listings.
- Repeatedly configure location, budget and configuration filters.
- Compare properties across different platforms.
- Identify outdated or duplicate listings.
- Contact property representatives for additional information.
- Coordinate appointments and site visits manually.

These repetitive activities increase the time and effort involved in finding a suitable home.

Agam addresses these challenges through a unified, context-aware assistance platform, with multi-source discovery and automated listing comparison planned as extensions to its existing capabilities.

## Key Features

### 1. Intelligent Property Discovery

- Search for homes using natural language rather than complex search filters.
- Extract structured requirements such as location, budget, bedrooms and bathrooms.
- Retrieve matching properties using parameterized database queries.
- Refine existing searches through follow-up conversations.
- Maintain property preferences throughout an active session.

### 2. Multi-Agent Orchestration

- Coordinate specialized AI agents through a LangGraph state machine.
- Dynamically identify customer intent and route requests to the appropriate agent.
- Maintain shared conversational state across agent workflows.
- Separate property discovery and appointment management into dedicated execution paths.
- Handle task completion and agent handoffs through conditional routing.

### 3. Automated Appointment Management

- Integrate with Google Calendar for appointment scheduling.
- Retrieve existing appointments and calendar information.
- Check availability and identify scheduling conflicts.
- Create, reschedule and cancel appointments.
- Require explicit user approval before sensitive calendar modifications.

Calendar appointments do not independently establish confirmation from an external property owner or representative.

### 4. Omnichannel Communication

- Responsive web-based chat interface.
- Real-time bidirectional communication through WebSockets.
- Optional SMS communication through Twilio.
- Optional AI-powered voice interactions through Retell AI.
- Shared agent execution logic across communication channels.

### 5. Context-Aware Assistance

- Maintain conversational history across browser sessions.
- Retain structured property search preferences.
- Support follow-up queries without requiring users to repeat their requirements.
- Maintain separate conversation threads.
- Update search criteria dynamically as user preferences evolve.

### 6. Saved Conversation History

- Browse and reopen previous conversations from the history panel.
- Continue a saved conversation with its transcript and search preferences.
- Delete a conversation and its stored messages.
- Keep each account's history private through Firebase-authenticated, user-scoped APIs.

### 7. Live Property Discovery

- Search the web for candidate listings using the user's request and preferences.
- Extract property facts from each source page and keep the source URL attached to that same result.
- Show concise result bullets and listing cards for location, BHK, floor, building age, price, contact, area, parking, balcony, terrace, facing, bathrooms and furnishing.
- Mark details missing from a source instead of filling them in.
- Keep extracted details with saved homes and conversation history.
- Clearly tell users that availability and listing details require verification.

---

## System Architecture

Agam uses a hierarchical multi-agent architecture in which a central supervisor coordinates specialized agents and deterministic processing components.

### Existing Architecture

```mermaid
flowchart TD
    U[Customer]

    U --> W[Web Chat]
    U -. Optional .-> S[SMS]
    U -. Optional .-> V[Voice Call]

    W --> B[FastAPI Backend]
    S --> B
    V --> B

    B --> M[Supervisor Agent]

    M --> |Property Search| C[Search Criteria Agent]
    M --> |Appointment Request| A[Appointment Agent]
    M --> |General Enquiry| R[Customer Response]

    C --> Q[Parameterized SQL Query]
    Q --> D[(SQLite Property Database)]
    D --> M

    A --> T{Tool Classification}

    T --> |Read-only Operation| G[Google Calendar API]
    T --> |Sensitive Operation| H[Human Approval]

    H --> |Approved| G
    H --> |Rejected| A

    G --> A
    A --> R

    M --> R
    R --> U
```

### Proposed Live Discovery Architecture

```mermaid
flowchart TD
    U[Customer Request] --> S[Supervisor Agent]
    S --> C[Search Criteria Agent]

    C --> K{Fresh Cached Results?}

    K --> |Yes| R[Retrieve Cached Listings]
    K --> |No| D[Live Discovery Agent]

    D --> P1[Search APIs]
    D --> P2[Authorized Property APIs]
    D --> P3[Permitted Web Extraction]

    P1 --> E[Listing Extraction]
    P2 --> E
    P3 --> E

    E --> V[Schema Validation]
    V --> X[Duplicate Detection]
    X --> N[Property Ranking]

    N --> DB[(Property Database)]
    DB --> CACHE[(Search Cache)]

    R --> O[Consolidated Property Results]
    N --> O

    O --> U2[Customer Selection]
    U2 --> A[Appointment Agent]
    A --> H[Human Approval]
    H --> G[Calendar Integration]
```

---

## Multi-Agent Architecture

### Supervisor Agent

The Supervisor Agent acts as the primary interaction layer responsible for understanding customer requests and coordinating specialized workflows.

Responsibilities:

- Intent recognition.
- Customer interaction.
- Dynamic agent routing.
- Task delegation.
- Follow-up question generation.
- Response synthesis.
- Workflow coordination.

### Search Criteria Agent

The Search Criteria Agent translates unstructured natural language requests into structured property search parameters.

Supported parameters in the current implementation include:

- City.
- State.
- Minimum number of bedrooms.
- Minimum number of bathrooms.
- Minimum price.
- Maximum price.

The agent also uses previous search criteria to interpret follow-up requests and maintain contextual continuity.

### Appointment Agent

The Appointment Agent manages scheduling workflows through Google Calendar integration.

Responsibilities:

- Calendar availability checking.
- Existing appointment retrieval.
- Scheduling conflict detection.
- Appointment creation.
- Appointment modification.
- Appointment cancellation.
- Human approval before sensitive operations.

### Live Discovery Agent

The initial live discovery implementation searches the web through Tavily. Results are candidate listings for users to verify at their source.

Responsibilities:

- Generate search queries from structured customer requirements.
- Discover relevant property listings.
- Return a bounded set of listing URLs and source excerpts.
- Handle missing credentials, provider errors and empty results.
- Record data retrieval timestamps.

### Listing Validation and Ranking — Planned

A combination of deterministic processing and selective LLM-based extraction will consolidate retrieved listings into useful search results.

Responsibilities:

- Normalize listing information.
- Validate data against structured schemas.
- Identify duplicate listings.
- Detect inconsistent property information.
- Filter listings based on mandatory customer requirements.
- Rank properties based on preference matching.
- Track listing freshness and source attribution.

---

## Application Workflow

### Step 1 — Customer Interaction

The customer communicates with Agam through web chat, or through SMS and voice when those optional channels are configured.

Example:

> Find me a 2BHK apartment in Chennai under ₹25,000 per month.

### Step 2 — Intent Recognition

The Supervisor Agent identifies the request as a property discovery task and delegates it to the Search Criteria Agent.

### Step 3 — Requirement Extraction

The Search Criteria Agent converts the request into structured parameters.

```json
{
  "city": "Chennai",
  "min_bedroom": 2,
  "max_price": 25000,
  "listing_type": "rent",
  "price_period": "monthly",
  "currency": "INR"
}
```

The example represents the proposed Indian housing search schema. Rental classification, monthly pricing and currency support require extensions to the original database schema.

### Step 4 — Property Retrieval

The existing implementation queries a structured SQLite property database.

The proposed live discovery implementation will instead:

1. Check for recently cached matching listings.
2. Search accessible external property sources when necessary.
3. Extract available property information.
4. Normalize and validate the retrieved records.
5. Remove duplicates.
6. Rank matching listings.
7. Return consolidated results with original source links.

### Step 5 — Search Refinement

Users can modify their requirements naturally.

Example:

> Increase my budget to ₹30,000 and show me apartments with at least two bathrooms.

The Search Criteria Agent updates the relevant parameters while retaining compatible existing preferences.

### Step 6 — Appointment Scheduling

Once the customer selects a property, the Appointment Agent assists with scheduling a viewing.

The agent:

- Retrieves the required appointment information.
- Checks connected calendar availability.
- Requests user confirmation.
- Creates the calendar appointment after approval.

External property representative confirmation must be obtained separately unless an authorized booking integration is available.

### Step 7 — Contextual Continuity

Agam maintains conversation history and search preferences throughout the active session, enabling continuous interaction without repeatedly collecting the same information.

---

## Live Property Discovery — Proposed Implementation

Agam's planned discovery layer will combine web search, authorized APIs and structured extraction to retrieve updated property information.

### Multi-Source Search

Potential Indian housing data sources include:

- Housing.com
- Magicbricks
- 99acres
- NoBroker
- Independent property developer websites
- Authorized property listing APIs

Integration with these platforms is subject to API availability, licensing agreements, website terms and access permissions.

### Search and Extraction Pipeline

```text
Customer Requirements
        ↓
Structured Search Criteria
        ↓
Parallel Multi-Source Discovery
        ↓
Property Information Extraction
        ↓
Schema Validation
        ↓
Data Normalization
        ↓
Duplicate Detection
        ↓
Preference-Based Ranking
        ↓
Consolidated Search Results
```

### Standardized Property Schema

```json
{
  "listing_id": "unique-listing-id",
  "title": "2BHK Apartment",
  "property_type": "apartment",
  "listing_type": "rent",
  "city": "Chennai",
  "locality": "Velachery",
  "state": "Tamil Nadu",
  "bedrooms": 2,
  "bathrooms": 2,
  "price": 25000,
  "currency": "INR",
  "price_period": "monthly",
  "area_sqft": 1100,
  "amenities": [
    "Parking",
    "Lift"
  ],
  "source": "Property listing provider",
  "source_url": "https://example.com/listing",
  "availability_status": "unconfirmed",
  "last_checked_at": null
}
```

This is an illustrative schema for the proposed discovery layer, not an actual retrieved listing.

### Duplicate Detection

The same property may appear across multiple listing platforms.

Agam will identify potential duplicates using combinations of:

- Normalized addresses.
- Geographic coordinates when available.
- Property configuration.
- Listing descriptions.
- Price similarity.
- Source identifiers.
- Image similarity where permitted.

Potential duplicates will be grouped while preserving their original source references.

### Property Ranking

Properties will be ranked using a configurable preference-matching strategy.

Potential ranking factors include:

- Budget compatibility.
- Location relevance.
- Bedroom and bathroom requirements.
- Preferred amenities.
- Data completeness.
- Listing freshness.
- Proximity to requested landmarks.

Mandatory constraints will be applied before preference-based ranking.

### Intelligent Caching

A hybrid retrieval architecture will reduce redundant web searches and improve response efficiency.

- PostgreSQL stores normalized property records.
- Redis caches recent search results.
- Configurable expiration policies control cache freshness.
- Stale records trigger refresh operations.
- Individual listings can be rechecked before scheduling.

Listing freshness indicates when information was retrieved, not guaranteed property availability.

---

## Technology Stack

### Implemented Stack

| Category | Technologies |
|---|---|
| Programming Languages | Python, TypeScript |
| Agent Orchestration | LangGraph |
| AI Framework | LangChain |
| Language Model | Groq Cloud (`openai/gpt-oss-120b`) |
| Backend | FastAPI, Uvicorn |
| Frontend | React, TypeScript, Vite |
| UI Styling | Tailwind CSS, Framer Motion |
| Database | SQLite |
| Database Toolkit | SQLAlchemy |
| Data Processing | Pandas |
| Data Validation | Pydantic |
| Real-Time Communication | WebSockets |
| Optional Voice Communication | Retell AI |
| Optional SMS Communication | Twilio |
| Calendar Integration | Google Calendar API |
| Authorization | Google OAuth 2.0 |
| Agent Observability | LangSmith |

### Planned Extensions

| Category | Technologies |
|---|---|
| Web Search | Tavily |
| Structured Web Extraction | Firecrawl, BeautifulSoup |
| Browser Automation | Playwright |
| Concurrent Processing | AsyncIO, HTTPX |
| Production Database | PostgreSQL |
| Caching | Redis |
| Geospatial Processing | PostGIS, OpenStreetMap |
| Testing | Pytest, FastAPI TestClient |
| Containerization | Docker, Docker Compose |

---

## Project Structure

The current application is organized into separate frontend and backend modules.

```text
Agam/
├── backend/
│   ├── app-retell/
│   │   ├── adapters.py
│   │   ├── custom_types.py
│   │   ├── message_handler.py
│   │   ├── mock_llm_client.py
│   │   ├── server.py
│   │   └── voice_llm_client.py
│   ├── data/
│   ├── src/
│   │   ├── graph.py
│   │   ├── graph_nodes/
│   │   │   ├── main_agent.py
│   │   │   ├── search_criteria_agent.py
│   │   │   └── appointment_agent.py
│   │   └── util/
│   │       ├── appointment_tools.py
│   │       ├── create_node.py
│   │       ├── g_cal_functions.py
│   │       ├── general_tools.py
│   │       ├── prompts.py
│   │       └── state.py
│   ├── graph.png
│   ├── main.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   └── chatbot-widget.tsx
│   │   ├── assets/
│   │   ├── lib/
│   │   ├── App.tsx
│   │   └── main.tsx
│   ├── package.json
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   └── vite.config.ts
├── .gitignore
├── LICENSE
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.10 or newer.
- Node.js 18 or newer.
- npm.
- A Groq API key.
- A Tavily API key for live property search.
- Google Cloud project with Google Calendar API enabled.
- ngrok or an equivalent HTTPS tunnel for local webhook testing.

SMS and voice calling are optional. Configure their provider credentials only if you want to use those channels.

### 1. Clone the Repository

Clone your Agam repository and navigate into its root directory.

Clone your repository:

```bash
git clone <repository-url> Agam
cd Agam
```

### 2. Backend Setup

Navigate to the backend directory:

```bash
cd backend
```

Create a virtual environment:

```bash
python -m venv .venv
```

Activate the environment on Linux or macOS:

```bash
source .venv/bin/activate
```

For Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### 3. Environment Configuration

Create a `.env` file inside the backend directory.

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
GROQ_TIMEOUT_SECONDS=30
# Optional Gemini failover (requires its own active API key/quota)
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.8-flash
GEMINI_TIMEOUT_SECONDS=30
LLM_FALLBACK_ENABLED=true
LLM_FALLBACK_COOLDOWN_SECONDS=300
TAVILY_API_KEY=your_tavily_api_key
# Nearby searches use Nominatim by default. These settings are optional.
GEOCODING_ENABLED=true
GEOCODING_BASE_URL=https://nominatim.openstreetmap.org/search
GEOCODING_USER_AGENT=AgamPropertySearch/1.0
PROPERTY_SEARCH_NEAR_RADIUS_KM=5

LANGCHAIN_API_KEY=your_langsmith_api_key
LANGCHAIN_TRACING_V2=true
LANGCHAIN_PROJECT=Agam

```

Gemini is an optional fallback for Groq rate limits, spend-limit exhaustion, and transient provider/network failures. If `GEMINI_API_KEY` is unset or `LLM_FALLBACK_ENABLED=false`, the app uses Groq only. Gemini needs its own active API key and quota. If Google rejects the key, the backend disables Gemini fallback for the running process and logs a configuration error; update `GEMINI_API_KEY` with a valid Gemini API key and restart the backend. After a key is rejected, requests try Groq again instead of repeatedly calling Gemini.

Nearby property searches use locality-level geocoding. The default radius is 5 km and can be changed with `PROPERTY_SEARCH_NEAR_RADIUS_KM`. The geocoder endpoint and identifying `GEOCODING_USER_AGENT` are configurable so a compatible provider can replace Nominatim without a code change. Calls send locality, city, and state only; they do not send a user's message or contact details. The backend uses a PostgreSQL advisory lock to serialize requests across workers and avoid exceeding one Nominatim request per second. If PostgreSQL is unavailable, geocoding is unavailable and nearby candidates remain unverified. The in-process result cache reduces repeat requests. Displayed map-derived distances must include OpenStreetMap attribution: [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Follow the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/) when operating the public endpoint; set `GEOCODING_ENABLED=false` or configure another compatible endpoint if your deployment cannot meet its policy.

Configure Google OAuth credentials separately according to the calendar authentication implementation.

#### Browser account sign-in

Complete these steps before using browser sign-in or chat:

1. In the Firebase Console, create or select a project. Under **Authentication → Sign-in method**, enable **Email/Password** and **Google**. Under **Authentication → Settings → Authorized domains**, add `localhost` for local development and the hostname of each deployed frontend.
2. Under **Project settings → General → Your apps**, register a web app and copy its Firebase web configuration. From the repository root, copy `frontend/.env.example` to `frontend/.env.local`, then fill in the values:

   ```powershell
   Copy-Item frontend/.env.example frontend/.env.local
   ```

   Map the web app's `apiKey`, `authDomain`, `projectId`, and `appId` to `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, and `VITE_FIREBASE_APP_ID`. These are browser configuration values, not service-account credentials. Restrict the web API key to the APIs the app uses; never put a service-account key in the frontend.
3. In `backend/.env`, set the same Firebase project ID and the exact frontend origin:

   ```env
   FIREBASE_PROJECT_ID=your-project-id
   AGAM_ALLOWED_ORIGINS=http://localhost:5173
   ```

The backend uses Firebase Admin Application Default Credentials to verify ID tokens. For local Windows development, use a Firebase Admin service-account key:

1. In the Firebase Console, open **Project settings → Service accounts** and generate a private key for the Firebase Admin SDK service account.
2. Store the downloaded JSON file outside the repository, in a location only your Windows account can access. Do not put it in `frontend/`, `backend/`, or any folder that will be committed or uploaded.
3. Add its absolute path to `backend/.env`, using forward slashes in the Windows path. Keep `FIREBASE_PROJECT_ID` set to the same project ID used by the frontend:

   ```env
   FIREBASE_PROJECT_ID=your-project-id
   GOOGLE_APPLICATION_CREDENTIALS="C:/Users/YourName/.config/agam/firebase-admin.json"
   AGAM_ALLOWED_ORIGINS=http://localhost:5173
   ```

Restart the backend after changing `backend/.env`. Never send or commit the JSON key; if it is exposed, revoke it in Google Cloud and generate a replacement. In production, use the hosting platform's workload identity or managed credentials instead of a downloaded key. Set `AGAM_ALLOWED_ORIGINS` to a comma-separated list of exact frontend origins for deployment; when unset, the backend permits only the two local Vite origins.

Google Cloud user credentials from a plain `gcloud auth application-default login` are not sufficient for Firebase Authentication. Firebase's local ADC workflow requires a separately configured Desktop OAuth client ID; the service-account setup above avoids that extra step.

The following variables are reserved for future integrations:

```env
FIRECRAWL_API_KEY=your_firecrawl_api_key
REDIS_URL=redis://localhost:6379/0
```

#### PostgreSQL wishlist and conversation storage

The wishlist API and saved chat history require a running PostgreSQL server and a database created for Agam. For a local setup:

1. Install PostgreSQL and make sure its service is running.
2. Open PowerShell and connect as the PostgreSQL administrator (the default local administrator is often `postgres`):

   ```powershell
   psql -U postgres -h localhost -d postgres
   ```

3. At the `psql` prompt, create a dedicated login and database. Replace the example password with a unique local password:

   ```sql
   CREATE USER agam_app WITH PASSWORD 'replace-with-a-local-password';
   CREATE DATABASE agam OWNER agam_app;
   ```

   Exit `psql` with `\q`.
4. Add the database URL to `backend/.env` (create this file if it does not exist):

   ```env
   DATABASE_URL=postgresql+psycopg://agam_app:replace-with-a-local-password@localhost:5432/agam
   ```

   If the password contains URL-reserved characters such as `@`, `:`, `/`, or `#`, percent-encode them in the URL. Keep the real database password and URL out of source control; `.env` files are ignored by Git.
5. From the `backend` directory, install the backend dependencies and apply the schema migration:

   ```powershell
   python -m pip install -r requirements.txt
   python -m alembic upgrade head
   ```

Confirm the migration with `python -m alembic current`. Run `python -m alembic upgrade head` again after pulling schema updates. Start the backend and frontend as described below; signing in then enables both saved homes and persistent chat history. Without `DATABASE_URL` and a reachable, migrated database, history and wishlist requests are unavailable. For cloud deployment, put the URL in the hosting platform's secret settings and run migrations as a deployment step.

Never commit API keys, OAuth tokens or other sensitive credentials to version control.

### Optional SMS and Voice Setup

To install the communication provider SDKs, run:

```bash
pip install -r requirements-communications.txt
```

Configure only the channel you want to enable:

```env
# Optional voice calling through Retell
RETELL_API_KEY=your_retell_api_key

# Optional SMS through Twilio
TWILIO_ACCOUNT_SID=your_twilio_account_sid
TWILIO_AUTH_TOKEN=your_twilio_auth_token
```

The SMS endpoint requires both Twilio credentials. Voice webhook and WebSocket endpoints require `RETELL_API_KEY`. Without the relevant configuration, those endpoints report that the channel is unavailable while web chat remains available.

### 4. Start the Backend

From the backend directory:

```bash
python -m uvicorn app-retell.server:app --reload --reload-dir app-retell --reload-dir src
```

The backend will typically be available at:

```text
http://127.0.0.1:8000
```

### 5. Start the Frontend

Open a separate terminal and navigate to the frontend directory:

```bash
cd frontend
npm install
npm run dev
```

The frontend development server will typically be available at:

```text
http://localhost:5173
```

For a deployed frontend, set `VITE_BACKEND_WS_URL` to the backend's secure `wss://` URL before building.

### 6. Run the CLI

The application also supports terminal-based interaction.

From the backend directory:

```bash
python main.py
```

Choose between predefined queries and interactive customer requests.

### 7. Configure External Integrations

Configure the following services as required:

- Google Calendar OAuth credentials and calendar permissions.
- Optional Twilio SMS webhooks.
- Optional Retell AI custom LLM WebSocket endpoint.
- Public HTTPS endpoint for receiving external webhooks.

The existing frontend WebSocket URL is hardcoded to localhost and should be updated when deploying the backend remotely.

---

## API and Communication Endpoints

| Endpoint | Protocol | Purpose |
|---|---|---|
| `/` | HTTP GET | Backend root endpoint |
| `/ws/{website_id}/{thread_id}` | WebSocket | Real-time website chat |
| `/api/v1/conversations` | HTTP GET | List the signed-in user's conversations |
| `/api/v1/conversations/{conversation_id}` | HTTP GET | Load a conversation transcript |
| `/api/v1/conversations/{conversation_id}` | HTTP DELETE | Delete a conversation and its messages |
| `/api/v1/wishlist/items` | HTTP GET/POST | List or save homes for the signed-in user |
| `/api/v1/wishlist/items/{item_id}` | HTTP DELETE | Remove a saved home |
| `/sms` | HTTP POST | Incoming Twilio SMS messages; disabled without Twilio credentials |
| `/retell-webhook` | HTTP POST | Retell AI webhook events; disabled without a Retell key |
| `/retell-llm-websocket/{call_id}` | WebSocket | Voice agent communication; disabled without a Retell key |

---

## Human-in-the-Loop Execution

Agam separates calendar operations into read-only and sensitive actions.

### Read-Only Operations

- Retrieve existing appointments.
- Retrieve calendar information.
- Check calendar availability.
- Retrieve free/busy information.

### Sensitive Operations

- Create appointments.
- Modify appointments.
- Delete appointments.

Sensitive actions trigger a LangGraph execution interruption, allowing the user to explicitly approve or reject the proposed operation before execution.

```mermaid
flowchart TD
    A[Agent Requests Calendar Modification]
    A --> B[Pause Execution]
    B --> C[Request User Approval]
    C --> D{Approved?}
    D --> |Yes| E[Execute Calendar Operation]
    D --> |No| F[Reject Operation]
    E --> G[Return Execution Result]
    F --> H[Continue Conversation]
```

This approach provides greater control over external actions and helps prevent unintended calendar modifications.

---

## Security and Reliability

### Existing Mechanisms

- Parameterized SQL queries.
- Structured LLM output validation.
- Session-specific conversation identifiers.
- Human approval for sensitive calendar operations.
- Google OAuth-based calendar authorization.
- Retell webhook signature verification.
- Environment-based API credential configuration.

### Planned Hardening

- Persistent user authentication and authorization.
- Secure session management.
- Webhook signature validation across external integrations.
- API rate limiting.
- Restricted CORS configuration.
- Persistent conversation checkpointing.
- Encrypted credential storage.
- External request timeouts and retry policies.
- Source-level access controls.
- Prompt injection protection for retrieved web content.
- Comprehensive error handling and automated testing.

Retrieved website content will be treated as untrusted data and will not be permitted to override agent instructions or authorize external actions.

---

## Use Cases

### Home Buyers

Discover properties within a specified budget, refine housing preferences and coordinate property viewings.

### Tenants

Find rental homes based on location, monthly budget and configuration once rental-specific listing support is introduced.

### Working Professionals

Reduce repetitive search activities and manage property-related interactions through a unified interface.

### Property Agencies

Automate initial customer enquiries, collect structured requirements and assist with appointment scheduling.

### Relocating Individuals

Explore properties in unfamiliar locations and refine searches through contextual interactions.

---

## Key Differentiators

### Customer-Centric Discovery

Users describe what they need instead of repeatedly configuring complex search filters.

### Specialized Agent Workflows

Dedicated agents independently handle requirement extraction, customer interaction and appointment management.

### Unified Communication

The same underlying agent workflow supports multiple customer interaction channels.

### Controlled Automation

Sensitive calendar operations require explicit confirmation rather than unrestricted autonomous execution.

### Extensible Data Architecture

The proposed discovery layer replaces dependence on a static dataset with authorized multi-source retrieval, normalized property records and freshness-aware caching.

---

## Performance and Evaluation

Agam's performance will be evaluated using measurable technical and customer-centric metrics.

| Metric | Measurement |
|---|---|
| Search Relevance | Percentage of results satisfying customer requirements |
| Requirement Extraction Accuracy | Correct extraction of structured search parameters |
| Task Completion Rate | Successfully completed customer workflows |
| Response Latency | Time from customer request to useful response |
| Search Coverage | Number of accessible sources and unique listings retrieved |
| Duplicate Detection Precision | Correctness of identified duplicate listings |
| Listing Freshness | Time elapsed since listing retrieval or revalidation |
| Appointment Success Rate | Successful approved calendar operations |
| Customer Interaction Effort | Number of interactions required to complete a task |
| Inference Cost | Average LLM and external API cost per completed task |
| Agent Routing Accuracy | Correct selection of specialized agent workflows |

No numerical performance improvements are claimed until these metrics have been benchmarked.

---

## Development Roadmap

### Phase 1 — Core Agentic Assistance

- [x] LangGraph-based agent orchestration
- [x] Supervisor Agent
- [x] Search Criteria Agent
- [x] Appointment Agent
- [x] Structured property retrieval
- [x] Persistent, user-scoped chat history
- [x] WebSocket-based chat interface
- [x] Google Calendar integration
- [x] Human-in-the-loop calendar execution
- [x] Twilio SMS integration code
- [x] Retell AI voice integration code

### Phase 2 — Live Property Discovery

- [ ] Indian housing data schema
- [ ] Rental and purchase classification
- [ ] INR and monthly pricing support
- [x] Tavily web search integration
- [ ] Authorized property source connectors
- [ ] Parallel multi-source discovery
- [ ] Structured listing extraction
- [ ] Source attribution
- [ ] Listing freshness tracking

### Phase 3 — Property Intelligence

- [ ] Duplicate listing detection
- [ ] Preference-based property ranking
- [x] PostgreSQL migrations for wishlist and chat history
- [ ] Redis caching
- [ ] Geospatial property search
- [ ] Landmark proximity analysis
- [ ] Personalized search refinement

### Phase 4 — Production Readiness

- [ ] Persistent conversation memory
- [ ] User authentication
- [ ] Automated integration testing
- [ ] API rate limiting
- [ ] Secure webhook validation
- [ ] Docker containerization
- [ ] Deployment automation
- [ ] Performance benchmarking
- [ ] Multilingual communication

---

## Current Limitations

- Search results are web candidates and can be stale, duplicated or incomplete.
- Agam does not independently verify listing availability, price accuracy or eligibility.
- LangGraph checkpoints are process-local; saved conversations and search preferences are stored in PostgreSQL and reloaded for continuation after a restart.
- Outbound appointment confirmation SMS functionality is currently a placeholder.
- Property search returns web-search candidates and does not independently verify availability or listing accuracy.
- Listing ranking, deduplication, and direct integrations with property platforms remain planned enhancements.
- Calendar scheduling does not guarantee confirmation from property representatives.
- External service availability depends on valid credentials, configuration and provider access.
- Automated external data retrieval must comply with applicable source permissions and licensing requirements.

---

## Contributing

Contributions are welcome in areas including:

- Multi-agent orchestration.
- Property data integrations.
- Structured information extraction.
- Search optimization.
- Frontend development.
- Voice and messaging integrations.
- Security and reliability.
- Documentation and testing.

To contribute:

1. Fork the repository.
2. Create a feature branch.
3. Implement your changes.
4. Add relevant tests and documentation.
5. Submit a pull request describing the changes.

---

## Acknowledgements

Agam builds upon the open-source implementation provided by:

- [LangGraph](https://github.com/langchain-ai/langgraph) — stateful agent orchestration.
- [LangChain](https://github.com/langchain-ai/langchain) — LLM application development.
- [FastAPI](https://github.com/fastapi/fastapi) — backend API framework.
- [React](https://github.com/facebook/react) — frontend development.
- [Retell AI](https://www.retellai.com/) — voice communication.
- [Twilio](https://www.twilio.com/) — messaging infrastructure.

## License

This project is derived from an implementation licensed under the GNU General Public License v3.0 (GPL-3.0).

Redistribution and modification must comply with the applicable GPL-3.0 requirements, including preservation of copyright notices and licensing information.

See the LICENSE file for details.

---

## Agam — அகம்

The name Agam originates from Tamil, associated with home, inner space and belonging.

Agam aims to make finding a place to call home simpler, more accessible and less time-consuming.

**Less searching. More finding.**
