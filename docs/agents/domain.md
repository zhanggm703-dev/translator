# Domain Docs

## Layout

**Single-context** — one domain model for the entire repo.

```
/
├── CONTEXT.md          ← domain glossary (canonical terms + definitions)
└── docs/
    └── adr/            ← architecture decision records
        ├── 0001-template.md
        └── ...
```

## Consumer rules

Skills that consume these docs:

- `improve-codebase-architecture` — reads `CONTEXT.md` for domain language, checks ADRs to avoid re-litigating settled decisions
- `diagnose` — reads `CONTEXT.md` for module vocabulary, checks ADRs in the area being debugged
- `tdd` — reads `CONTEXT.md` so test names and interface vocabulary match project language
- `grill-with-docs` — reads `CONTEXT.md` to challenge plans against existing terminology; writes to both `CONTEXT.md` and `docs/adr/` as decisions crystallize
- `to-prd` — reads `CONTEXT.md` to ground PRDs in existing domain language
- `zoom-out` — reads `CONTEXT.md` to explain code in domain terms

## CONTEXT.md format

A glossary mapping domain terms to precise definitions. Only terms meaningful to domain experts — not implementation details.

```markdown
# CONTEXT

- **Term**: definition.
- **Another term**: definition.
```

## ADR format

Standard ADR: title, status, context, decision, consequences. See `docs/adr/0001-template.md` for the seed template.

## Laziness

Create files lazily — `CONTEXT.md` when the first term is resolved, `docs/adr/` when the first decision is recorded.
