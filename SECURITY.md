# Security & Privacy Policy

## Privacy by Design
SafeMigrate is built for vulnerable migrant workers and follows strict data minimization:
- Document photos are processed **in memory only** (`preprocess_image`) with EXIF metadata stripped and are never saved to disk.
- Passport numbers, NIC numbers, and worker identities are **never stored** in logs or database tables.
- All findings are grounded in official SLBFE sources with dates.

## Reporting a Vulnerability
If you discover a security vulnerability, prompt-injection bypass, or accidental PII exposure:
1. **Do not** open a public GitHub issue with sensitive details.
2. Contact the maintainer privately via GitHub Security Advisories (`Security` → `Report a vulnerability` on `kavix/safemigrate`).
3. Include steps to reproduce and the affected file/endpoint.
