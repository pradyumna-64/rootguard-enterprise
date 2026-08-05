# RootGuard Enterprise - Frontend Application

This directory contains the Next.js 15 frontend application for **RootGuard Enterprise**.

## 🏗️ Frontend Directory Structure

```text
frontend/
├── app/                    # Next.js App Router
│   ├── globals.css         # Tailwind base styles and CSS variables
│   ├── layout.tsx          # Root HTML & body layout wrapper
│   └── page.tsx            # Application entry page
│
├── components/             # UI Components
│   └── ui/                 # Shadcn UI primitives (reserved for future sprint)
│
├── lib/                    # Shared client utilities
│   └── utils.ts            # Class merge helper (cn)
│
├── public/                 # Static public assets
│   └── .gitkeep
│
├── package.json            # Node.js dependencies and scripts
├── tsconfig.json           # TypeScript configuration
├── tailwind.config.ts      # Tailwind CSS configuration
├── postcss.config.mjs      # PostCSS configuration
├── components.json         # Shadcn UI configuration
├── Dockerfile              # Production multi-stage Dockerfile
└── README.md               # Frontend developer documentation
```

---

## 🛠️ Technology Stack
- **Next.js 15** (App Router)
- **React 19**
- **TypeScript 5**
- **Tailwind CSS**
- **Shadcn UI** (Radix UI primitives)
- **Lucide React**

---

## 🚀 Local Development Setup

```bash
cd frontend

# Install Node dependencies
npm install

# Start development server
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

---

## 🛠️ Build & Code Quality

```bash
# Type check TypeScript code
npm run type-check

# Run Next.js linter
npm run lint

# Build production bundle
npm run build

# Start production server locally
npm start
```
