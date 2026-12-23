# Issue Tracker

## Type

Local markdown — issues are plain markdown files under `.scratch/`.

## Convention

```
.scratch/
└── <feature-slug>/
    ├── meta.md          # title, status, labels, created, updated
    ├── description.md   # issue body
    └── comments/
        ├── 001.md
        └── 002.md
```

## Status lifecycle

A single `status` field in `meta.md` tracks where the issue is:

```
open → in-progress → closed
                  → blocked
```

## Labels

Labels are a YAML list in `meta.md` under the `labels` key. The triage skill uses five canonical labels (see `triage-labels.md`).

## Operations

- **Create**: make a new `.scratch/<slug>/` directory with `meta.md` and `description.md`
- **Read**: cat `meta.md` + `description.md`
- **Update status**: edit the `status` field in `meta.md`
- **Update labels**: edit the `labels` list in `meta.md`
- **Comment**: append a numbered file under `comments/`
