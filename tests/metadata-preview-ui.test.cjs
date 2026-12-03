const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../js/load_image_metadata.js'), 'utf8')
  .replace(/^import .*$/gm, '').replace(/^export /gm, '');

// Exercise the real view buttons, fetch and layout poll without requiring ComfyUI in Node.
class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.listeners = {};
    this.style = { setProperty(name, value) { this[name] = value; } };
    this.classList = { toggle() {} };
    this.offsetHeight = 22;
  }
  append(...children) { this.children.push(...children); }
  prepend(child) { this.children.unshift(child); child.parent = this; }
  remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
  setAttribute() {}
  removeAttribute(name) { delete this[name]; }
  pause() {}
  load() {}
  replaceChildren(...children) { this.children = children; }
  addEventListener(name, callback) { this.listeners[name] = callback; }
  get firstElementChild() { return this.children[0]; }
  get scrollHeight() { return this.tag === 'table' ? this.children.length * 24 : 200; }
}

async function previewFor(rows, initialView) {
  let tick;
  let stopped = false;
  const data = { rows, parameters: 'Original positive prompt\nSteps: 24', source: 'parameters' };
  const context = {
    app: { registerExtension() {} },
    api: { fetchApi: async () => ({ ok: true, json: async () => data }), apiURL: value => value },
    document: { createElement: tag => new Element(tag) },
    URLSearchParams,
    setInterval(callback) { tick = callback; return 1; },
    clearInterval() { stopped = true; },
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  const sizes = [];
  const node = {
    properties: { metadataView: initialView },
    size: [460, 450],
    widgets: [{ name: 'image', value: 'example.png' }],
    computeSize() { return [this.size[0], 200 + preview.minHeight()]; },
    setSize(size) { sizes.push(size); this.size = size; },
    setDirtyCanvas() {},
  };
  const preview = context.createPreview(node, 'image');
  const widget = { name: 'metadata_preview', margin: 10 };
  node.widgets.push(widget);
  preview.attach(widget);
  tick();
  await new Promise(setImmediate);
  tick();
  return { preview, node, sizes, tick, isStopped: () => stopped };
}

test('video can fill extra node height and Table/Text keeps the metadata allocation', async () => {
  const { preview, node, tick } = await previewFor([['Video size', '320x192']], 'table');
  const picker = node.widgets.find(widget => widget.name === 'image');
  node.widgets.push({ name: '$$canvas-image-preview' });
  picker.value = 'sub folder/movie.MP4 [output]';
  tick();
  await new Promise(setImmediate);
  tick();
  const [player, details] = preview.root.children;
  const [bar] = details.children;
  assert.equal(player.tag, 'video');
  assert.equal(player.controls, true);
  assert.equal(player.src, '/view?filename=movie.MP4&subfolder=sub+folder&type=output');
  assert.equal(node.widgets.some(widget => widget.name === '$$canvas-image-preview'), false);
  const height = preview.minHeight();
  assert.equal(preview.maxHeight(), undefined, 'only the video preview can grow beyond its minimum');
  const detailsHeight = details.style['--isv-meta-details-height'];
  const [table, text] = bar.children;
  text.listeners.click();
  tick();
  table.listeners.click();
  tick();
  assert.equal(preview.root.firstElementChild, player);
  assert.equal(preview.minHeight(), height);
  assert.equal(details.style['--isv-meta-details-height'], detailsHeight);
  picker.value = 'example.png';
  tick();
  assert.equal(preview.root.firstElementChild, details);
  assert.equal(preview.maxHeight(), preview.minHeight(), 'images leave extra height to the native preview');
  assert.equal(player.src, undefined);
  preview.stop();
});

test('connected VIDEO replaces the picker preview and clears it for computed video', async () => {
  const { preview, node, tick } = await previewFor([['Video size', '320x192']], 'table');
  let restoredImage;
  node.widgets.find(widget => widget.name === 'image').callback = value => { restoredImage = value; };
  const loader = { type: 'LoadVideo', widgets: [{ name: 'file', value: 'connected.mp4' }] };
  node.inputs = [{ name: 'video', link: 1 }];
  node.graph = { links: { 1: { origin_id: 2 } }, getNodeById: () => loader };
  tick();
  await new Promise(setImmediate);
  assert.equal(preview.root.firstElementChild.src, '/view?filename=connected.mp4&subfolder=&type=input');
  loader.widgets[0].value = 'replacement.webm';
  tick();
  await new Promise(setImmediate);
  assert.match(preview.root.firstElementChild.src, /replacement\.webm/);
  loader.type = 'CreateVideo';
  tick();
  const details = preview.root.firstElementChild;
  assert.equal(details.tag, 'div');
  assert.match(details.children[1].textContent, /when the workflow runs/);
  node.inputs[0].link = null;
  tick();
  await new Promise(setImmediate);
  assert.equal(details.children[1].hidden, true);
  assert.equal(restoredImage, 'example.png');
  preview.stop();
});

for (const count of [1, 100]) {
  for (const initialView of ['table', 'text']) {
    test(`Table/Text keeps the image allocation unchanged (${count} rows, starts in ${initialView})`, async () => {
      const { preview, node, sizes, tick, isStopped } = await previewFor(
        Array.from({ length: count }, (_, i) => [`Setting ${i}`, 'A long value that can wrap']), initialView);
      const height = preview.minHeight();
      const size = [...node.size];
      const resizeCount = sizes.length;
      const [bar, , body] = preview.root.firstElementChild.children;
      const [tableButton, textButton] = bar.children;
      for (const button of [textButton, tableButton, textButton, tableButton]) {
        button.listeners.click();
        tick();
        assert.equal(preview.minHeight(), height, 'metadata height must not steal space from the image');
        assert.equal(preview.maxHeight(), height, 'metadata must not compete with the native preview for extra height');
        assert.deepEqual(Array.from(node.size), size, 'switching views must not resize the node');
        assert.equal(sizes.length, resizeCount);
      }
      textButton.listeners.click();
      assert.equal(body.firstElementChild.value, 'Original positive prompt\nSteps: 24');
      node.size[0] = 300;
      tick();
      assert.equal(preview.minHeight(), height, 'text wrapping in a narrower node must use the same allocation');
      preview.stop();
      assert.equal(isStopped(), true);
    });
  }
}
