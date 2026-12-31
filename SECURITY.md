# Security and publication

This is an academic research prototype, not an approved production deployment.

## Required precautions

- Use an isolated, authorized test cluster. Keep private addresses, keys, Gemini credentials, database passwords, login enrollment, receiver webhooks and backup data outside Git.
- Replace the RFC 5737 example addresses privately and review configured trusted hosts, origins and device/session authentication before deployment.
- Never expose controller endpoints or monitoring services directly to the public internet. Verify effective ingress rules independently.
- Keep model recommendations separate from action authorization; verify the specific target, current approval, queue safety and resulting state.
- Audit logs, prompt context and notification strings may contain sensitive information. Redact before publication.
- The public export intentionally disables older demo entry points and excludes private setup/runtime data.

## Historical exposure

Removing a value from the current branch does not remove earlier Git objects. Review all reachable branches and tags with a trusted secret scanner, rotate any credentials that were or may have been exposed, and revoke obsolete access. Coordinate any history remediation with all contributors and maintainers; do not force-push an unreviewed rewrite. No credential is guaranteed safe merely because the latest code is sanitized.

## Reporting

Report a security concern privately to the repository owner through a trusted channel. Do not include credentials or sensitive details in a public issue.
