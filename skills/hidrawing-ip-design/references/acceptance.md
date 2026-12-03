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

## Board balance and distinct module duties

Compare each actual rendered board with its relevant, actually viewed reference and the current user-authorized layout. Check the large/medium/small image hierarchy, region proportions, displayed subject scale, and image–text balance. When a tall or wide text region is disproportionate to its content and has no intentional role in the reference or authorized layout, correct its allocation even if the expected images are present. Inspect any revised region at page scale and close enough to judge its text and visible edges. Module counts, valid geometry, nominally equal boxes, and zero renderer warnings cannot establish visual density or balance.

Check peer groups for equal visible card sizes, aligned edges and first caption baselines, sufficient clearance after multiline captions, and comparable subject scale where their roles call for it. Check actual white-background subject bounds and optical centring; inspect crop safety around fine extremities. Confirm that complete product views remain available when a paired image is deliberately a detail crop. Use measurements to support these observations without forcing different shapes or perspectives into identical proportions.

Verify that co-brand patterns, supporting graphics, and applications perform their stated duties. Repeated gallery images cannot satisfy a missing extension module. Intentional reuse on a carrier is acceptable; label it as an application rather than a new independent pattern. Check requested render/line pairs for corresponding compositions and scale.

## Printing and native text

Render the actual final PDF to images and inspect every page. Viewing the source layout, base art, text extraction, or a browser preview alone is insufficient. Check real visible glyph edges, alignment, multiline containers, contrast, clipping, occlusion, output dimensions, whitespace, font substitution/missing glyphs, and page count.

Where native body text/labels are requested, verify they remain selectable text with the intended embedded fonts, then visually check the PDF render. Original title outlines remain editable vector geometry; do not describe outlined paths as selectable Unicode text. If selectable main titles are also required, implement and verify that requirement explicitly.

Check the agreed size and orientation. Raster pixels follow `millimetres / 25.4 × target_dpi`; A3 portrait at 300 dpi is approximately 3508 × 4961 pixels. Keep typography/vector paths vector in PDF. Report source resolution honestly: effective image ppi is source pixels divided by placed inches. Upsampling or a 300-dpi metadata tag does not add native source detail. Do not claim CMYK proofing, bleed verification, or production tolerances unless actually performed.

Describe generated 3D-style imagery as a bitmap or concept rendering unless an actual editable 3D model was produced and verified. Likewise distinguish editable layout/text/title paths and supporting SVGs from embedded raster art; a layered scene's appearance does not prove that model or source layers exist.

## Bounded repair decisions

Use explicit evidence to choose the smallest repair. Preserve source originals, rejected versions, geometry/proof files, prompts, usage IDs, and prior package/source receipts.

- Wrong identity/anatomy or missing units in a specific asset: repair that asset from the frozen master if budget permits. A changed master requires dependent identity work to be reconsidered.
- Wrong glyph construction: revise paths and regenerate genuine proofs; preserve character art. A layout change alone preserves valid new glyph paths/proofs.
- Text/spacing/overlap errors: edit text or region geometry first. Do not automatically pay to redraw characters.
- Oversized palette/text regions or duplicate module content: resize, consolidate, or reassign the authorized region and recheck the page hierarchy. Adding copy merely to occupy the same empty area is not a repair.
- Carrier/occlusion errors: correct the actual application composition; a new description is not a fix.
- Ambiguous inspection, missing tools/fonts, loading failures, or billing errors: record the blocker and stop dependent work rather than blindly submitting a new paid job.

Use at most two focused rounds by default, subject to the user's smaller scope and actual budget. Repeated calls still consume the same cumulative budget. Reinspect affected files after a fix; never label an unresolved test draft a finished series.

If later user feedback or inspection exposes a missed defect, withdraw the affected pass, record the visible reason, and review the revised version. Keep unaffected assets and valid checks. Do not carry an old whole-page or whole-set approval onto changed bytes, or claim a new reference comparison when those reference images were not actually viewed.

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
