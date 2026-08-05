# System Architecture Specification - RootGuard Enterprise

## 1. High-Level Architecture

```text
[ Client Browser ] ----(HTTPS / WSS)----> [ Nginx Reverse Proxy / API Gateway ]
                                                 |
                        +------------------------+------------------------+
                        |                                                 |
             (Static / SSR Assets)                                (REST API Requests)
                        v                                                 v
           [ Next.js 15 Frontend ]                           [ FastAPI Backend (Python 3.12) ]
                                                                          |
                                                      +-------------------+-------------------+
                                                      |                                       |
                                                      v                                       v
                                          [ PostgreSQL 16 DB ]                     [ Async Engine / Workers ]
```

---

## 2. Component Blueprint

### Frontend Layer (`frontend/`)
- Framework: Next.js 15 (React 19 App Router)
- Design System: Tailwind CSS & Shadcn UI
- Responsibilities: Client rendering, state hydration, dashboard visualizations.

### Backend Layer (`backend/`)
- Framework: FastAPI (Python 3.12)
- ORM: SQLAlchemy 2.0 (Async Engine)
- Validation: Pydantic v2
- Responsibilities: API endpoint routing, authentication verification, domain service orchestration.

### Data Layer (`deployment/`)
- Relational Database: PostgreSQL 16
- Migration Engine: Alembic
- Cache / Queue (Future): Redis / Celery or ARQ

### Edge & Security (`deployment/nginx/`)
- Reverse Proxy: Nginx
- SSL Termination & Rate Limiting
