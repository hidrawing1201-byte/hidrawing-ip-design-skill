# Production workflow

Use the stages that the current request needs. Analysis-only work stops after analysis; a one-image trial stops at that trial. A full-series request proceeds to the agreed delivery without routine approval pauses.

## 1. Establish the job

Record the user's brief and supplied files, selected model/provider, language, theme/identity/page counts, required variants, print size, and budget. Record assumptions where a reasonable default is sufficient. Do not import quantities or colors from a previous case.

Map themes to identities, pages, and artifacts explicitly. A total page count is not automatically a count per theme. Repeat source/silhouette, master/main-visual, and lettering decisions for each independent theme/identity; share only the visual relationships the user selected. Distinguish a new theme from another colorway of one identity.

For a competition board with no stated print size, use a suitable A3 orientation only if it fits the reference and brief, and disclose that assumption. The reference's canvas relationship and the user's specified size take priority. A requested “300 dpi” output is not evidence that the input images have that detail.

Initialize project records with the bundled helper after reading `project.py --help`, the relevant subcommand help, and [project-schema.md](project-schema.md). Keep user originals immutable and identify generated files by role and version. Consult the actual shipped schema rather than treating the tables in these guides as a script API.

## 2. Observe, research, and derive

Follow [reference-analysis.md](reference-analysis.md): inspect every reference, map its actual roles/counts, then separate style, elements, and layout. For a historical/cultural subject, inspect primary text and surviving artifacts where available. Use user materials, reliable sources, and explicit evidence levels; do not give a modern invention a fabricated historical pedigree.

Translate sources into visible structure, action, or function. Compare at least two plausible silhouettes. Reject a generic mascot whose claimed identity disappears when its face, palette, label, and loose props are hidden. Keep both candidates and the selection reason in the work record; only the chosen identity enters ordinary production.

Write a reverse prompt per reference and rewrite it for the new subject. Compare original pixels → reverse analysis and approved analysis → rewritten prompt. Correct unsupported changes internally before generation. Record user-authorized additions separately from original observations.

## 3. Establish identity and the main visual

Generate or construct an inspectable identity master. Freeze species/object geometry, silhouette, proportions, face, body parts, anatomical sides, fixed accessories, material, and primary color relationships. Orthographic views use the same scale and baseline. These are design targets until measured against the actual output.

Build the main visual from that master. When the brief/reference requires dynamic art, use real weight shifts, foreshortening, depth, and a coherent action. Otherwise preserve its static or restrained character. Keep the whole essential silhouette and distinguish a background crop from a crop of the main subject/map.

Inspect the actual master and main visual before deriving multiple assets. With optional checkpoints enabled, this is the identity/main-visual checkpoint. Otherwise perform the same review internally and continue.

## 4. Develop lettering and the board plan

Create theme-specific main-title lettering for each theme and required language. Produce a standalone editable vector proof, actual glyph frames/baselines, and a construction grid from the same path coordinates and transforms. Review recognizability, spacing, and visible-ink alignment before board use. Reuse the approved glyph system within one theme; different themes require different skeleton/counter/weight mechanisms, not recoloring alone.

Plan each board's actual regions, reading order, hierarchy, asset roles, text visibility, and image counts. Preserve observed source facts even when an explicit user requirement changes the planned target. Add a missing duty only when the brief supports it and record that basis. Do not collapse several references into one board or repeat a single “overview/detail/application” template automatically.

## 5. Produce and compose

Generate the remaining modules from the frozen identity and their individual requirements. Actions, emotions, outfits, products, and independent image units use distinct count axes. Map the image aspect ratio to its actual slot; use real environmental/foreground composition when necessary instead of suspending a small image inside an empty frame.

Compose real application artwork onto its carrier with appropriate perspective/deformation and occlusion. Use the original supplied logo file. For lettering displays, reuse the actual vector/grid proof rather than asking an image model to fabricate a grid. Keep body text and ordinary labels native when requested; see [visual-language.md](visual-language.md).

## 6. Inspect, repair, and deliver

Apply [acceptance.md](acceptance.md) to source assets, lettering proofs, every final rendered page, and the delivery package. A prompt's requested quantity is never a measured result. Missing evidence remains unresolved.

Unless the user specifies another limit, allow at most two focused repair rounds within the existing budget. A known module failure may justify repairing that module; typography/layout failures should not trigger a paid character redraw. Do not blindly retry ambiguous reviews, unavailable tools, missing fonts, network failures, or billing errors. Reuse an existing provider job when resuming it is supported. Record the stop reason when repair cannot continue within scope.

Archive replaced originals, their prompts, rejection reasons, and source/delivery receipts; keep the usage ledger cumulative. A change to identity invalidates dependent identity work. A change to a main title invalidates its lettering/proof. A layout-only change preserves valid paths and assets. Recheck affected outputs, then package only accepted deliverables. The written document defaults to `.docx`; optional legacy `.doc` requires real conversion and verification.

Record acceptance only after actual review, with evidence identifying the inspected version; do not mark a file accepted merely to make bundling succeed. The project helper binds that review to a file hash. Only the latest accepted version explicitly marked deliverable enters the delivery set; references are analysis inputs by default. See the schema guide for the `--deliverable` marker and QA/budget records.

## Optional review organization

One agent may perform all roles. Parallelize only independent work when delegation is available; separate agents/plugins/models are not prerequisites.

| Role | Concrete responsibility |
|---|---|
| Brief coordinator | Scope, user choices, budget, version ledger |
| Reference analyst | Actual pixels, layout, counts, uncertainty |
| Source researcher | Source quality and evidence levels |
| Character designer | Original elements, silhouette, fixed identity |
| Art director | Medium, color relationships, action, depth, applications |
| Lettering designer | Original glyph geometry and genuine proofs |
| Board/document producer | Layout, native text, print/document files |
| Visual reviewer | Actual-file inspection, failed drafts, final package |

If the user opts into three checkpoints, show a reviewable direction card, actual master/main visual, and actual final print previews/files at those points. Continue from confirmations already given; do not recreate those gates for small revisions.
