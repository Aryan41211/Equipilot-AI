# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| 0.1.0   | :white_check_mark: |

## Reporting a Vulnerability

Please do not open public issues for security vulnerabilities. Email the maintainer with details including affected component, version, steps to reproduce, and potential impact. Allow up to 7 days for an initial response.

## Security Practices

- **No committed secrets.** `.env` files are gitignored; `.env.example` provides the template.
- **Rate limiting** via slowapi (100 requests/minute default).
- **Security headers** — CSP, HSTS, XSS protection, Referrer-Policy via production middleware.
- **Structured JSON logging** with request IDs.
- **Pydantic settings** with environment validation; production mode enforcement.
- **Input validation** via Pydantic schemas on all request/response models.
- **Exception handlers** return generic error messages to clients; stack traces logged server-side.
- **Multi-stage Docker build** behind Nginx reverse proxy.

## Scope

EquiPilot AI is an informational equity research assistant. It does not execute trades, provide investment advice, or generate trading signals. It fetches public market data (yfinance), news, and uses an LLM for synthesis. No user funds or brokerage credentials are handled.