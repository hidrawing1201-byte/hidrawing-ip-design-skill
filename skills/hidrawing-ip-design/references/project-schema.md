# Local project records and delivery

Use these helpers when a project must resume after interruption, retain completed outputs, account for external image jobs, or produce an auditable local delivery. They do not submit, poll or charge any provider. They never load API credentials, contact HiDrawing, edit Codex configuration or search for user assets outside the chosen work directory.

Keep the user's work directory outside the published Skill repository. Inputs, official marks, generated art and private notes belong to that work project; only synthetic test fixtures belong in the open-source repository. Python dependencies are the public `Pillow`, `PyMuPDF` and `python-docx` packages. Legacy `.doc` additionally requires an available LibreOffice `soffice` executable.

## File contract

`project.json` uses `schema_version: 1`. Paths stored in it are portable, POSIX-style paths relative to the work root. The CLI's `--project` selects that root and may itself be an absolute path; that workstation path is never written into package manifests.

| Field | Meaning |
|---|---|
| `project_id`, `name` | Stable project identity and user-facing name. |
| `revision` | Incremented only when a record actually changes. |
| `requirements`, `scope` | The user's saved brief and agreed scope; no fixed board template is imposed. |
| `requirements_revision` | Changes when requirements or scope change. Existing pictures remain, but old acceptance must be rechecked. |
| `input_files` | Optional current `requirements` / `scope` source files, saved as project-relative paths by `init` and settings `record`. These active inputs are protected from output overwrites. |
| `scope.required_deliverables` | Optional list of asset IDs that all must have accepted, selected latest versions before packaging. Use this to enforce the agreed complete set. |
| `budget.max_image_jobs` | Explicit nonnegative image-unit cap. Zero supports work using existing files only. |
| `budget.jobs` | Durable local reservation and remote-job reconciliation ledger. |
| `stages` | Named stage records containing `status`, concrete `note`, and `asset_ids`. |
| `assets` | Actual local file versions and their byte hashes. |
| `qa` | Evidence for an actual asset version, bound to bytes and requirements revision. |

An asset record contains:

```json
{
  "id": "board-01",
  "version": 1,
  "role": "board",
  "path": "outputs/board-01-v1.png",
  "sha256": "computed-from-actual-file-bytes",
  "bytes": 12345,
  "media_type": "image/png",
  "metadata": {"width": 1200, "height": 1600, "format": "PNG"},
  "status": "accepted",
  "deliverable": true,
  "requirements_revision": 1,
  "review": {
    "status": "pass",
    "evidence": "Actual output was inspected against the agreed requirements.",
    "sha256": "the-same-actual-byte-hash",
    "requirements_revision": 1
  },
  "actual_prompt": "The actual submitted prompt, when available",
  "prompt_path": "prompts/board-01-actual.txt",
  "job_id": "image-attempt-001"
}
```

The displayed SHA placeholders illustrate the fields; the CLI always writes actual 64-character SHA-256 values. `role` is one of `reference`, `official-logo`, `master`, `hero`, `module`, `lettering`, `board`, `print`, `document`, `final`, `other`. Images are decoded with Pillow, SVG is parsed, and PDF is opened with PyMuPDF. Editable lettering JSON is also supported under role `lettering`: the shared `render_common.validate_design` checks its real paths, declared provenance, visible bounds, frames and coordinate grids. Arbitrary prompt JSON, font-derived declarations and invalid geometry are rejected. Geometry validation uses the public rendering dependencies from the shared requirements and does not certify artistic originality. Text or a renamed prompt file cannot stand in for a character or board image. Official originals are inspected and hashed without re-encoding their bytes.

`actual_prompt`, `prompt_path` and `job_id` are optional. Omitted actual prompts stay unrecorded; a planning description is never substituted. Reaccepting the same file/version preserves an existing actual prompt and job link. Save changed artwork to a new versioned filename. Never overwrite a completed source image to simulate a retry.

## Commands

