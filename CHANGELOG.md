# Unreleased

## Fixed

- Fixed copy suffixes for filenames that end with a number (e.g. `%seed`, `%counter`) or that are the start of another file's name: a second `img_1234` is now saved as `img_1234_01` instead of `img_1234_1235`, and a new name like `img_12` is no longer given a suffix just because `img_123` exists ([upstream #149](https://github.com/alexopus/ComfyUI-Image-Saver/pull/149)).

# v1.29.4

## Changed

- Native ComfyUI and VideoHelperSuite saves now use A1111 `parameters` for prompts, generation settings, hashes, and resolved resource IDs and weights. Civitai can read these directly from MP4 and WebM files thanks to [Civitai #3307](https://github.com/civitai/civitai/pull/3307) by [@r-vage](https://github.com/r-vage). We removed the synthetic ComfyUI graph that previously carried this information.
- With workflow embedding enabled, `prompt` now contains the actual ComfyUI execution graph. [Civitai media-metadata #3](https://github.com/civitai/media-metadata/pull/3) by [@bkdiehl](https://github.com/bkdiehl) keeps uploaded ComfyUI graphs labeled as ComfyUI. With embedding disabled, the saver omits the graph and workflow while keeping generation metadata.
- **Edit Metadata** updates settings and resource weights without rewriting the original graph. Removed resources stay out of the resource list when you reload the video.

# v1.29.3

Includes changes from [ComfyUI Image Saver](https://github.com/alexopus/ComfyUI-Image-Saver) [v1.29.0](https://github.com/alexopus/ComfyUI-Image-Saver/commit/47bb2586419a67725987fae2ed0f00bd5434d80f).

## Added

- Added optional lossless JPEG XL output and embedded workflow recovery. Install `pillow-jxl-plugin` to enable saving JXL files. [PR #148](https://github.com/alexopus/ComfyUI-Image-Saver/pull/148) by [@sJrx233S7UMo](https://github.com/sJrx233S7UMo).
- **Get Model Name (Image Saver)** reads the filename attached by Image Saver loaders. [PR #145](https://github.com/alexopus/ComfyUI-Image-Saver/pull/145) by [@alexopus](https://github.com/alexopus).

## Changed

- When the attachment is missing, the getter tries the recorded source path from ComfyUI's stock loaders. Existing **Get Model Filename** workflows use the same lookup. [Fallback discussion on #145](https://github.com/alexopus/ComfyUI-Image-Saver/pull/145#issuecomment-7081265122).

# v1.29.2

## Changed

- **Load Media with Metadata** accepts a native `VIDEO` connection, reads its embedded metadata, and passes the video and audio through. The connection takes priority over the file picker.
- Preserve original image generation tags and saved resource references, including LoRA weights, when loading an image.

## Removed

- Remove the standalone **Read Image Metadata** and **Read Video Metadata** nodes and update the bundled workflows. In existing workflows, replace either node with **Load Media with Metadata** and reconnect its `metadata` output.

## Fixed

- Show a warning when a source has no generation metadata and block downstream metadata inputs while keeping the media available.
- Use extra node height for the video preview when dragging the resize corner. The metadata panel keeps its height.

# v1.29.1

- Add **Get Model Filename (Image Saver)** to read the active checkpoint or diffusion model filename from a `MODEL` connection after switches or bypassed nodes. The output can feed Image Saver metadata directly.
- The video metadata editing examples now use a video you select.

# v1.29.0

- Add **Load Media with Metadata** for images, MP4, and WebM. Preview the media and copy prompts or individual settings from the Table and Text views before running. The loader keeps existing image workflow connections and adds a native VIDEO output with audio.
- Add **Edit Metadata (Image Saver)** to change prompts and settings, remove selected resources, and add hashes, Civitai version IDs, or weighted AIRs. Preview supported file inputs and editor chains live. Native VIDEO and VHS saves carry the edits in the metadata Civitai reads.
- Show the existing metadata reader as **Expand Image Saver Metadata** while keeping its workflow ID.
- Add annotated video metadata editing examples and show where to insert the editor in the video upscaling example.

Includes the loader and editor foundation from upstream ComfyUI-Image-Saver v1.28.0.

# v1.28.2

- Prevent Civitai from showing the **Made on-site** badge on locally generated videos when a local checkpoint filename is available. Native VIDEO and VHS metadata still preserve checkpoint and LoRA links and weights.

# v1.28.1

- Use ComfyUI's existing PyAV installation to write native VIDEO and VHS metadata without a separate FFmpeg executable or `imageio-ffmpeg`. Video and audio are copied without re-encoding, with Civitai-compatible metadata preserved (#3).

# v1.28.0

- Include upstream Image Saver updates through v1.27.1, including v1.27.0's AVIF support. This fork maintains its own release versions.

- Add Read Video Metadata to recover reusable saver metadata from MP4/WebM files or a native Load Video output.
- Add Read Image Metadata for PNG/JPEG/WebP/AVIF. Both media readers output only METADATA; use the shared expander for individual fields.
- Add Read Image Saver Metadata to expose individual prompts, seed, steps, CFG, sampler, scheduler, dimensions, and other saved fields.
- Add a Video Upscaling — Preserve or Edit Metadata example workflow with original audio and optional prompt/settings changes.
- Use one hashes output for all recovered hashes, Civitai version IDs/AIRs and weights; extend additional_hashes to accept the same comma-separated format.
- Preserve direct resource IDs/AIRs without Civitai lookups, deduplicate matching versions, and allow a new prompt/settings to be saved with carried resources.
- Retain unresolved hash weights in saved parameters for later reads and reuse.
- Preserve original generation tags and resource versions through native VIDEO and VHS postprocessing, while keeping the processing workflow separately.
- Show an actionable warning popup for files without generation metadata and block dependent nodes without a traceback.
- Support older V3 node schemas that do not expose the intermediate UI option.
- Keep the native video saver compatible with older encoders that do not accept a CRF option.
- Civitai lookups can no longer prevent an image from being saved: network errors and unreadable or unexpected `.civitai.info` files now fall back to the plain hashes. Requests time out after 15 seconds instead of 5 minutes, and a failed lookup is not retried for an hour instead of on every saved image.
- A folder in the filename (e.g. `%date/img`) is now created instead of failing, existing files in it are no longer overwritten, and the UI preview shows the right image.
- Cached Civitai info for manually added hashes always stays in `models/image-saver`, even if Civitai reports a file name containing a path.
- Civitai Hash Fetcher: fixed the output becoming a single character when the node ran again with the same inputs.
- README: AVIF output and how to check and upgrade Pillow for it.
- Add `avif` output to Image Saver and Image Saver Simple (#141). Stores the A1111 parameters (EXIF `UserComment`) and the workflow/prompt (EXIF `Make`/`Model`, same layout as ComfyUI's native Save Image (Advanced)), so the file can be dragged back into ComfyUI. Quality comes from `quality_jpeg_or_webp`; alpha is preserved. Needs Pillow >= 11.2 built with AVIF support.

# v1.27.1

- Clarify that compatible native VIDEO and VHS outputs can be uploaded directly to Civitai without the browser extension.
- Add native-upload instructions and explain which enriched VHS file to upload, with the extension retained as an optional fallback.

# v1.27.0

- Add a compact metadata graph that Civitai's native MP4/WebM upload reader can parse, based on ComplexRobot's contribution in PR #2.
- Support resource version IDs without AIR strings and cached entries without resource types; retain model/LoRA filenames when lookup data is unavailable.
- Preserve the original execution graph in `prompt_original`, the UI workflow in `workflow`, and the existing A1111/hash tags.
- Add real MP4/WebM compatibility checks using Civitai's metadata parser and document native upload as the default path, with the extension available as a fallback.

# Maintained fork additions

- Add Civitai-compatible metadata saving for native ComfyUI VIDEO (including audio) and VideoHelperSuite outputs.
- Preserve the raw scheduler as `Schedule type` in generation parameters.
- Add an example workflow covering both native VIDEO and VideoHelperSuite routes.
- Rebrand the maintained fork as ComfyUI Video Saver while preserving the inherited image features and existing node identifiers for workflow compatibility.

# v1.26.1

- "Civitai resources" metadata: always include `modelVersionId`, add the resource `type` (as named by Civitai), and rename `versionName` to `modelVersionName`, so tools other than Civitai (e.g. Stability Matrix) can recognize the model and LoRAs (#140).

# v1.26.0

- Add "Time String Generator" node: outputs the current timestamp as a string, re-running every queue execution (via `IS_CHANGED`) so it can feed a shared, always-fresh value into multiple Saver nodes' `label` input.

# v1.25.2

- Replace "VAE Encode (Individual Images)" with "VAE Force Individual Images": outputs a patched VAE instead of encoding directly, so the fix also applies to nodes that encode internally (e.g. Ultimate SD Upscale), not just a dedicated encode node.

# v1.25.1

- Add "VAE Encode (Individual Images)": handle images only.

# v1.25.0

- Add "VAE Encode (Individual Images)" node: lets 3D/video VAEs (e.g. Qwen Image) encode a batch of images as separate images instead of truncating them into video frames, working around https://github.com/Comfy-Org/ComfyUI/issues/14039.
- Add `label` input and `%label` filename/path variable to Image Saver and Image Saver Simple: a plain string independent of the metadata `custom` field.

# v1.24.1

- Fix a path-traversal issue where `path`/`filename` could write image and workflow-JSON output outside ComfyUI's output directory.

# v1.24.0

- Add rng artist/tag picker.
- Add EmptyLatent node.

# v1.23.0

 - Introduce an optional Pipe architecture to streamline metadata management and reduce wire clutter in complex, multi-stage workflows. See examples in the examples directory.
 - Support zero-padded counter format.

# v1.22.0

- Change `steps` minimum to zero so Civitai skips it.
- Add random tag picker node
- Cleaner naming for batch saves bugfix

# v1.21.0

- Cleaner naming for batch saves.
- Allow custom time_format via prompt parameters in image saver.

# v1.20.0

- Add RandomShapeGenerator

# v1.19.0

- Bring sampler/scheduler selectors back.

# v1.18.0

- Add WorkflowInputValue node to retrieve input values from nodes in workflow.

# v1.17.0

- BREAKING CHANGE: sampler/scheduler loaders are removed. Instead AnyToString node is added to help convert sampler/scheduler types to string, which works with native loaders. Besides loader nodes removal, Input Parameters has to be recreated and reconnected with the saver node(s). Check example workflow for reference.

# v1.16.0

- Improved Civitai Hash Fetcher search reliability with smart matching and fallbacks
- Added NSFW model search support
- Fixed Civitai Hash Fetcher caching bug
- Refactored file matching with multi-level fallback strategy
- Added GGUF model format support
- Case-insensitive extension check for checkpoints
- Skip resources with missing hashes

# v1.15.2

- Bugfix: sanitize filename only, without the path

# v1.15.1

- Bugfix: Add missing parameter
- Bugfix: Don't sanitize slashes in filenames

# v1.15.0

- Allow custom info to be added to metadata, inserted into the a111 string between clip skip and model hash
- Sanitize filenames
- Fixed timeout exception to prevent network timeout crashes

# v1.14.2

- Update list of schedulers

# v1.14.1

- Expose ConditioningConcatOptional utility

# v1.14.0

- Add ConditioningConcatOptional utility

# v1.13.1

- Fix parameter name mismatch

# v1.13.0

- Add support for Efficiency node pack's schedulers

# v1.12.0

- Schedulers list for KSampler (inspire) has been updated.
- BREAKING CHANGE: To avoid confusion, following nodes have been renamed:
    SchedulerSelector -> SchedulerSelectorInspire
    SchedulerSelectorComfy -> SchedulerSelector
    SchedulerToString -> SchedulerInspireToString
    SchedulerComfyToString -> SchedulerToString

# v1.11.1

- Place preview switch at the end

# v1.11.0

- Allow disabling the previews

# v1.10.1

- Fix regression with path handling

# v1.10.0

- Provide 'Image Saver Simple' & 'Image Saver Metadata' that can be used together, separating metadata node from image saver node
- `scheduler` input has been renamed to `scheduler_name`

# v1.9.2

- Do not override proxy settings of requests.get

# v1.9.1

- Bugfix: handle network connection error for civitai

# v1.9.0

- Allow multiple comma-separated model names
- Add debug a111_params output

# v1.8.0

- Allow workflow embed for all file formats.
- Added optional version field for Civitai Hash Fetcher.
- Added InputParameters node to simplify common KSampler parameters input.

# v1.7.0

- Add hash output for optional chaining of additional hashes.
- Add tests for image saving.
- Fix f-string failure.

# v1.6.0

- Add Civitai download option for LoRA weight saving (#68).
- Add easy_remix option for stripping LoRAs from prompt (#68).
- Add width/height filename variables (#67).
- Add progress bar for sha256 calculation (#70).
- Add "jpg" extension to the list for more control over the target filename (#69).

# v1.5.2

- Reverted experimental webp support for the moment. Needs more testing.
- Fix putting "prompt" into JPEGs.

# v1.5.1

- Fix workflow storage in lossless webp

# v1.5.0

- New lines are no longer removed from prompts.
- Added Civitai Hash Fetcher node that can retrieve a ressource hash from civitai based on its name.
- Added an "aditional hashes" input that accepts a comma separated list of resource hahes that will be stored in the image metadata.
- Experimental support for storing workflow in webp.

# v1.4.0

- Add UNETLoaderWithName
- Also check the unet directory (if not found in checkpoints) when calculating model hash
- Add tooltips
- Image Saver: Add clip skip parameter
- Adds the suffix _0x to the file name if a file with that name already exists (#40)
- Remove strip_a1111_params option
- Bugfix: Fixing the outputs names of SchedulerToString, SchedulerComfyToString and SamplerToString nodes

# v1.3.0

- Saver node: converted sampler input to string
- SamplerSelector node: output sampler name also as a string
- Add SamplerToString util node
- Fixed converter nodes
- Change min value for widgets with fixed steps

# v1.2.1

- Update Impact Pack scheduler list

# v1.2.0

- Add option to strip positive/negative prompt from the a1111 parameters comment (hashes for loras/embeddings are still always added)
- Add option for embedding prompt/workflow in PNG
- Add 'AYS SDXL', 'AYS SD1' and 'AYS SVD' to scheduler selectors
- added dpmpp_3m_sde sampler
- added exponential scheduler
- Fix suffix for batches
- Save json for each image in batch
- Allow to leave modelname empty

# v1.1.0

-  Fix extension check in full_lora_path_for
-  add 'save_workflow_as_json', which allows saving an additional file with the json workflow included

# v1.0.0

- **BREAKING CHANGE**: Convert CheckpointSelector to CheckpointLoaderWithName (571fcfa319438a32e051f90b32827363bccbd2ef). Fixes 2 issues:
    - oversized search fields (https://github.com/giriss/comfy-image-saver/issues/5)
    - selector breaking when model files are added/removed at runtime
- Try to find loras with incomplete paths (002471d95078d8b2858afc92bc4589c8c4e8d459):
    - `<lora:asdf:1.2>` will be found and hashed if the actual location is `<lora:subdirectory/asdf:1.2>`
- Update default filename pattern from `%time_%seed` to `%time_%basemodelname_%seed` (72f17f0a4e97a7c402806cc21e9f564a5209073d)
- Include embedding, lora and model information in the metadata in civitai format (https://github.com/alexopus/ComfyUI-Image-Saver/pull/2)
- Rename all nodes to avoid conflicts with the forked repo
- Make PNG optimization optional and off by default (c760e50b62701af3d44edfb69d3776965a645406)
- Calculate model hash only if there is no calculated one on disk already. Store on disk after calculation (96df2c9c74c089a8cca811ccf7aaa72f68faf9db)
- Fix civitai sampler/scheduler name (af4eec9bc1cc55643c0df14aaf3a446fbbc3d86d)
- Fix metadata format according to https://github.com/AUTOMATIC1111/stable-diffusion-webui/blob/5ef669de080814067961f28357256e8fe27544f4/modules/processing.py#L673 (https://github.com/giriss/comfy-image-saver/pull/11)
- Add input `denoise` (https://github.com/Danand/comfy-image-saver/commit/37fc8903e05c0d70a7b7cfb3a4bcc51f4f464637)
- Add resolving of more placeholders for file names (https://github.com/giriss/comfy-image-saver/pull/16)
    - `%sampler_name`
    - `%steps`
    - `%cfg`
    - `%scheduler`
    - `%basemodelname`


Changes since the fork from https://github.com/giriss/comfy-image-saver.
