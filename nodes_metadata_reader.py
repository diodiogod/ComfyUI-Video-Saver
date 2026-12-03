"""Expand reusable Image Saver metadata into individual fields."""

import comfy.samplers
from comfy_api.latest import io
from comfy_execution.graph_utils import ExecutionBlocker

from .saver.metadata_reader import read_resource_records
from .saver.metadata_resources import resource_references
from .saver.resource_refs import export_resource_references


class ReadImageSaverMetadata(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Read Image Saver Metadata",
            display_name="Expand Image Saver Metadata",
            category="ImageSaver",
            description="Expand Image Saver METADATA into prompts and generation settings. hashes carries all saved resource references and weights in the format accepted by additional_hashes. No hashing or Civitai requests.",
            inputs=[io.Custom("METADATA").Input("metadata", tooltip="The complete metadata bundle from a media reader or Image Saver Metadata, including saved resource identities.")],
            outputs=[
                io.String.Output("modelname"),
                io.String.Output("positive"),
                io.String.Output("negative"),
                io.Int.Output("width", tooltip="Original generation width, which can differ from the loaded/upscaled video width."),
                io.Int.Output("height", tooltip="Original generation height."),
                io.Int.Output("seed"),
                io.Int.Output("steps"),
                io.Float.Output("cfg"),
                io.Combo.Output("sampler_name", options=comfy.samplers.KSampler.SAMPLERS),
                io.Combo.Output("scheduler_name", options=comfy.samplers.KSampler.SCHEDULERS),
                io.Float.Output("denoise"),
                io.Int.Output("clip_skip"),
                io.String.Output("hashes", tooltip="All available resource references and weights: literal hashes, Civitai model-version IDs or AIRs. Connect directly to additional_hashes, or join more entries with commas. Existing identities are carried without looking up missing hashes."),
                io.String.Output("a1111_params", tooltip="Full A1111 parameter text, including any embedded Hashes and Civitai resources sections."),
            ],
        )

    @classmethod
    def execute(cls, metadata):
        if metadata is None:
            return io.NodeOutput(*([ExecutionBlocker(None)] * 14))
        if metadata.source_metadata_tags:
            tags = dict(metadata.source_metadata_tags)
            if metadata.a111_params:
                tags["parameters"] = metadata.a111_params
            references = export_resource_references(read_resource_records(tags), metadata.final_hashes)
        else:
            references = resource_references(metadata.a111_params, metadata.final_hashes)
        return io.NodeOutput(
            metadata.modelname, metadata.positive, metadata.negative,
            metadata.width, metadata.height, metadata.seed, metadata.steps, metadata.cfg,
            metadata.sampler_name, metadata.scheduler_name, metadata.denoise, metadata.clip_skip,
            references, metadata.a111_params,
        )
