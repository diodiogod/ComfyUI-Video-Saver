import json
import subprocess
import sys
from copy import deepcopy
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import av
import pytest

from .video import (
    build_video_metadata,
    embed_video_metadata,
    native_video_metadata,
    select_vhs_video_file,
    unpack_vhs_filenames,
)


def video_metadata(resources=None, **overrides):
    values = dict(
        modelname="fallback.safetensors", positive="ABCD positive", negative="negative",
        width=832, height=480, seed=42, steps=20, cfg=5.5,
        sampler_name="dpmpp_2m", scheduler_name="karras", denoise=0.75,
        a111_params='ABCD positive\nNegative prompt: negative\nSteps: 20, Hashes: {"model":"ABCDEF1234"}',
    )
    if resources is not None:
        values["a111_params"] += ", Civitai resources: " + json.dumps(resources)
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("resources", [None, [], [{"modelVersionId": 23}], [{"air": "broken", "modelVersionId": 23}]])
def test_parameters_without_graph(resources):
    metadata = video_metadata(resources)
    original = deepcopy(vars(metadata))
    tags = build_video_metadata(metadata, None, None)
    assert not {"prompt", "workflow", "prompt_original"} & tags.keys()
    assert vars(metadata) == original
    if resources:
        assert json.loads(tags["civitaiResources"]) == [{"modelVersionId": 23}]
        assert "broken" not in tags["parameters"]
    else:
        assert tags["parameters"] == metadata.a111_params + ", Denoising strength: 0.75"


def test_restore_real_prompt_from_legacy_file():
    graph = '{"5":{"class_type":"CustomSampler","inputs":{}}}'
    source = {"prompt": "{}", "prompt_original": graph}
    tags = build_video_metadata(SimpleNamespace(source_metadata_tags=source), {}, {})
    assert tags["prompt"] == graph
    assert "prompt_original" not in tags
    assert source["prompt"] == "{}"


def test_no_explicit_metadata_preserves_original_prompt():
    original = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "original"}}}
    tags = build_video_metadata(None, original, {"workflow": {"nodes": []}})
    assert json.loads(tags["prompt"]) == original
    assert "prompt_original" not in tags


def test_build_video_metadata_preserves_civitai_contract():
    metadata = SimpleNamespace(
        a111_params=(
            "positive\nNegative prompt: negative\n"
            "Steps: 12, Hashes: {\"model\":\"ABCDEF1234\"}, "
            "Civitai resources: [{\"modelVersionId\":123,\"type\":\"checkpoint\"}]"
        )
    )
    tags = build_video_metadata(
        metadata,
        {"1": {"class_type": "KSampler"}},
        {"workflow": {"nodes": []}},
    )

    assert tags["parameters"] == metadata.a111_params
    assert json.loads(tags["prompt"])["1"]["class_type"] == "KSampler"
    assert json.loads(tags["workflow"]) == {"nodes": []}
    assert json.loads(tags["civitaiResources"])[0]["modelVersionId"] == 123
    assert json.loads(tags["extraMetadata"])["civitaiResources"][0]["type"] == "checkpoint"


def test_unpack_vhs_filenames():
    assert unpack_vhs_filenames((False, ["one.mp4", "two.webm"])) == (False, ["one.mp4", "two.webm"])
    assert unpack_vhs_filenames(["one.mp4"]) == (True, ["one.mp4"])


def test_select_vhs_video_file_ignores_metadata_png():
    files = ["AnimateDiff_00001.png", "AnimateDiff_00001.mp4"]
    assert select_vhs_video_file(files) == "AnimateDiff_00001.mp4"


def test_select_vhs_video_file_prefers_audio_muxed_output():
    files = [
        "AnimateDiff_00001.png",
        "AnimateDiff_00001.mp4",
        "AnimateDiff_00001-audio.mp4",
    ]
    assert select_vhs_video_file(files) == "AnimateDiff_00001-audio.mp4"


def test_select_vhs_video_file_rejects_image_formats_clearly():
    with pytest.raises(ValueError, match="no MP4 or WebM"):
        select_vhs_video_file(["AnimateDiff_00001.png", "AnimateDiff_00001.gif"])


def test_native_video_metadata_avoids_double_serializing_parameters():
    tags = {
        "parameters": "positive\nNegative prompt: negative",
        "prompt": '{"1":{"class_type":"KSampler"}}',
        "civitaiResources": '[{"modelVersionId":123}]',
    }

    native = native_video_metadata(tags)

    assert "parameters" not in native
    assert native["prompt"] == {"1": {"class_type": "KSampler"}}
    assert native["civitaiResources"] == [{"modelVersionId": 123}]


