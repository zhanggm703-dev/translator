# Triage Labels

The `triage` skill moves issues through five states. Each state maps to a label string.

| Role | Label | Meaning |
|------|-------|---------|
| Inbox | `needs-triage` | New issue — maintainer needs to evaluate |
| Blocked | `needs-info` | Waiting on reporter for clarification |
| Agent-ready | `ready-for-agent` | Fully specified — an agent can pick it up with zero human context |
| Human-ready | `ready-for-human` | Needs manual implementation by a human |
| Closed | `wontfix` | Will not be actioned |

## Usage in local markdown tracker

In `.scratch/<slug>/meta.md`:

```yaml
labels:
  - needs-triage
```

The `triage` skill reads and writes this list.