Run `python scripts/project.py --help` and `python scripts/project.py record --help` for the current interface. In the examples, replace `WORK` with the chosen private work directory. All other file arguments are relative to it; put the brief/scope files there before referring to them.

```sh
python scripts/project.py init --project WORK --name "My IP project" --requirements-file brief.txt --scope-file scope.json --max-image-jobs 12
python scripts/project.py status --project WORK
```

`init` never resets an existing project, its ledger or completed images. To revise saved requirements or scope, use the settings form of `record`:

```sh
python scripts/project.py record --project WORK --requirements-file brief-v2.txt --scope-file scope-v2.json
python scripts/project.py record --project WORK --max-image-jobs 14
```

The second command is an explicit budget change, not permission for the Skill to enlarge a user's budget on its own. The cap cannot be reduced below already reserved or spent units. A requirements change invalidates prior acceptance without deleting or regenerating any artwork; review a usable existing image again against the new brief.

Source brief/scope filenames supplied to these commands are retained in `input_files`. An older record without these optional pointers can attach its current source files by recording them again, even if their contents are unchanged. The helper does not guess active inputs by scanning unrelated user files.

### Budget and remote jobs

Reserve before an authorized external call, then record the actual remote ID when the provider returns it:

```sh
python scripts/project.py record --project WORK --job-id image-attempt-001 --job-status reserved --units 1 --note "One authorized master image"
python scripts/project.py record --project WORK --job-id image-attempt-001 --job-status submitted --units 1 --provider-job-id provider-task-123
```

The scripts themselves make no external call. `job_id` is a stable portable local identifier. `provider_job_id` preserves an opaque remote identifier separately and cannot later be silently replaced by a different submission. If the provider supports an idempotency key, use the already recorded attempt identity according to that provider's actual interface; do not invent support.

After interruption, inspect `status` first. Continue retrieving or reconciling an existing provider job; do not issue another POST just because the local session closed. Mark an ambiguous submission `unknown` and record why. Reservation, submitted, completed, failed and unknown states consume their reserved units. Only cancellation while still `reserved`, before submission, releases units. A cancellation after submission does not refund assumed expenditure. Finished attempts cannot be reset to evade the ledger; a permitted retry needs a new ID and remaining budget.

```sh
python scripts/project.py record --project WORK --job-id image-attempt-001 --job-status unknown --note "Connection closed after submission; reconcile existing task"
python scripts/project.py record --project WORK --job-id image-attempt-001 --job-status completed --provider-job-id provider-task-123
```

For a multi-unit reservation, repeat the same `--units` value on subsequent transitions. The ledger records reservations, not audited provider invoices or an invented currency cost.

### Real assets and acceptance

```sh
python scripts/project.py record --project WORK --path outputs/master-v1.png --id master --role master --job-id image-attempt-001 --actual-prompt-file prompts/master-actual.txt
python scripts/project.py record --project WORK --path outputs/master-v1.png --id master --role master --status accepted --deliverable --review-evidence "Actually inspected face, silhouette, palette and anatomy against the brief"
```

Default status is `draft`. `accepted` requires actual review evidence; naming a file “final” or repeating the prompt is insufficient. `--deliverable` selects a reviewed file for packaging. Role `final` is shorthand for a selected deliverable, but still needs accepted status and review evidence. A source logo or editable lettering can be included by accepting it and explicitly selecting it; reference-only material is not automatically included.

Use the same ID with a new filename for a revised image. Version is automatic unless `--version` is explicit. Repeating an unchanged id/version is idempotent. Reusing that pair for different bytes is rejected. Historical versions remain in the ledger, while current checks and packaging use the newest version of each ID; an unaccepted new version does not silently fall back to an old accepted one.

The rendering helpers describe their specs and draft artifact manifests in [render-schema.md](render-schema.md). Register their actual output files under the work root. They do not automatically become visually accepted.

### Stage isolation and QA

