---
name: codex-imagegen
description: Generate or edit images with codex_imagegen, including banners, page covers, emoji, icons and illustrations. For banners/covers, inspect the destination first and finish crop-safe fitting and responsive verification within the approved task. For transparent emoji, automatically normalize artwork bounds and padding. Preserve raw originals and exact provenance.
compatibility: Requires the installed codex_imagegen tool and pi-normalize-emoji command. Generation uses the user's existing Codex login; never inspect its credential files.
---

# Codex image generation

Use the `codex_imagegen` tool for generation/editing, not the CLI through bash. Respect the agreed scope and image-generation limits; avoid rapid parallel requests. Use concise literal subject prompts and no text unless requested. A failed named-character request may be retried as an original character described by traits, but record the fallback honestly and never label it as the requested likeness.

## Installed tool interface

The tool accepts `prompt`, optional `images` (up to five absolute reference paths), `count` (1–4), `size`, `quality`, and `output`. It has no `preset`, `styleImage`, `background`, `mode`, or `display` parameter. Use a supplied image through `images`, explicitly identifying whether it is a style-only reference. Do not invent parameters from another extension version.

Set an explicit task-appropriate output path: private project media stays in the project's private data directory; personal images belong in Pictures. Never put private assets/prompts in a public code repository. Save generation output to a fresh raw filename, not over an original or a previously accepted image. The current wrapper overwrites its output path, so check that the raw destination is unused first.

## Banners and page covers — destination first

Use this workflow whenever generating or fitting artwork for an existing banner/cover. For a Codex page, also load `arcane-entry` for private attachment; keep site-specific paths and asset schemas there, not in this generic skill.

### Agree the outcome once

Distinguish **generate options only**, **prepare a fitted image**, and **set and verify the private page cover**. Approval covers only the agreed outcome. Within that scope, carry out routine measurement, proportional resizing, canvas preparation, provenance, attachment if approved, and verification without asking permission at each mechanical step. A correction such as “more room” is not a reason to repeat an already-approved fitting plan. Ask again for a materially new creative direction, additional generation beyond the agreed limits, unrelated UI changes, an unsatisfied design trade-off, or publication. Never treat a skill as authorization.

### Inspect before generating or editing

1. Identify the real destination, shared component/CSS and existing focal position/zoom. In an authorized headless preview, measure the actual clipping container at representative mobile, ordinary desktop and wide-desktop widths, plus relevant breakpoints. A fixed-height, fluid-width banner has **no single aspect ratio**. Do not infer its contract from one screenshot or the image element's nominal width/height attributes.
2. Record container dimensions, image natural dimensions, computed `object-fit`, `object-position`, transforms/zoom and clipping. Determine which source area remains visible across these states. For a centred, unzoomed `object-fit: cover` image of size `Iw×Ih` in a `Bw×Bh` box, scale is `s = max(Bw/Iw, Bh/Ih)` and the visible source rectangle is centred with size `Bw/s × Bh/s`. Intersect those rectangles across target states; account for actual position/zoom if different. Leave a small inset for important artwork. Validate the result in-browser rather than assuming the formula describes every layout.
3. Prompt for the measured composition: important subjects inside that common safe area, intended horizontal spread, and expendable background outside it. “More canvas” and “smaller artwork” are not the same thing; a full-width arrow with large doodles may not fit every responsive crop. Resolve a genuine conflict rather than silently making the artwork tiny. If the destination is unavailable, label the dimensions provisional and do not claim page verification.

### Finish, then verify

- Preserve fresh raw output unchanged and inspect its actual dimensions. Supported generation sizes are not arbitrary banner ratios: prepare a separate final derivative where needed, using installed image tools and proportional scaling. Do not stretch subjects to fill a rectangle or apply the emoji normalizer to a banner.
- Prefer the smallest deterministic correction to accepted artwork. Do not regenerate for a simple sizing adjustment. Canvas extension must have a clean background transition; inspect for visible seams/repeated texture. Do not erase pale artwork with guessed colour masks or cut/rearrange individual subjects without approval for that composition change. Do not change shared CSS or add page-specific overrides merely to rescue one image.
- If attachment is approved, assign the final derivative through the destination's existing asset contract. Keep originals and private prompts out of public code/output. Retain one compact provenance record with exact generation arguments, source/final hashes, reference hashes and reproducible edit parameters; update the final evidence rather than creating a worklog event for every resize.
- Reload the actual destination with the assigned asset. Inspect cropped banner screenshots at the measured mobile/desktop/wide states, not just the full image or lightbox. Check all important subjects, intended scale/spread, margins, seams and image loading; verify the served asset matches the final bytes. If relevant, check the original-proportion viewer too.
- Complete only when those checks pass. Report the final path/assignment and actual widths tested briefly; distinguish technical fit from the user's aesthetic acceptance. If the constraints cannot preserve the requested composition, state the trade-off instead of claiming “no clipping.”

