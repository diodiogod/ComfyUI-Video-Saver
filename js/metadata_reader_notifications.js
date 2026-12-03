import { app } from "../../scripts/app.js";
import { LOADER_ID } from "./load_image_metadata.js";

app.registerExtension({
    name: "ImageSaver.MetadataReaderNotifications",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== LOADER_ID) return;
        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (output) {
            const result = onExecuted?.apply(this, arguments);
            for (const message of output?.metadata_warning || []) {
                app.extensionManager.toast.add({
                    severity: "warn",
                    summary: "Image Saver metadata",
                    detail: message,
                    life: 12000,
                });
            }
            return result;
        };
    },
});
