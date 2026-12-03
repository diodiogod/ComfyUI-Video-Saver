import { app } from '../../scripts/app.js'
import { api } from '../../scripts/api.js'

// Live preview for "Load Media with Metadata (Image Saver)": shows the source file's generation
// metadata without running the workflow, as a table or as the raw A1111 text, both copyable.
// File content is untrusted: only ever inserted via textContent/value, never as HTML.

export const LOADER_ID = "Load Image with Metadata (Image Saver)"; // retain the saved workflow ID
const FILE_WIDGET = "image";
export const NO_MEDIA = "(select a file or connect VIDEO)";
const POLL_MS = 400; // also catches upload, paste, mask editor and workflow loading, which don't all fire callbacks
const MIN_HEIGHT = 30; // just the button bar
const PREVIEW_HEIGHT = 280; // reserve the same space for Table and Text; longer content scrolls
const VIDEO_HEIGHT = 200;

const STYLE = `
.isv-meta { display: flex; flex-direction: column; gap: 4px; height: 100%; box-sizing: border-box; font-size: 11px;
  color: var(--input-text, #ddd); }
.isv-meta-video { flex: 1; min-height: 0; width: 100%; object-fit: contain; background: #111; border-radius: 4px; }
.isv-meta-details { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 4px; }
.isv-meta-video + .isv-meta-details { flex: 0 0 var(--isv-meta-details-height, ${MIN_HEIGHT}px); }
.isv-meta-bar { display: flex; gap: 4px; align-items: center; flex: none; }
.isv-meta-bar button { font-size: 11px; padding: 1px 6px; cursor: pointer; border-radius: 4px;
  border: 1px solid var(--border-color, #555); background: var(--comfy-input-bg, #222); color: inherit; }
.isv-meta-bar button.active { background: var(--border-color, #555); }
.isv-meta-status { flex: 1; text-align: right; opacity: 0.7; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.isv-meta-warning { flex: none; max-height: 40%; overflow: auto; color: var(--error-text, #f0b060); white-space: pre-wrap; }
.isv-meta-body { flex: 1; min-height: 0; overflow: auto; border-radius: 4px; background: var(--comfy-input-bg, #222); }
.isv-meta-body table { border-collapse: collapse; width: 100%; }
.isv-meta-body td { vertical-align: top; padding: 2px 4px; border-bottom: 1px solid var(--border-color, #333); }
.isv-meta-body td.k { white-space: nowrap; opacity: 0.7; }
.isv-meta-body td.v { white-space: pre-wrap; word-break: break-word; user-select: text; cursor: text; width: 100%; }
.isv-meta-body td.c button { font-size: 10px; padding: 0 4px; cursor: pointer; border: none; background: none;
  color: inherit; opacity: 0.6; }
.isv-meta-body td.c button:hover { opacity: 1; }
.isv-meta-body textarea { width: 100%; height: 100%; box-sizing: border-box; resize: none; border: none; outline: none;
  background: transparent; color: inherit; font: 11px monospace; padding: 4px; }
`;

function addStyle() {
    if (document.getElementById("isv-meta-style")) return;
    const style = document.createElement("style");
    style.id = "isv-meta-style";
    style.textContent = STYLE;
    document.head.appendChild(style);
}

export async function copyText(text) {
    try {
        await navigator.clipboard.writeText(text);
        return true;
    } catch {
        // Clipboard API needs a secure context (https or localhost); fall back for LAN access
        const area = document.createElement("textarea");
        area.value = text;
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        const ok = document.execCommand("copy");
        area.remove();
        return ok;
    }
}

function el(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
}

export function videoFile(value) {
    return typeof value === "string" && /\.(?:mp4|webm)(?: \[(?:input|output|temp)\])?$/i.test(value);
}

export function sourceNode(node, inputName) {
    const input = node.inputs?.find(input => input.name === inputName);
    const link = input?.link == null ? null : node.graph?.links?.[input.link];
    return link ? node.graph.getNodeById(link.origin_id) : null;
}

function hasVideoLink(node) {
    return node.inputs?.some(input => input.name === "video" && input.link != null);
}

// Undefined means no video connection. Null means the connection needs execution.
export function linkedVideoSource(node) {
    if (!hasVideoLink(node)) return undefined;
    const seen = new Set([node]);
    let upstream = sourceNode(node, "video");
    while (upstream && !seen.has(upstream)) {
        seen.add(upstream);
        const type = upstream.comfyClass ?? upstream.type;
        if (type === "LoadVideo") return { node: upstream, widget: "file" };
        if (type === LOADER_ID) {
            if (!hasVideoLink(upstream)) return { node: upstream, widget: FILE_WIDGET };
            upstream = sourceNode(upstream, "video");
        } else if (type === "Reroute") {
            upstream = sourceNode(upstream, upstream.inputs?.[0]?.name);
        } else {
            break;
        }
    }
    return null;
}

