"""Run with ComfyUI's Python to check the media loader in its real executor.

This uses temporary local files and a captured server, without opening a port.
It is separate from the isolated pytest suites because it imports ComfyUI.
"""
import asyncio
import argparse
import json
import sys
import tempfile
from inspect import signature
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--comfy-root", type=Path, default=REPO.parents[1], help="ComfyUI checkout whose real API/executor to test")
COMFY_ROOT = parser.parse_args().comfy_root.resolve()
sys.path.insert(0, str(COMFY_ROOT))
sys.argv = [sys.argv[0], "--cpu"]

import comfy.options
comfy.options.enable_args_parsing()

import av
import execution
import folder_paths
import nodes
from PIL import Image
from comfy_api.latest import io
from comfy_api.latest import InputImpl
from comfy_extras.nodes_video import LoadVideo


class CaptureServer:
    client_id = "metadata-reader-test"
    last_node_id = None

    def __init__(self):
        self.events = []

    def send_sync(self, event, data, sid=None):
        self.events.append((event, data))


class MetadataSink:
    called = 0
    last_metadata = None
    last_video = None

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"metadata": ("METADATA",)}, "optional": {"video": ("VIDEO",)}}

    RETURN_TYPES = ()
    FUNCTION = "run"
    OUTPUT_NODE = True

    def run(self, metadata, video=None):
        MetadataSink.called += 1
        MetadataSink.last_metadata = metadata
        MetadataSink.last_video = video
        return ()


