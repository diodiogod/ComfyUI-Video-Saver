"""Load an image or native video and preview its saved generation metadata."""
import asyncio
import json
import os
from typing import Any

import folder_paths
from comfy_execution.graph_utils import ExecutionBlocker
from nodes import LoadImage

from .nodes import Metadata
from .saver.image_metadata import ImageMetadata, display_rows, metadata_for_display
from .saver.metadata_reader import VIDEO_EXTENSIONS, MissingGenerationMetadata, metadata_fields, read_image_tags, read_resource_records, read_video_tags
from .saver.metadata_resources import references_from_settings
from .saver.resource_refs import export_resource_references
from .utils_civitai import CIVITAI_SAMPLER_MAP

try:
    from comfy.samplers import KSampler
    SCHEDULERS: list[str] = list(KSampler.SCHEDULERS)
except Exception:  # outside ComfyUI (tests)
    SCHEDULERS = ["normal", "karras", "exponential", "sgm_uniform", "simple", "ddim_uniform", "beta", "linear_quadratic", "kl_optimal"]

# "DPM++ 2M" -> "dpmpp_2m" (for duplicates like UniPC the last entry wins, which is fine)
COMFY_SAMPLER_NAMES = {display: name for name, display in CIVITAI_SAMPLER_MAP.items()}
NO_MEDIA = "(select a file or connect VIDEO)"


def split_sampler(sampler: str, scheduler: str = "") -> tuple[str, str]:
    """Undo get_civitai_sampler_name: "DPM++ 2M Karras" -> ("dpmpp_2m", "karras"), "foo_beta" -> ("foo", "beta").
    `scheduler` is a separate "Schedule type"/"Scheduler" value, if the source has one."""
    scheduler = scheduler.strip().lower()
    scheduler = scheduler if scheduler in SCHEDULERS else ""
    sampler = sampler.strip()
    for suffix in ("Karras", "Exponential"):
        if sampler.endswith(f" {suffix}") and sampler[:-len(suffix) - 1] in COMFY_SAMPLER_NAMES:
            return COMFY_SAMPLER_NAMES[sampler[:-len(suffix) - 1]], scheduler or suffix.lower()
    if sampler in COMFY_SAMPLER_NAMES:
        return COMFY_SAMPLER_NAMES[sampler], scheduler or "normal"
    if not scheduler:
        for candidate in sorted(SCHEDULERS, key=len, reverse=True):
            if sampler.endswith(f"_{candidate}"):
                return sampler[:-len(candidate) - 1], candidate
    return sampler, scheduler or "normal"


def _number(value: Any, kind: type, default):
    try:
        return kind(value)
    except (TypeError, ValueError, OverflowError):
        return default


def metadata_from_tags(tags, width, height) -> Metadata:
    fields = metadata_fields(tags, width, height)
    name = fields["sampler_name"]
    for sampler, display in CIVITAI_SAMPLER_MAP.items():
        if name == display or name in (f"{display} Karras", f"{display} Exponential"):
            fields["sampler_name"] = sampler
            if name.endswith(" Karras"):
                fields["scheduler_name"] = "karras"
            elif name.endswith(" Exponential"):
                fields["scheduler_name"] = "exponential"
            break
    return Metadata(**fields)


def read_image_saver_metadata(path: str) -> Metadata:
    tags, width, height = read_image_tags(path)
    metadata = metadata_for_display(tags, width, height)
    if metadata.source == "none":
        return metadata_from_tags(tags, width, height)
    settings = metadata.settings
    resources = read_resource_records(tags)
    if resources and not tags.get("civitaiResources"):
        tags["civitaiResources"] = json.dumps(resources, ensure_ascii=False)
    sampler_name, scheduler_name = split_sampler(str(settings.get("Sampler", "")),
                                                 str(settings.get("Schedule type", settings.get("Scheduler", ""))))
    size = str(settings.get("Size", ""))
    width, _, height = size.partition("x")
    modelname = str(settings.get("Model", ""))
    return Metadata(
        modelname=modelname,
        positive=metadata.positive,
        negative=metadata.negative,
        width=_number(width, int, metadata.width),
        height=_number(height, int, metadata.height),
        seed=_number(settings.get("Seed"), int, 0),
        steps=_number(settings.get("Steps"), int, 20),
        cfg=_number(settings.get("CFG scale"), float, 7.0),
        sampler_name=sampler_name,
        scheduler_name=scheduler_name,
        denoise=_number(settings.get("Denoising strength"), float, 1.0),
        clip_skip=_number(settings.get("Clip skip"), int, 0),
        custom="",
        additional_hashes="",
        ckpt_path="",
        # Written unchanged by the savers, so a re-saved image keeps the original parameters and resources
        a111_params=metadata.parameters if metadata.source == "parameters" else "",
        final_hashes=export_resource_references(resources, references_from_settings(settings)),
        source_metadata_tags=tags,
    )