```sh
python scripts/project.py record --project WORK --stage assets --stage-status completed --asset-id master --note "Actual master file saved and inspected"
python scripts/project.py record --project WORK --stage layout --stage-status failed --note "Missing local rendering capability; retained completed images"
python scripts/project.py record --project WORK --qa-target board-01 --axis image_count --result pass --expected-count 9 --observed-count 9 --evidence "Three rows of three distinct complete pictures are actually visible"
```

Stage statuses are `pending`, `running`, `completed`, `failed`. Updating one stage does not reset others or clear the budget. QA statuses are `pass`, `fail`, `uncertain`; a pass with a planned count requires an equal actual observed count. Record independent axes for action differences, garment construction, true views, title design, carrier shape, perspective and final rendered text as applicable to the agreed brief. Unknown evidence cannot be converted into a pass.

```sh
python scripts/project.py check --project WORK
python scripts/project.py check --project WORK --all-versions
```

`check` reports integrity, recorded QA and failed stages. Its separate `delivery_ready` field checks whether the selected accepted set can be packaged; an integrity check is not a new visual review. By default historical versions do not block a valid newer file. `--all-versions` also audits retained history. Hash changes, missing files, escaped symlinks, stale scope acceptance and unresolved QA are explicit. Repair the affected file, stage or evidence record; no helper invokes a paid redraw.

## Packaging

```sh
python scripts/project.py bundle --project WORK --output delivery/final-bundle.zip
python scripts/build_delivery.py --project WORK --output delivery
python scripts/build_delivery.py --project WORK --output legacy-delivery --legacy-doc
```

`bundle` packages only the latest `accepted` assets with `deliverable: true`, with byte-bound review and no failed, uncertain or stale QA for that version. Optional `scope.required_deliverables` prevents an incomplete agreed set from being labeled ready. Directory structure is preserved. Manifest entries contain relative paths, actual byte lengths, SHA-256 and CRC32; every archived entry is read back and checked before publication. Drafts, rejected files, project bookkeeping, secrets and outside files are not swept into the package. The output ZIP cannot replace the ledger, lock, any registered asset version (including unselected drafts/rejections), an actual-prompt source, or the current brief/scope file. Existing renderer manifests, delivery receipts and active internal working files are protected too. Ordinary user output directories are not blocked merely because their names resemble an internal prefix. Before publication the helper locks and rechecks the project revision, so a concurrent update is retried instead of silently replacing newly registered work.

`build_delivery` adds a readable DOCX report containing saved requirements, analysis/stage notes, actual prompts from **every recorded asset version**, its draft/rejected/accepted status, QA and budget history. Missing prompt text is explicitly marked unrecorded. The report does not embed unselected image pixels, and the ZIP still selects only accepted latest deliverables. This document is labeled `generated-record`, distinct from accepted design assets. Default outputs are `analysis-prompts.docx`, `delivery.zip`, and a local `delivery-receipt.json` for resumption. Fixed OOXML/ZIP metadata and byte verification make unchanged runs reusable. Corrupted or missing outputs invalidate the receipt. The same input/asset overwrite guard applies to generated documents and receipts; the builder may update its own regular, unregistered receipt but cannot follow a receipt-file link or overwrite an input with that filename. Document writes recheck the project revision under the lock; if another process registers a draft while the report is being generated, that file is preserved and the delivery is retried. A recorded output is never overwritten by a later report revision; choose a new `--output` directory.

`--legacy-doc` explicitly requests Word 97 `.doc`. It runs the public LibreOffice converter with a temporary user profile inside the work project, applies a 60-second timeout and checks the compound-document signature plus the `WordDocument` stream name. Missing capability or a DOCX/text file merely renamed `.doc` is an error, not a successful delivery. Existing completed legacy files can be reused by hash without reconverting them.

All state writes use an atomic replacement under an OS advisory lock. Locks release when a process exits, including after interruption. Output writes, temporary Office profiles and receipts stay inside the selected work project. Relative Windows separators are normalized, but absolute paths, drive-relative paths, traversal and symlinks escaping the project are rejected. ZIP members are regular files with relative names, not links to workstation directories.
