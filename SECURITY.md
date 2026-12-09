# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's
**Security → Report a vulnerability** (private advisory) on this repository, or the contact form at
<https://ahmedeztlou.com>. Include the AE Bridge version, the steps to reproduce and the impact. We aim to answer
within 7 days.

What counts as a vulnerability: any way for another local user, a web page or a remote host to drive
an application through AE Bridge, any way to bypass the read-only mode, the deletion approval or the
output-folder restriction, any leak of the token, and any write to project files that was not requested.

The design is described in [docs/security.md](docs/security.md).