def metadata_warning(filename: str, metadata: ImageMetadata) -> str:
    if metadata.source == "parameters":
        return ""
    if metadata.source == "workflow":
        return "No A1111 parameters in this file. The displayed values come from its embedded ComfyUI workflow."
    if metadata.source == "tags":
        return "Connect metadata directly to a saver to preserve this file's embedded tags."
    warning = "No generation metadata was found. Use a source saved with metadata enabled."
    if os.path.basename(filename.split(" [")[0]).startswith("clipspace-"):
        warning += " It is a copy made by the mask editor, which doesn't keep the original's metadata."
    return warning


class LoadImageWithMetadata:
    @classmethod
    def INPUT_TYPES(cls) -> dict[str, Any]:
        images, options = LoadImage.INPUT_TYPES()["required"]["image"]
        with os.scandir(folder_paths.get_input_directory()) as files:
            videos = [file.name for file in files
                      if file.is_file() and os.path.splitext(file.name)[1].lower() in VIDEO_EXTENSIONS]
        return {
            "required": {"image": (sorted([*images, *videos]) or [NO_MEDIA], {
                **options, "tooltip": "Select or upload an image, MP4, or WebM. A connected VIDEO takes priority.",
            })},
            "optional": {"video": ("VIDEO", {
                "tooltip": "Pass through an existing video and read its saved metadata instead of using the file picker.",
            })},
        }

    # Keep the original type ID, widget name, and output indexes for saved workflows.
    RETURN_TYPES = ("IMAGE", "MASK", "METADATA", "STRING", "STRING", "VIDEO")
    RETURN_NAMES = ("image", "mask", "metadata", "positive", "negative", "video")
    OUTPUT_TOOLTIPS = (
        "image pixels when an image is selected",
        "alpha mask when an image is selected",
        "generation metadata for Edit Metadata or an Image Saver node",
        "positive prompt",
        "negative prompt",
        "native VIDEO with audio from the selected file or connected video",
    )
    FUNCTION = "load_image"
    CATEGORY = "ImageSaver"
    HAS_INTERMEDIATE_OUTPUT = True
    DESCRIPTION = ("Load an image or MP4/WebM, or connect an existing VIDEO to read its metadata. "
                   "Images provide IMAGE and MASK. Videos provide native VIDEO with audio. "
                   "Connect METADATA to Edit Metadata or a saver.")
    SEARCH_ALIASES = ["load image metadata", "load video metadata", "read image metadata", "read video metadata", "image prompt reader",
                      "load generation parameters"]

    def load_image(self, image: str, video=None):
        blocked = ExecutionBlocker(None)
        if video is None:
            path = folder_paths.get_annotated_filepath(image)
            if os.path.splitext(path)[1].lower() in VIDEO_EXTENSIONS:
                from comfy_api.latest import InputImpl

                video = InputImpl.VideoFromFile(metadata_path(image))
        if video is not None:
            try:
                metadata = metadata_from_tags(*read_video_tags(video.get_stream_source()))
            except MissingGenerationMetadata as error:
                return {"result": (blocked, blocked, blocked, "", "", video),
                        "ui": {"metadata_warning": [str(error)]}}
            return (blocked, blocked, metadata, metadata.positive, metadata.negative, video)

        pixels, mask = LoadImage().load_image(image)
        try:
            metadata = read_image_saver_metadata(path)
        except MissingGenerationMetadata:
            return {"result": (pixels, mask, blocked, "", "", blocked),
                    "ui": {"metadata_warning": [metadata_warning(image, ImageMetadata())]}}
        return (pixels, mask, metadata, metadata.positive, metadata.negative, blocked)

    @classmethod
    def IS_CHANGED(cls, image: str, **inputs):
        # ComfyUI fingerprints connected nodes separately and passes their inputs as None here.
        if "video" in inputs:
            return None
        path = folder_paths.get_annotated_filepath(image)
        if os.path.splitext(path)[1].lower() in VIDEO_EXTENSIONS:
            stat = os.stat(metadata_path(image))
            return stat.st_mtime_ns, stat.st_size
        return LoadImage.IS_CHANGED(image)

    @classmethod
    def VALIDATE_INPUTS(cls, image: str, **inputs):
        if "video" in inputs:
            return True
        if image == NO_MEDIA:
            return "Select an image or video file, or connect a VIDEO input."
        if os.path.splitext(folder_paths.get_annotated_filepath(image))[1].lower() in VIDEO_EXTENSIONS:
            try:
                metadata_path(image)
            except (ValueError, FileNotFoundError):
                return f"Invalid video file: {image}"
            return True
        return LoadImage.VALIDATE_INPUTS(image)


