# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `0.1.x` (`main`) | Yes |

## Security Model

Second Brain MCP is designed primarily for **local personal computer use (`stdio` transport, zero open network ports)**.

Built-in protections include:
- Parameterized SQLite queries and FTS5 query sanitization
- `yaml.safe_load` frontmatter parsing and atomic file writes
- Automatic secret/credential rejection in `remember`, `update_memory`, and `supersede_memory`
- Strict `visibility: private` isolation across read and write MCP tools
- Input size caps (title, summary, and 100 KB note body)
- Fail-closed non-loopback HTTP startup (`BRAIN_AUTH_TOKEN` required, verified with `hmac.compare_digest`) and loopback DNS rebinding protection

> **Remote Deployment Note:** Built-in HTTP mode does not terminate TLS or enforce rate limiting. Never expose port `8765` directly to the public internet; always run remote HTTP inside Tailscale/WireGuard or behind a TLS + rate-limiting reverse proxy.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities. Instead, report it privately via GitHub Security Advisories on this repository (**Security → Advisories → Report a vulnerability**). We will acknowledge receipt and work on a fix promptly.
