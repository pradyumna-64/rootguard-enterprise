# RootGuard Enterprise – Frontend Architecture

RootGuard Enterprise is a production-grade AI Incident Intelligence and Autonomous Remediation Platform built with Next.js 15, React 19, TypeScript, and Tailwind CSS.

---

## 🛠 Tech Stack

- **Framework**: [Next.js 15](https://nextjs.org/) (App Router, Turbopack)
- **Library**: [React 19](https://react.dev/)
- **Language**: [TypeScript 5](https://www.typescriptlang.org/)
- **Styling**: [Tailwind CSS](https://tailwindcss.com/) & [Shadcn/UI](https://ui.shadcn.com/)
- **State Management**: [Zustand](https://zustand-demo.pmnd.rs/)
- **Theme Engine**: [next-themes](https://github.com/pacocoursey/next-themes) (Light / Dark mode)
- **HTTP Client**: [Axios](https://axios-http.com/)
- **Iconography & Motion**: [Lucide React](https://lucide.dev/) & [Framer Motion](https://www.framer.com/motion/)
- **Topology & Data Viz**: [React Flow](https://reactflow.dev/) & [Recharts](https://recharts.org/)
- **Notifications**: [Sonner](https://sonner.emilkowal.ski/)

---

## 📁 Architecture & Folder Structure

```text
frontend/src/
├── api/          # Reusable Axios instance & domain API endpoints
├── app/          # Next.js App Router pages and global CSS
├── assets/       # Static assets & graphics
├── components/   # UI primitives (Shadcn) & domain component directories
├── config/       # Application configuration & environmental settings
├── constants/    # Global routes, navigation items, & brand tokens
├── contexts/     # React Context providers
├── hooks/        # Custom React hooks
├── layouts/      # Application shell & page layout wrappers
├── lib/          # Utilities, helper classes, & API wrappers
├── mock/         # Mock data fixtures for isolated development
├── providers/    # Global application providers (Theme, Toast, Motion)
├── services/     # Domain service layer
├── stores/       # Zustand state management stores
├── styles/       # CSS modules and custom styles
├── types/        # TypeScript interfaces & domain DTO models
└── utils/        # Shared helper functions
```

---

## 🚀 Setup & Installation

### Prerequisites
- Node.js 20+
- npm 10+

### Installation
```bash
# Navigate to the frontend directory
cd frontend

# Install dependencies
npm install

# Copy environmental configuration template
cp .env.example .env.local
```

---

## 💻 Development Workflow

```bash
# Start local development server
npm run dev

# Run TypeScript type-checking
npm run type-check

# Build optimized production bundle
npm run build

# Run ESLint validation
npm run lint
```

---

## 🔌 Backend Integration Notes

- **Backend API URL**: Configured via `NEXT_PUBLIC_API_URL` (Defaults to `http://localhost:8000/api/v1` in development and `/api/v1` for same-origin production builds).
- **Authentication**: JWT Bearer token authentication handled via `src/lib/api-client.ts` and `src/api/axios.ts`.
- **OpenAPI Schema**: Aligned with FastAPI backend endpoints (`/api/v1/ai/*`, `/api/v1/incidents/*`, `/api/v1/telemetry/*`).

---

## 📜 License

Copyright © 2026 RootGuard Enterprise. All Rights Reserved.