async def main():
    with tempfile.TemporaryDirectory(prefix="image_saver_metadata_execution_") as temp:
        temp = Path(temp)
        folder_paths.set_input_directory(str(temp))
        Image.new("RGB", (8, 8)).save(temp / "plain.png")
        with av.open(str(temp / "plain.mp4"), "w") as container:
            stream = container.add_stream("libx264", rate=1)
            stream.width = stream.height = 16
            stream.pix_fmt = "yuv420p"
            for packet in stream.encode(av.VideoFrame(16, 16, "yuv420p")):
                container.mux(packet)
            for packet in stream.encode():
                container.mux(packet)

        assert await nodes.load_custom_node(str(REPO))
        assert Path(execution.__file__).resolve().parent == COMFY_ROOT
        assert "Image Saver Read Video Metadata" not in nodes.NODE_CLASS_MAPPINGS
        assert "Image Saver Read Image Metadata" not in nodes.NODE_CLASS_MAPPINGS
        expander = nodes.NODE_CLASS_MAPPINGS["Read Image Saver Metadata"]
        info = expander.GET_NODE_INFO_V1()
        assert info["name"] == "Read Image Saver Metadata"
        assert len(info["output_name"]) == 14
        assert info["output_name"][12:] == ["hashes", "a1111_params"]
        assert "version ID" in info["output_tooltips"][12]
        assert "weights" in info["output_tooltips"][12]
        assert "additional_hashes" in info["output_tooltips"][12]
        loader_id = "Load Image with Metadata (Image Saver)"
        loader = nodes.NODE_CLASS_MAPPINGS[loader_id]
        assert loader.INPUT_TYPES()["optional"]["video"][0] == "VIDEO"
        assert loader.RETURN_TYPES[2] == "METADATA"
        nodes.NODE_CLASS_MAPPINGS["Metadata Test Sink"] = MetadataSink
        nodes.NODE_CLASS_MAPPINGS["LoadVideo"] = LoadVideo
        results = []
        replays_intermediate_ui = "has_intermediate_output" in signature(io.Schema).parameters
        for file in ("plain.mp4", "plain.png"):
            server = CaptureServer()
            runner = execution.PromptExecutor(server, cache_type=execution.CacheType.CLASSIC,
                                             cache_args={"ram": 0, "ram_inactive": 0})
            prompt = {
                "1": {"class_type": loader_id, "inputs": {"image": file}},
                "2": {"class_type": "Metadata Test Sink", "inputs": {"metadata": ["1", 2]}},
            }
            for attempt in range(2):
                run = await runner.execute_async(prompt, f"negative-{file}-{attempt}",
                                           {"client_id": server.client_id}, ["2"])
                assert (run or runner).success, (run or runner).status_messages
                assert MetadataSink.called == 0
                assert not any(event == "execution_error" for event, _ in server.events), server.events
                warnings = [data for event, data in server.events
                            if event == "executed" and (data.get("output") or {}).get("metadata_warning")]
                expected_warnings = attempt + 1 if replays_intermediate_ui else 1
                assert len(warnings) == expected_warnings, server.events
            results.append({"file": file,
                            "warning_emitted": True, "cached_ui_replay_supported": replays_intermediate_ui,
                            "downstream_blocked": True, "execution_errors": 0})

        folder_paths.set_output_directory(str(temp))
        maker = nodes.NODE_CLASS_MAPPINGS["Image Saver Metadata"]()
        module = sys.modules[loader.__module__]
        video_helpers = sys.modules[module.__package__ + ".saver.video"]
        civitai_helpers = sys.modules[module.__package__ + ".utils_civitai"]
        original = maker.get_metadata(positive="Original prompt", negative="old negative", seed_value=42,
            additional_hashes="urn:air:sdxl:checkpoint:civitai:11@101,urn:air:sdxl:lora:civitai:12@102:0.65",
            download_civitai_data=False)[0]
        original_prompt = {"1": {"class_type": "LoraLoaderModelOnly",
                                 "inputs": {"lora_name": "urn:air:sdxl:lora:civitai:12@102", "strength_model": 0.65}}}
        source = video_helpers.embed_video_metadata(
            temp / "plain.mp4", video_helpers.build_video_metadata(original, original_prompt, {"workflow": {"nodes": []}}))
        linked_prompt = {
            "1": {"class_type": "LoadVideo", "inputs": {"file": Path(source).name}},
            "2": {"class_type": loader_id, "inputs": {"image": "missing.png", "video": ["1", 0]}},
            "3": {"class_type": "Metadata Test Sink", "inputs": {"metadata": ["2", 2], "video": ["2", 5]}},
        }
        server = CaptureServer()
        runner = execution.PromptExecutor(server, cache_type=execution.CacheType.CLASSIC,
                                          cache_args={"ram": 0, "ram_inactive": 0})
        valid, error, outputs, invalid_nodes = await execution.validate_prompt("linked-video", linked_prompt, None)
        assert valid and not invalid_nodes, (error, invalid_nodes)
        run = await runner.execute_async(linked_prompt, "linked-video", {"client_id": server.client_id}, outputs)
        assert (run or runner).success, (run or runner).status_messages
        assert MetadataSink.called == 1
        assert Path(MetadataSink.last_video.get_stream_source()).resolve() == Path(source).resolve()
        recovered = MetadataSink.last_metadata
        assert (recovered.positive, recovered.seed) == ("Original prompt", 42)

        loaded = InputImpl.VideoFromFile(source)
        references = expander.execute(recovered).result[12] + ",ExtraLoRA:FEEDBEEF12:0.8"
        original_lookup = civitai_helpers.get_civitai_info
        civitai_helpers.get_civitai_info = lambda path, hash: (
            {"id": 103, "name": "v1", "model": {"name": "Extra LoRA", "type": "LORA"}} if hash == "FEEDBEEF12" else None
        )
        try:
            updated = maker.get_metadata(positive="New upscale prompt", negative="new negative", seed_value=99, steps=12,
                additional_hashes=references, download_civitai_data=True)[0]
        finally:
            civitai_helpers.get_civitai_info = original_lookup

        processing = {"999": {"class_type": "UpscaleVideo"}}
        workflow = {"workflow": {"nodes": [{"id": 999, "type": "UpscaleVideo"}]}}
        vhs = nodes.NODE_CLASS_MAPPINGS["Image Saver Video Metadata"]().save_video_metadata(
            (True, [source]), metadata=updated, prompt=processing, extra_pnginfo=workflow)
        native = nodes.NODE_CLASS_MAPPINGS["Image Saver Save Video"]().save_video(
            loaded, filename_prefix="upscale", format="mp4", codec="h264", metadata=updated,
            prompt=processing, extra_pnginfo=workflow)
        outputs = [vhs["result"][0][1][0], str(temp / native["ui"]["images"][0]["filename"])]
        for output in outputs:
            tags, width, height = module.read_video_tags(output)
            metadata = module.metadata_from_tags(tags, width, height)
            expanded = expander.execute(metadata).result
            records = {item["modelVersionId"]: item for item in module.read_resource_records(tags)}
            entries = nodes.NODE_CLASS_MAPPINGS["Image Saver"].parse_manual_hashes(expanded[12], set(), False)
            assert metadata.positive == "New upscale prompt"
            assert metadata.seed == 99
            assert set(records) == {101, 102, 103}
            assert records[102]["weight"] == 0.65
            assert records[103]["weight"] == 0.8
            assert set(entries) == {"civitai:101", "civitai:102", "civitai:103"}

        editor = nodes.NODE_CLASS_MAPPINGS["Edit Metadata (Image Saver)"]()
        edited = editor.execute(recovered, positive="Edited in place", negative="", seed=88,
                                remove_resources='["civitai:102"]',
                                additional_hashes="urn:air:sdxl:lora:civitai:13@103:0.8")["result"][0]
        vhs = nodes.NODE_CLASS_MAPPINGS["Image Saver Video Metadata"]().save_video_metadata(
            (True, [source]), metadata=edited, filename_suffix="_edited", prompt=processing, extra_pnginfo=workflow)
        native = nodes.NODE_CLASS_MAPPINGS["Image Saver Save Video"]().save_video(
            loaded, filename_prefix="edited", format="mp4", codec="h264", metadata=edited,
            prompt=processing, extra_pnginfo=workflow)
        for output in (vhs["result"][0][1][0], str(temp / native["ui"]["images"][0]["filename"])):
            tags, width, height = module.read_video_tags(output)
            metadata = module.metadata_from_tags(tags, width, height)
            assert (metadata.positive, metadata.negative, metadata.seed) == ("Edited in place", "", 88)
            records = {item["modelVersionId"]: item for item in module.read_resource_records(tags)}
            assert set(records) == {101, 103} and records[103]["weight"] == 0.8
            assert "prompt_original" not in tags
            assert json.loads(tags["prompt"]) == original_prompt
        print(json.dumps({"comfy_root": str(COMFY_ROOT), "removed_readers": 2, "execution": results, "linked_video": True,
                          "resource_export_append_and_resave": {"native": True, "vhs": True, "resource_ids": [101, 102, 103]},
                          "edited_metadata_resave": {"native": True, "vhs": True, "resource_ids": [101, 103]}}))


if __name__ == "__main__":
    asyncio.run(main())
