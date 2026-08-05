# RootGuard Enterprise - Backend Microservice

This directory contains the Python FastAPI backend application for **RootGuard Enterprise**.

## 🏗️ Backend Directory Structure

```text
backend/
├── app/                    # Main application package
│   ├── __init__.py
│   ├── main.py             # FastAPI entry point & application factory
│   ├── core/               # Configuration settings & security constants
│   ├── api/                # API router placeholders
│   ├── db/                 # Database connection & session setup
│   ├── models/             # SQLAlchemy ORM models (reserved for future sprint)
│   ├── schemas/            # Pydantic v2 validation schemas (reserved for future sprint)
│   └── services/           # Business logic layer (reserved for future sprint)
│
├── tests/                  # Test suite
│   ├── __init__.py
│   └── conftest.py         # Pytest fixtures and configuration
│
├── migrations/             # Alembic database migrations
│   ├── env.py              # Alembic environment runner
│   ├── script.py.mako      # Migration revision template
│   ├── alembic.ini         # Alembic configuration file
│   └── versions/           # Migration revision scripts
│
├── requirements.txt        # Pinned Python dependencies
├── Dockerfile              # Production multi-stage Docker container
└── README.md               # Backend documentation
```

---

## 🛠️ Technology Stack
- **Python 3.12**
- **FastAPI**
- **SQLAlchemy 2.0 (Async + Sync support)**
- **Alembic**
- **Pydantic v2**
- **PostgreSQL 16**
- **PyJWT & Passlib**

---

## 🚀 Local Development Setup

### 1. Virtual Environment Setup
```bash
# Navigate to backend directory
cd backend

# Create Python 3.12 virtual environment
python -m venv .venv

# Activate virtual environment
# Windows:
.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate

# Upgrade pip and install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Running Application
```bash
# Start FastAPI application with auto-reload
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Access interactive API documentation:
- **Swagger UI**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **ReDoc**: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

---

## 🧪 Testing & Code Quality

```bash
# Run pytest suite
pytest

# Format code with Black
black app tests

# Lint with Ruff
ruff check app tests

# Type check with Mypy
mypy app
```

---

## 🗄️ Database Migrations (Alembic)

```bash
# Generate a new migration revision (once models are defined in future sprint)
alembic revision --autogenerate -m "describe_migration"

# Upgrade database to head revision
alembic upgrade head
```
