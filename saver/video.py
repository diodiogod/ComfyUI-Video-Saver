"""Video metadata helpers for Civitai-compatible Image Saver output."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable

import av

from .resource_refs import resource_from_identifier, positive_id
from .image_metadata import parse_parameters


MAX_METADATA_VALUE_BYTES = 2 * 1024 * 1024


def extract_json_after(text: str, marker: str) -> Any | None:
    """Decode the first JSON value following ``marker``."""
    if not text:
        return None

    marker_position = text.lower().find(marker.lower())
    if marker_position < 0:
        return None

    payload = text[marker_position + len(marker):].lstrip()
    try:
        value, _ = json.JSONDecoder().raw_decode(payload)
        return value
    except json.JSONDecodeError:
        return None


def _json_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def native_video_metadata(tags: dict[str, str]) -> dict[str, Any]:
    """Convert our container tags to values accepted by native VIDEO.

    The native component encoder JSON-serializes every metadata value itself.
    ``parameters`` is deliberately omitted here because it is an A1111 text
    field and must be written as a raw container tag by the lossless remux
    performed after the native encoder finishes.
    """
    native: dict[str, Any] = {}
    for key, value in tags.items():
        if key == "parameters":
            continue
        try:
            native[key] = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            native[key] = value
    return native


def build_video_metadata(
    metadata: Any | None,
    prompt: dict[str, Any] | None,
    extra_pnginfo: dict[str, Any] | None,
) -> dict[str, str]:
    """Store A1111 parameters alongside the unmodified ComfyUI graph when enabled."""
    source_tags = getattr(metadata, "source_metadata_tags", None)
    if source_tags is not None:
        tags = dict(source_tags)
        # Older releases stored the real execution graph separately.
        if "prompt_original" in tags:
            tags["prompt"] = tags.pop("prompt_original")
        if extra_pnginfo is not None:
            for key, value in extra_pnginfo.items():
                if key == "workflow":
                    if tags.get("workflow") and tags["workflow"] != "{}":
                        tags.setdefault("workflow_original", tags["workflow"])
                    tags["workflow"] = _json_value(value)
                elif key not in tags:
                    tags[str(key)] = _json_value(value)
        if prompt is not None:
            tags["prompt_postprocess"] = _json_value(prompt)
        if prompt is None and extra_pnginfo is None:
            for key in ("workflow", "workflow_original", "prompt", "prompt_postprocess"):
                tags.pop(key, None)
        return _check_metadata_size(tags)

    tags: dict[str, str] = {}

    parameters = getattr(metadata, "a111_params", "") if metadata is not None else ""
    denoise = getattr(metadata, "denoise", 1.0)
    if parameters and denoise != 1.0 and "Denoising strength:" not in parameters:
        parameters += f", Denoising strength: {denoise}"
    resources = extract_json_after(parameters, "Civitai resources:")
    if isinstance(resources, list):
        # One malformed AIR makes Civitai reject the entire parameter block.
        changed = False
        for record in resources:
            if not isinstance(record, dict) or "air" not in record:
                continue
            version = positive_id(record.get("modelVersionId"))
            air = record["air"]
            parsed = resource_from_identifier(air) if isinstance(air, str) else None
            if version and (not parsed or "air" not in parsed or parsed["modelVersionId"] != version):
                del record["air"]
                changed = True
        if changed:
            start = parameters.lower().index("civitai resources:") + len("Civitai resources:")
            tail = parameters[start:].lstrip()
            _, end = json.JSONDecoder().raw_decode(tail)
            parameters = parameters[:start] + " " + _json_value(resources) + tail[end:]
    if parameters:
        tags["parameters"] = parameters

    extra = dict(extra_pnginfo or {})
    for key, value in extra.items():
        tags[str(key)] = _json_value(value)

    if prompt is not None:
        tags["prompt"] = _json_value(prompt)

    if resources is not None:
        serialized_resources = _json_value(resources)
        tags["civitaiResources"] = serialized_resources

        # Keep a structured fallback for readers that accept extraMetadata.
        extra_metadata = None
        if "extraMetadata" in tags:
            try:
                extra_metadata = json.loads(tags["extraMetadata"])
            except json.JSONDecodeError:
                pass
        if isinstance(extra_metadata, dict):
            extra_metadata.setdefault("civitaiResources", resources)
            tags["extraMetadata"] = _json_value(extra_metadata)
        elif "extraMetadata" not in tags:
            tags["extraMetadata"] = _json_value({"civitaiResources": resources})

    return _check_metadata_size(tags)


def _check_metadata_size(tags: dict[str, str]) -> dict[str, str]:
    for key, value in tags.items():
        if len(value.encode("utf-8")) > MAX_METADATA_VALUE_BYTES:
            raise ValueError(f"Video metadata field '{key}' exceeds the 2 MiB safety limit.")
    return tags


def update_edited_generation_tags(original, edited):
    """Synchronize the text and Civitai-facing tags, keeping the source workflow and original prompt."""
    tags = dict(original.source_metadata_tags)
    current = parse_parameters(edited.a111_params)[2]
    records = current.get("Civitai resources", [])
    records = records if isinstance(records, list) else []
    if edited.a111_params:
        tags["parameters"] = edited.a111_params
    else:
        tags.pop("parameters", None)
    # An explicit empty list prevents rediscovery of removed graph resources.
    tags["civitaiResources"] = _json_value(records)
    extra = json.loads(tags.get("extraMetadata") or "{}")
    if isinstance(extra, dict):
        if records:
            extra["civitaiResources"] = records
        else:
            extra.pop("civitaiResources", None)
        if extra:
            tags["extraMetadata"] = _json_value(extra)
        else:
            tags.pop("extraMetadata", None)

    return _check_metadata_size(tags)


def _output_path(source: Path, suffix: str, overwrite: bool) -> Path:
    if overwrite:
        return source

    suffix = suffix or "_civitai"
    candidate = source.with_name(f"{source.stem}{suffix}{source.suffix}")
    counter = 1
    while candidate.exists():
        candidate = source.with_name(f"{source.stem}{suffix}_{counter}{source.suffix}")
        counter += 1
    return candidate


def embed_video_metadata(
    source: str | os.PathLike[str],
    tags: dict[str, str],
    suffix: str = "_civitai",
    overwrite: bool = False,
) -> str:
    """Copy a video while adding container metadata, preserving all streams."""
    source_path = Path(source)
    if not source_path.is_file():
        raise FileNotFoundError(f"Video file does not exist: {source_path}")

    extension = source_path.suffix.lower()
    if extension not in {".mp4", ".webm"}:
        raise ValueError(f"Only MP4 and WebM videos are supported, got '{source_path.suffix}'.")

    output_path = _output_path(source_path, suffix, overwrite)
    temporary_output: Path | None = None
    if overwrite:
        temporary_file = tempfile.NamedTemporaryFile(
            prefix=f"{source_path.stem}_",
            suffix=source_path.suffix,
            dir=source_path.parent,
            delete=False,
        )
        temporary_file.close()
        temporary_output = Path(temporary_file.name)
        remux_output = temporary_output
    else:
        remux_output = output_path

    try:
        options = {"movflags": "use_metadata_tags+faststart"} if extension == ".mp4" else {}
        with av.open(str(source_path), mode="r") as source_container:
            with av.open(str(remux_output), mode="w", options=options) as output_container:
                output_container.metadata.update(tags)
                streams = {}
                for stream in source_container.streams:
                    output_stream = output_container.add_stream_from_template(stream, opaque=True)
                    output_stream.metadata.update(stream.metadata)
                    output_stream.disposition = stream.disposition
                    if stream.codec_context is not None:
                        # The container is unchanged; retain tags such as HEVC's hvc1.
                        output_stream.codec_context.codec_tag = stream.codec_context.codec_tag
                    if stream.type == "video" and stream.average_rate is not None:
                        output_stream.codec_context.framerate = stream.average_rate
                    streams[stream.index] = output_stream
                for packet in source_container.demux():
                    if packet.size == 0:
                        continue
                    packet.stream = streams[packet.stream.index]
                    output_container.mux(packet)

        if overwrite and temporary_output is not None:
            os.replace(temporary_output, source_path)
        return str(output_path)
    except av.error.FFmpegError as error:
        raise RuntimeError(f"Could not write video metadata: {error}") from error
    finally:
        if temporary_output is not None and temporary_output.exists():
            temporary_output.unlink()


def unpack_vhs_filenames(value: Any) -> tuple[bool, list[str]]:
    """Accept the tuple returned by VideoHelperSuite's VHS_FILENAMES type."""
    if isinstance(value, tuple) and len(value) == 2:
        save_output, files = value
        if isinstance(files, (list, tuple)):
            return bool(save_output), [os.fspath(item) for item in files]
    if isinstance(value, (list, tuple)):
        return True, [os.fspath(item) for item in value]
    raise TypeError("Expected the VHS_FILENAMES value returned by VideoHelperSuite.")


def select_vhs_video_file(files: Iterable[str]) -> str:
    """Return VHS's most complete supported video output.

    VHS places its metadata PNG first, then the encoded video, and finally an
    audio-muxed video when audio is connected. Its contract defines the last
    entry as the most complete output, so search backward past image artifacts.
    """
    paths = [os.fspath(item) for item in files]
    for path in reversed(paths):
        if Path(path).suffix.lower() in {".mp4", ".webm"}:
            return path

    produced = ", ".join(
        sorted({Path(path).suffix.lower() or "(no extension)" for path in paths})
    )
    detail = f" VHS produced: {produced}." if produced else ""
    raise ValueError(
        "Image Saver Video Metadata found no MP4 or WebM in the VHS output. "
        "Choose a video/* MP4 or WebM format in Video Combine; image/gif and "
        f"image/webp cannot carry this metadata.{detail}"
    )


def pack_vhs_filenames(save_output: bool, files: Iterable[str]) -> tuple[bool, list[str]]:
    return bool(save_output), list(files)