function videoPreviewUrl(value) {
    const annotation = value.match(/ \[(input|output|temp)\]$/);
    const path = value.slice(0, annotation?.index ?? value.length).replaceAll("\\", "/");
    const slash = path.lastIndexOf("/");
    return api.apiURL("/view?" + new URLSearchParams({
        filename: path.slice(slash + 1),
        subfolder: path.slice(0, Math.max(0, slash)),
        type: annotation?.[1] ?? "input",
    }));
}

function clearNativeImagePreview(node) {
    node.imgs = undefined;
    node.imageIndex = null;
    const index = node.widgets?.findIndex(widget => widget.name === "$$canvas-image-preview") ?? -1;
    if (index >= 0) {
        node.widgets[index].onRemove?.();
        node.widgets.splice(index, 1);
        node.setDirtyCanvas?.(true, true);
    }
}

function allowMixedUpload(node, picker) {
    const button = node.widgets?.find(widget => widget.name === "upload");
    if (!button || !picker) return () => {};
    const imagePreview = picker.callback;
    picker.callback = function (...args) {
        if (!videoFile(picker.value)) return imagePreview?.apply(this, args);
        clearNativeImagePreview(node);
    };

    // Keep the core image preview, paste, and mask-editor integration. Give the same upload
    // button a chooser for both media types, using ComfyUI's normal input upload route.
    const chooser = el("input");
    chooser.type = "file";
    chooser.accept = "image/*,.mp4,.webm";
    const controller = new AbortController();
    button.callback = () => {
        if (!node.isUploading) chooser.click();
    };
    chooser.addEventListener("change", async () => {
        const file = chooser.files?.[0];
        chooser.value = "";
        if (!file || node.isUploading) return;
        node.isUploading = true;
        try {
            const fields = new FormData();
            fields.append("image", file);
            fields.append("type", "input");
            const response = await api.fetchApi("/upload/image", { method: "POST", body: fields, signal: controller.signal });
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const { name, subfolder } = await response.json();
            if (controller.signal.aborted) return;
            const value = subfolder ? `${subfolder}/${name}` : name;
            const previous = picker.value;
            const values = picker.options.values;
            if (Array.isArray(values) && !values.includes(value)) values.push(value);
            picker.value = value;
            picker.callback?.(value);
            node.onWidgetChanged?.(picker.name, value, previous, picker);
            node.graph?.change();
            node.setDirtyCanvas?.(true, true);
        } catch (error) {
            if (!controller.signal.aborted) {
                app.extensionManager.toast.add({ severity: "warn", summary: "Could not upload media", detail: String(error) });
            }
        } finally {
            node.isUploading = false;
        }
    }, { signal: controller.signal });
    return () => controller.abort();
}