## Emoji visual language

Unless the user specifies otherwise, use `assets/emoji-style-reference.png` beside this skill as a **style-only** image reference. This is the original public emoji reference sheet from [pi-codex-imagegen at revision 5aa8d0e](https://github.com/kungfusaini/pi-codex-imagegen/tree/5aa8d0eaf7f0d20c072c6fb67af73704106eef86/presets/emoji), not a subject/composition to reproduce. Resolve the path relative to this skill's directory.

A compact prompt core:

> An emoji of [specific subject]. Use the attached sheet only as an emoji STYLE reference, not its subjects or layout. One simple platform emoji, rounded shallow 3D forms, broad colour blocks, soft shading, bold silhouette readable at 32px. Centred with balanced padding. No scenery, tiny details, realistic texture, lettering or watermark. Output one emoji only.

Prefer a single clear silhouette and a few essential forms, not product-render detail, elaborate scenes, surface texture or decorative framing. Preserve the requested subject; do not silently substitute a generic symbol. Requested dimensions/background are not evidence of actual dimensions/transparency—inspect the result.

## Required automatic emoji finishing

For **every generated transparent emoji**, finish these steps within the approved generation task before presenting it as complete. No separate request to normalize is needed. This is a skill workflow, not a claim that the backend/tool itself crops its raw output.

1. Preserve the raw tool output unchanged.
2. Run the packaged helper on that raw original, using a **new** normalized PNG path:

   ```sh
   pi-normalize-emoji /absolute/path/subject-raw.png /absolute/path/subject.png
   ```

3. Keep the helper's JSON report alongside the exact generation prompt/tool/parameters. It records source/output SHA256, visible bounds and the transformation. Deliver/assign the normalized derivative, not the padded raw file, and use that same derivative in galleries/previews. Keep the raw source linked in provenance.
4. Inspect the normalized result at 32px on light and dark backgrounds. Check the entire silhouette, fine distinguishing features, soft edges and centring. For a batch, compare a labelled contact sheet so equal canvases also have consistent visible scale. Do not stretch shapes or equalize pixel area at the expense of proportions; narrow subjects naturally retain space on their short axis.

The helper uses Pillow's alpha-channel bounds after ignoring near-transparent noise below **16/255**, retains a small nearby feather, scales proportionally to about **90% of the square canvas on the longest visible axis**, and centres the visible silhouette. Default canvas: 1024px; `--size` supports 32–4096px. It never overwrites a destination or original. A normal nonzero-alpha trim is insufficient: nearly invisible scattered pixels can keep the actual subject tiny even when the nominal crop looks filled. Do not use whole-image `-trim` as a substitute or fix inconsistent asset padding with page-specific CSS.

Opaque, wholly transparent, animated or extremely faint inputs are rejected deliberately. Do not erase white, black, pale or translucent subject parts with a colour-key guess. If real transparency/matting is needed, diagnose and establish that first within the approved task; then normalize. If a faint/atmospheric subject or intentional framing makes the standard unsuitable, preserve it and disclose the exception rather than silently cropping away meaningful art. Do not apply emoji normalization to arbitrary photographs, banners or illustrations.

## Provenance and handoff

Record the exact prompt actually sent, actual tool, reference source/hash when used, raw-output hash and normalization report. Report an image-model identity only if the backend actually provides it; otherwise leave it unknown. Newly written/reconstructed prompts are not historical originals. Optional project-specific credits must use that project's existing private metadata/viewer contract, not a parallel implementation. Do not assign assets, change galleries or publish beyond the approved scope.

Return the final normalized path(s) concisely. Do not auto-open viewers or use global input; browser/app placement and any manual interaction follow the inherited guidance.
