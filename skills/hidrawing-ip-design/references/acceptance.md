# Actual-file acceptance and delivery

Review the source reference, selected master, relevant plan/prompt, and actual output together. Track the file/version inspected, check axis, visible evidence/count, result, required correction, and recheck file. Keep failed drafts and reasons outside the accepted-delivery set. Never turn “not checked” into “passed.”

## Review at the right scale

| Material | Evidence needed |
|---|---|
| Identity/master | Distinct silhouette, source-to-form logic, anatomy, fixed parts, true view relationships |
| Main visual | Brief/reference medium, warranted action/perspective, complete silhouette, depth and readable hierarchy |
| Variant modules | Visible independent units, actual emotion/action/garment/product differences, identity consistency |
| Lettering proof | Correct recognizable words, editable geometry, actual bounds/baselines/grid, optical/bilingual alignment |
| Applications | Finished artwork, correct product/carrier shape, original logo, perspective and occlusion |
| Every rendered board | Source layout roles, density and area hierarchy, text visibility, no unsupported additions, actual print crop |
| Package | Accepted versions only, source/proof/print/document completeness, traceable manifest and usable files |

Count independent images and contained objects separately. Check each planned count axis against actual visible output. The request/prompt/filename does not prove completion. Do not use extra color/noise/density to compensate for missing identity, images, or correct text.

Inspect cleanliness in large flat areas and at the intended viewing scale. Reject random scratches, dirty gray fields, pseudo-text, unnecessary speckles, detached icons, unintended opaque text rectangles, cropped important structures, and large empty frames where the design calls for visual content. Preserve deliberate reference texture rather than banning texture universally.

## Printing and native text

Render the actual final PDF to images and inspect every page. Viewing the source layout, base art, text extraction, or a browser preview alone is insufficient. Check real visible glyph edges, alignment, multiline containers, contrast, clipping, occlusion, output dimensions, whitespace, font substitution/missing glyphs, and page count.

Where native body text/labels are requested, verify they remain selectable text with the intended embedded fonts, then visually check the PDF render. Original title outlines remain editable vector geometry; do not describe outlined paths as selectable Unicode text. If selectable main titles are also required, implement and verify that requirement explicitly.

Check the agreed size and orientation. Raster pixels follow `millimetres / 25.4 × target_dpi`; A3 portrait at 300 dpi is approximately 3508 × 4961 pixels. Keep typography/vector paths vector in PDF. Report source resolution honestly: effective image ppi is source pixels divided by placed inches. Upsampling or a 300-dpi metadata tag does not add native source detail. Do not claim CMYK proofing, bleed verification, or production tolerances unless actually performed.

## Bounded repair decisions

Use explicit evidence to choose the smallest repair. Preserve source originals, rejected versions, geometry/proof files, prompts, usage IDs, and prior package/source receipts.

- Wrong identity/anatomy or missing units in a specific asset: repair that asset from the frozen master if budget permits. A changed master requires dependent identity work to be reconsidered.
- Wrong glyph construction: revise paths and regenerate genuine proofs; preserve character art. A layout change alone preserves valid new glyph paths/proofs.
- Text/spacing/overlap errors: edit text or region geometry first. Do not automatically pay to redraw characters.
- Carrier/occlusion errors: correct the actual application composition; a new description is not a fix.
- Ambiguous inspection, missing tools/fonts, loading failures, or billing errors: record the blocker and stop dependent work rather than blindly submitting a new paid job.

Use at most two focused rounds by default, subject to the user's smaller scope and actual budget. Repeated calls still consume the same cumulative budget. Reinspect affected files after a fix; never label an unresolved test draft a finished series.

## Delivery set

For a complete production request, use the agreed names/formats and include:

1. Original generated/constructed assets and selected master/main visual; preserve their versions and roles.
2. Editable main-title SVGs, matching vector PDFs, genuine construction proofs, and readable previews.
3. All agreed boards as print PDF plus PNGs rendered from that same final PDF.
4. A `.docx` analysis/prompt document covering requirements, source/evidence tables, reference mapping, design reasoning, exact actual prompts/settings and inputs, variant/count results, and QA limitations. Keep secrets and credentials out of all artifacts.
5. A ZIP and manifest linking the accepted files/versions, provenance, and check results. Open the ZIP and spot-check files; an archive name alone proves nothing.

A user may request a subset; do not expand it automatically. Legacy `.doc` is optional and requires genuine conversion, reopening/rendering, and verification. A renamed DOCX, HTML, RTF, or PDF is not a genuine Word binary `.doc`. If conversion is unavailable, provide the valid `.docx` and state precisely what remains missing.

The generated analysis document is a generated artifact, not a visual-approval receipt. Inspect its content and open/render it when the environment supports that check. If a document renderer is unavailable, report that particular limitation instead of claiming a visual pass. A file change after acceptance invalidates its recorded review hash; re-review the new bytes before final bundling. Keep draft, rejected, non-deliverable, and superseded files outside the accepted delivery set.

Use `project.py check` and the other bundled helpers according to their actual help/schema for deterministic checks. They can verify files/geometry/records, not artistic originality or source truth by assertion. The final response should link usable accepted outputs and mention material unresolved items; do not call a partially generated package complete.