function createPreview(node, fileWidgetName) {
    const root = el("div", "isv-meta");
    const bar = el("div", "isv-meta-bar");
    const tableButton = el("button", "", "Table");
    const textButton = el("button", "", "Text");
    const copyButton = el("button", "", "Copy");
    copyButton.title = "Copy the A1111 parameters (or the table, if the file has none)";
    const status = el("span", "isv-meta-status");
    bar.append(tableButton, textButton, copyButton, status);
    const warning = el("div", "isv-meta-warning");
    warning.hidden = true;
    const body = el("div", "isv-meta-body");
    const details = el("div", "isv-meta-details");
    details.append(bar, warning, body);
    root.append(details);

    // Let text selection and scrolling work instead of dragging/zooming the canvas
    for (const type of ["pointerdown", "mousedown", "wheel"]) {
        body.addEventListener(type, (event) => event.stopPropagation());
    }

    let data = null;
    const view = () => node.properties?.metadataView === "text" ? "text" : "table";
    const flash = (button, label) => {
        const original = button.textContent;
        button.textContent = label;
        setTimeout(() => { button.textContent = original; }, 900);
    };
    const tableText = () => (data?.rows ?? []).map(([key, value]) => `${key}: ${value}`).join("\n");

    function render() {
        details.style.setProperty("--isv-meta-details-height", `${data ? PREVIEW_HEIGHT : MIN_HEIGHT}px`);
        tableButton.classList.toggle("active", view() === "table");
        textButton.classList.toggle("active", view() === "text");
        warning.hidden = !data?.warning;
        warning.textContent = data?.warning ?? "";
        body.replaceChildren();
        if (!data) return;
        if (view() === "text") {
            const area = el("textarea");
            area.readOnly = true;
            area.value = data.parameters || tableText();
            body.append(area);
            return;
        }
        const table = el("table");
        for (const [key, value] of data.rows ?? []) {
            const row = el("tr");
            const copy = el("button", "", "copy");
            copy.title = `Copy ${key}`;
            copy.addEventListener("click", async () => flash(copy, await copyText(value) ? "✓" : "✗"));
            const copyCell = el("td", "c");
            copyCell.append(copy);
            row.append(el("td", "k", key), el("td", "v", value), copyCell);
            table.append(row);
        }
        body.append(table);
    }

    const setView = (value) => {
        node.properties = node.properties ?? {};
        node.properties.metadataView = value;
        render();
    };
    tableButton.addEventListener("click", () => setView("table"));
    textButton.addEventListener("click", () => setView("text"));
    copyButton.addEventListener("click", async () => {
        const text = data?.parameters || tableText();
        if (text) flash(copyButton, await copyText(text) ? "Copied" : "Failed");
    });

    let current = null;
    let request = 0;
    let player = null;
    function showVideo(filename) {
        if (!videoFile(filename)) {
            if (player) {
                player.pause();
                player.removeAttribute("src");
                player.load();
                player.remove();
                player = null;
            }
            return;
        }
        clearNativeImagePreview(node);
        if (!player) {
            player = el("video", "isv-meta-video");
            player.controls = true;
            player.preload = "metadata";
            player.playsInline = true;
            player.setAttribute("aria-label", "Source video preview");
            for (const type of ["pointerdown", "mousedown", "wheel"]) {
                player.addEventListener(type, event => event.stopPropagation());
            }
            root.prepend(player);
        }
        player.src = videoPreviewUrl(filename);
    }

    let awaitingVideo = false;
    async function update(filename, requiresExecution) {
        current = filename;
        awaitingVideo = requiresExecution;
        showVideo(filename);
        const id = ++request;
        if (!filename) {
            data = requiresExecution ? { warning: "Connected video metadata is read when the workflow runs." } : null;
            status.textContent = "";
            render();
            return;
        }
        status.textContent = "reading…";
        try {
            const response = await api.fetchApi(`/image_saver/image_metadata?filename=${encodeURIComponent(filename)}`);
            const json = await response.json();
            if (id !== request) return; // a newer selection is in flight
            data = response.ok ? json : { rows: [], parameters: "", warning: json.error ?? `HTTP ${response.status}` };
            status.textContent = {
                parameters: "A1111 parameters", workflow: "ComfyUI workflow", resources: "Saved resources",
            }[data.source] ?? "";
        } catch (error) {
            if (id !== request) return;
            data = { rows: [], parameters: "", warning: `Could not read metadata: ${error}` };
            status.textContent = "";
        }
        render();
    }

    // Reserve the same amount of space for Table and Text so neither preview moves.
    let contentHeight = MIN_HEIGHT;
    function measure() {
        if (!bar.offsetHeight) return; // not laid out (e.g. hidden while zoomed out)
        const margin = 2 * (previewWidget?.margin ?? 10); // the canvas insets DOM widgets by this margin
        const height = (data ? PREVIEW_HEIGHT : MIN_HEIGHT) + (player ? VIDEO_HEIGHT + 4 : 0) + margin;
        if (Math.abs(height - contentHeight) < 2) return;
        contentHeight = height;
        const minimum = node.computeSize();
        if (node.size[1] < minimum[1]) node.setSize([node.size[0], minimum[1]]);
        node.setDirtyCanvas?.(true, true);
    }

    let previewWidget = null;
    // Keep the table below the image: the image preview widget is added (again) whenever an image loads
    function keepLast() {
        const widgets = node.widgets;
        const index = widgets?.indexOf(previewWidget) ?? -1;
        if (index !== -1 && index !== widgets.length - 1) {
            widgets.splice(index, 1);
            widgets.push(previewWidget);
            node.setDirtyCanvas?.(true, true);
        }
    }

    const imageWidget = () => node.widgets?.find((widget) => widget.name === fileWidgetName);
    let wasConnected = false;
    const timer = setInterval(() => {
        const source = linkedVideoSource(node);
        const connected = source !== undefined;
        const filename = source && !sourceNode(source.node, source.widget)
            ? source.node.widgets?.find(widget => widget.name === source.widget)?.value : null;
        const picker = imageWidget();
        const picked = picker?.value === NO_MEDIA ? null : picker?.value ?? null;
        const value = connected ? (videoFile(filename) ? filename : null) : picked;
        const requiresExecution = connected && !value;
        if (value !== current || requiresExecution !== awaitingVideo) update(value, requiresExecution);
        if (wasConnected && !connected && picked && !videoFile(picked)) picker.callback?.(picked);
        wasConnected = connected;
        if (player || connected) clearNativeImagePreview(node); // an image request started before switching may still finish
        keepLast();
        measure();
    }, POLL_MS);

    return {
        root, attach: (widget) => { previewWidget = widget; },
        minHeight: () => contentHeight,
        maxHeight: () => player ? undefined : contentHeight,
        stop() {
            request++;
            clearInterval(timer);
            showVideo(null);
        },
    };
}

app.registerExtension({
    name: "ComfyUI-Image-Saver.LoadImageWithMetadata",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== LOADER_ID) return;
        addStyle();

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated?.apply(this, arguments);
            const stopUpload = allowMixedUpload(this, this.widgets?.find(widget => widget.name === FILE_WIDGET));
            const preview = createPreview(this, FILE_WIDGET);
            const widget = this.addDOMWidget("metadata_preview", "image_saver_metadata", preview.root, {
                serialize: false,
                getMinHeight: preview.minHeight,
                getMaxHeight: preview.maxHeight,
            });
            widget.serialize = false; // display only, not a node input
            preview.attach(widget);

            const onRemoved = this.onRemoved;
            this.onRemoved = function () {
                stopUpload();
                preview.stop();
                return onRemoved?.apply(this, arguments);
            };
            return result;
        };
    },
});
