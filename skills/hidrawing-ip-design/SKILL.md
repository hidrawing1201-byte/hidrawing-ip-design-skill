---
name: hidrawing-ip-design
description: "Analyze reference design boards and create original character/IP systems, theme lettering, multi-board print layouts, and verified delivery packages. Use for IP形象设计、展板参考分析、风格迁移、原创中英字形 and competition-board production; honor analysis-only, single-test, and revision requests without expanding them into a full series."
---

# HiDrawing IP Design

Create an original IP system from the user's references and requirements, then deliver the agreed assets and production files. This skill runs inside the user's Codex session; it does not require a HiDrawing account, a particular plugin, or a hosted service.

## Start with the requested scope

Identify whether the request is analysis, one test, a full series, or a targeted revision. Keep page count, theme count, identities, variants, languages, models, budget, and print specifications separate. A test request authorizes a test, not the entire production run. Preserve existing user decisions and reusable approved assets.

Default to autonomous work through internal review and delivery. The user may choose three review checkpoints: direction, identity/main visual, and final print files. Existing authorization carries forward; do not insert those gates automatically. Ask only for a material missing input, unavailable capability, or a change beyond the authorized scope/cost. Read [workflow.md](references/workflow.md) for the complete route and bounded repairs.

## Load the relevant guidance

- Before transferring a reference: read [reference-analysis.md](references/reference-analysis.md). Inspect every actual image/page; distinguish observed facts from target quantities.
- Before designing identity, hero art, lettering, or applications: read [visual-language.md](references/visual-language.md).
- When composing or revising boards: use the region-balance, peer-image framing, and pattern-role guidance in [visual-language.md](references/visual-language.md). Correct oversized regions through layout, rather than adding copy to occupy them.
- When preparing a generation/edit request: use the relevant recipe in [prompt-recipes.md](references/prompt-recipes.md), after filling it from actual evidence.
- Before calling work final: read [acceptance.md](references/acceptance.md). Inspect the rendered files, not just prompts or script output.

## Tool and execution rules

Use the session's built-in image generation/editing tool when available, unless the user selected another provider or model. Inspect tool capabilities and preserve the user's choice. If image generation is unavailable, state that limitation, complete the independent analysis/vector/layout work, and request the missing capability or supplied assets. Do not silently switch to a paid API, invent an output, or call a placeholder a completed design.

Use bundled Python helpers for deterministic records, vector proofs, layout, documents, and packaging. Resolve `scripts/` relative to this skill directory, not the user's working directory. Run each helper's `--help` and inspect its shipped schema/example before using it; do not guess flags or promise a dependency is installed.

On first use, run `scripts/doctor.py` with the chosen Python interpreter. If public Python dependencies are missing and installation is permitted, run `scripts/setup_env.py --venv <private-work-dir>/.venv` and use that environment's Python for later helpers. Keep dependencies and user artwork out of the installed skill directory and global Python environment. A tool-access failure is not a reason to switch providers or fabricate a result.

| Helper | Responsibility |
|---|---|
| `project.py` | `init`, `status`, `record`, `check`, `bundle` project records and deliverables |
| `render_lettering.py` | Actual path-based lettering and construction proofs |
| `render_board.py` | Board composition from existing assets and explicit geometry |
| `build_delivery.py` | Agreed document and delivery artifacts |

These helpers do not substitute for image generation, cultural research, or visual judgment. A successful command is not a visual pass.

For helper inputs and record semantics, load [project-schema.md](references/project-schema.md) when tracking/bundling, and [render-schema.md](references/render-schema.md) when preparing lettering or board geometry. Use the shipped synthetic examples as schema examples, not as finished designs to recolor for every theme.

## Production invariants

User requirements take precedence. By default a supplied board constrains both style and visual layout; a change of topic does not authorize extra slogans, tabs, page numbers, or explanatory copy. Derive new elements from the new topic, keep official logos as supplied originals, and verify actions and garment designs separately.

Evaluate actual visible subjects, distinct module duties, and each rendered board's image–text balance. Image counts, equal container boxes, and zero automated warnings do not establish a visual pass.

Create actual theme-specific main-title geometry and a standalone proof before board placement; outlining an unchanged system font is not original lettering. Honor an explicit ready-made-font choice and label that provenance accurately. Match dynamic perspective to the brief/reference rather than imposing it on static work.

Keep source files, prompts, versions, failed drafts, reasons, and actual usage records. Repair only known failures within the authorized budget; preserve unaffected assets. Deliver `.docx` by default when a written document is included. Produce legacy `.doc` only when requested and a real converter is available; never rename another format to `.doc`.