def _allowed_roots() -> list[str]:
    roots = []
    for getter in ("get_input_directory", "get_output_directory", "get_temp_directory"):
        get_dir = getattr(folder_paths, getter, None)
        if get_dir is not None:
            roots.append(os.path.realpath(get_dir()))
    return roots


def metadata_path(filename: str) -> str:
    path = os.path.realpath(folder_paths.get_annotated_filepath(filename))
    if not any(os.path.commonpath([root, path]) == root for root in _allowed_roots() if os.path.splitdrive(root)[0] == os.path.splitdrive(path)[0]):
        raise ValueError("invalid path")
    if not os.path.isfile(path):
        raise FileNotFoundError("file not found")
    return path


def metadata_response(filename: str) -> tuple[int, dict[str, Any]]:
    """Response for the frontend's live preview: (HTTP status, JSON body)."""
    if not filename:
        return 400, {"error": "missing filename"}
    try:
        path = metadata_path(filename)
    except ValueError:
        return 403, {"error": "invalid path"}
    except FileNotFoundError:
        return 404, {"error": "file not found"}
    if os.path.splitext(path)[1].lower() in VIDEO_EXTENSIONS:
        try:
            tags, width, height = read_video_tags(path)
            metadata = metadata_for_display(tags, width, height)
            resources = [record for record in read_resource_records(tags) if "modelVersionId" in record or "air" in record]
            if resources:
                metadata.settings["Civitai resources"] = resources
            if metadata.source == "none" and resources:
                metadata.source = "resources"
            warning = "" if metadata.source == "parameters" else (
                "This video has no A1111 parameters. Connect metadata directly to a saver to preserve its original tags."
            )
            return 200, {"source": metadata.source, "parameters": metadata.parameters,
                    "rows": display_rows(metadata, "Video size"), "warning": warning}
        except MissingGenerationMetadata as error:
            return 200, {"source": "none", "parameters": "", "rows": [], "warning": str(error)}
        except (ValueError, OSError) as error:
            return 200, {"source": "none", "parameters": "", "rows": [], "warning": f"Could not read the video: {error}"}
    try:
        tags, width, height = read_image_tags(path)
        metadata = metadata_for_display(tags, width, height)
        resources = [record for record in read_resource_records(tags) if "modelVersionId" in record or "air" in record]
        if resources:
            metadata.settings["Civitai resources"] = resources
        if metadata.source == "none":
            metadata.source = "tags"
    except MissingGenerationMetadata:
        return 200, {"source": "none", "parameters": "", "rows": [], "warning": metadata_warning(filename, ImageMetadata())}
    except Exception as e:
        return 200, {"source": "none", "parameters": "", "rows": [], "warning": f"Could not read the file: {type(e).__name__}: {e}"}
    return 200, {
        "source": metadata.source,
        "parameters": metadata.parameters,
        "rows": display_rows(metadata) if metadata.source != "none" else [],
        "warning": metadata_warning(filename, metadata),
    }


try:
    from aiohttp import web
    from server import PromptServer
except ImportError:  # outside ComfyUI (tests)
    PromptServer = None

if PromptServer is not None and getattr(PromptServer, "instance", None) is not None:
    @PromptServer.instance.routes.get("/image_saver/image_metadata")
    async def image_metadata_route(request):
        status, body = await asyncio.to_thread(metadata_response, request.rel_url.query.get("filename", ""))
        return web.json_response(body, status=status)