@pytest.fixture(params=[("mp4", "libx264"), ("webm", "libvpx-vp9"), ("mp4", "libx265")],
                ids=["h264-aac", "vp9-opus", "hevc-aac"])
def source_video(tmp_path, request):
    extension, video_codec = request.param
    source = tmp_path / f"source.{extension}"
    with av.open(str(source), "w") as container:
        video = container.add_stream(video_codec, rate=25)
        video.width = video.height = 16
        video.pix_fmt = "yuv420p"
        if video_codec == "libx265":
            video.codec_context.codec_tag = "hvc1"
            video.options = {"x265-params": "log-level=error:pools=none"}
        audio_streams = []
        for language in ("eng", "por"):
            audio = container.add_stream("aac" if extension == "mp4" else "libopus", rate=48000)
            audio.layout = "mono"
            audio.metadata["language"] = language
            audio.disposition = 1 if language == "eng" else 0
            audio_streams.append(audio)
        for index in range(8):
            frame = av.VideoFrame(16, 16, "yuv420p")
            for plane in frame.planes:
                plane.update(bytes([index * 16]) * plane.buffer_size)
            frame.pts = index
            frame.time_base = Fraction(1, 25)
            container.mux(video.encode(frame))
        container.mux(video.encode())
        samples = 1024 if extension == "mp4" else 960
        for audio in audio_streams:
            for index in range(16):
                frame = av.AudioFrame(format="fltp" if extension == "mp4" else "flt", layout="mono", samples=samples)
                for plane in frame.planes:
                    plane.update(bytes(plane.buffer_size))
                frame.sample_rate = 48000
                frame.pts = index * samples
                frame.time_base = Fraction(1, 48000)
                container.mux(audio.encode(frame))
            container.mux(audio.encode())
    return source


def stream_packets(path):
    with av.open(str(path)) as container:
        streams = [(stream.type, stream.codec_context.name, stream.codec_context.codec_tag,
                    stream.metadata.get("language"), stream.disposition,
                    stream.average_rate if stream.type == "video" else None) for stream in container.streams]
        packets = [[] for stream in container.streams]
        for packet in container.demux():
            if packet.size:
                packets[packet.stream.index].append((
                    bytes(packet),
                    packet.pts * packet.time_base if packet.pts is not None else None,
                    packet.dts * packet.time_base if packet.dts is not None else None,
                ))
        # Older PyAV can omit WebM packet-duration hints after remuxing.
        # Compare presentation timestamps and the actual container duration.
        return container.duration, streams, packets


@pytest.mark.parametrize("overwrite", [False, True])
def test_embed_video_metadata_without_ffmpeg(source_video, overwrite, monkeypatch):
    original_bytes = source_video.read_bytes()
    original_streams = stream_packets(source_video)
    tags = build_video_metadata(video_metadata(), {"1": {"class_type": "Original"}}, {"workflow": {"nodes": []}})
    tags["parameters"] = '景色 café = ; # \\ "quoted"\nNegative prompt: negative\nSteps: 20'
    monkeypatch.setenv("PATH", "")
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: pytest.fail("Metadata writing launched an executable"))

    output = Path(embed_video_metadata(source_video, tags, overwrite=overwrite))

    assert stream_packets(output) == original_streams
    with av.open(str(output)) as container:
        actual = {key.lower(): value for key, value in container.metadata.items()}
        for key, value in tags.items():
            assert actual[key.lower()] == value
    if overwrite:
        assert output == source_video
        assert list(source_video.parent.iterdir()) == [source_video]
    else:
        assert output == source_video.with_stem("source_civitai")
        assert source_video.read_bytes() == original_bytes


def test_embed_video_metadata_failure_preserves_original(source_video, monkeypatch):
    original_bytes = source_video.read_bytes()
    open_container = av.open

    def fail_mux(*args, **kwargs):
        raise av.error.InvalidDataError(1094995529, "Invalid data")

    @contextmanager
    def open_with_failing_mux(path, mode="r", **kwargs):
        with open_container(path, mode=mode, **kwargs) as container:
            if mode == "w":
                yield SimpleNamespace(metadata=container.metadata,
                                      add_stream_from_template=container.add_stream_from_template,
                                      mux=fail_mux)
            else:
                yield container

    monkeypatch.setattr(av, "open", open_with_failing_mux)
    with pytest.raises(RuntimeError, match="Could not write video metadata"):
        embed_video_metadata(source_video, {"parameters": "positive"}, overwrite=True)
    assert source_video.read_bytes() == original_bytes
    assert list(source_video.parent.iterdir()) == [source_video]
