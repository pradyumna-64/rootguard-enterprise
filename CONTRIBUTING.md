# Contributing Guidelines - RootGuard Enterprise

Thank you for contributing to **RootGuard Enterprise**. To maintain our standards for software quality, security, and enterprise reliability, all contributors are expected to adhere to the guidelines outlined below.

---

## 🌲 Git & Branching Strategy

We follow a structured Git Workflow:

- `main` — Production-ready code. Protected branch.
- `develop` — Integration branch for sprint features. Protected branch.
- `feature/<ticket-id>-short-description` — New features.
- `bugfix/<ticket-id>-short-description` — Bug fixes.
- `docs/<short-description>` — Documentation updates.

### Commit Conventions
We enforce [Conventional Commits](https://www.conventionalcommits.org/):

```text
<type>(<scope>): <short summary>

[optional body]

[optional footer(s)]
```

#### Allowed Types:
- `feat`: A new feature
- `fix`: A bug fix
- `docs`: Documentation changes
- `style`: Code style changes (formatting, missing semi-colons, etc.)
- `refactor`: Code changes that neither fix a bug nor add a feature
- `test`: Adding or modifying unit/integration tests
- `chore`: Maintenance tasks, build/CI configuration updates

#### Example Commit:
```text
feat(backend): add schema validation for enterprise tenant initialization

Ref #102
```

---

## 🛡️ Coding Standards

### Backend (Python)
- Target: **Python 3.12**
- Formatting & Linting: **Black**, **Ruff**, and **Mypy** (strict mode enabled).
- Style Guide: Follow [PEP 8](https://peps.python.org/pep-0008/).
- Type Annotations: Mandatory type hints on all public functions, classes, and methods.

#### Code Quality Commands (Backend):
```bash
cd backend
black app tests
ruff check app tests
mypy app
pytest
```

### Frontend (TypeScript & React)
- Target: **Next.js 15**, **TypeScript 5**, **Tailwind CSS**.
- Formatting & Linting: **ESLint** and **Prettier**.
- Components: Use Functional Components with explicit TypeScript interfaces/types for props.
- CSS: Use Tailwind utility classes and Shadcn UI component standards.

#### Code Quality Commands (Frontend):
```bash
cd frontend
npm run lint
npm run build
```

---

## 📋 Pull Request (PR) Checklist

Before submitting a PR for review, make sure:

1. [ ] Branch is rebased onto the latest `develop` branch.
2. [ ] All backend linting checks (`black`, `ruff`, `mypy`) pass cleanly.
3. [ ] All frontend linting checks (`eslint`, `tsc`) pass cleanly.
4. [ ] All automated unit and integration tests pass.
5. [ ] No sensitive credentials, API keys, or `.env` files are committed.
6. [ ] Relevant documentation in `docs/` or module READMEs has been updated.
7. [ ] PR description includes a clear summary of changes and reference to ticket numbers.

---

## 🔒 Security Vulnerability Reporting

Security is central to RootGuard Enterprise. If you discover a potential vulnerability, please **DO NOT** create a public GitHub issue. Instead, send an email to `security@rootguard.enterprise` with steps to reproduce.
