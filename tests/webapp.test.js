"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = name => fs.readFileSync(__dirname + "/../webapp/" + name + ".js", "utf8");

function node() {
  return {
    style: { setProperty(key, value) { this[key] = value; } },
    classList: { toggle() {} }, children: [],
    append(...args) { this.children.push(...args); },
    replaceChildren(...args) { this.children = args; },
    setAttribute(k, v) { this[k] = v; },
    removeAttribute(k) { delete this[k]; }
  };
}

test("video size, real byte counts and retry of the same offset", async () => {
  const MiB = 1024 ** 2;
  const dom = { uploadMeter: node(), cancelUpload: node() };
  const requests = [];
  const values = [];
  class XHR {
    constructor() { this.upload = {}; }
    setRequestHeader() {}
    open(method, url) { this.url = url; }
    send(chunk) {
      requests.push(this.url);
      if (requests.length === 2) { this.onerror(); return; }
      this.upload.onprogress({ loaded: chunk.size / 2 });
      values.push(dom.uploadMeter.children[0]["aria-valuenow"]);
      this.response = requests.length === 1
        ? { state: "uploading", index: 0, offset: MiB, chunk_size: MiB }
        : { state: "done", status: "pending" };
      this.status = 200;
      this.onload();
      this.onloadend();
    }
  }
  const ctx = {
    XMLHttpRequest: XHR, el: node, $: id => dom[id], headers: {}, initData: "stub",
    setTimeout: fn => fn(), fetch: async () => ({ ok: true, json: async () =>
      ({ state: "uploading", index: 0, offset: 0, chunk_size: MiB }) })
  };
  const api = vm.runInNewContext(source("transfers") + "\nTransfers", ctx);
  assert.equal(api.describe({name:"clip.MOV", size:500*MiB}).type, "video/quicktime");
  assert.throws(() => api.describe({name:"clip.MOV", size:500*MiB + 1}));
  const file = {name:"x.mp4", size:2*MiB, slice:(start,end) => ({size:end-start})};
  const result = await api.upload([file], {}, "stub", new AbortController().signal);
  assert.equal(result.status, "pending");
  assert.equal(requests[1], requests[2]);
  assert.match(requests[1], /offset=1048576/);
  assert.deepEqual(values, ["25", "75"]);
});

test("snow stops in the viewer, respects reduced motion and remembers preferences", () => {
  const dom = {}, events = {}, prefs = {};
  const motion = {matches:false, addEventListener(k, fn) { this.update = fn; }};
  let sync, frame, counter = 0;
  const ctx = {
    window: { innerWidth:390, innerHeight:844, matchMedia:()=>motion, addEventListener() {} },
    document: {
      documentElement:{dataset:{}}, querySelector:()=>({}), querySelectorAll:()=>[],
      getElementById: id => dom[id] ||= node(),
      addEventListener: (k, fn) => { events[k] = fn; }
    },
    localStorage:{getItem:k=>prefs[k],setItem:(k,v)=>{prefs[k]=v;}},
    performance:{now:()=>0}, MutationObserver:class{constructor(fn){sync=fn;} observe(){}},
    requestAnimationFrame(fn){ frame=fn; return ++counter; },
    cancelAnimationFrame(){frame=null;}
  };
  const canvas = ctx.document.getElementById("snowfall");
  canvas.getContext = () => new Proxy({}, { get:()=>()=>{} });
  vm.runInNewContext(source("winter"),ctx);
  frame(60);
  assert.equal(counter,2);
  dom.detail.open=true;
  sync();
  assert.equal(frame,null);
  assert.equal(canvas.hidden,true);
  dom.detail.open=false;
  sync();
  dom.snowToggle.onclick();
  assert.equal(frame,null);
  assert.equal(prefs["smdc.snow"],"off");
  dom.snowSwitch.onclick();
  motion.matches=true;
  motion.update();
  assert.equal(frame,null);
  dom.winterSwitch.onclick();
  assert.equal(ctx.document.documentElement.dataset.season,"classic");
  assert.equal(prefs["smdc.winter"],"off");
});

test("download ring uses response size and cancels a pending video on dialog close", async () => {
  let cancelled = false;
  class XHR {
    setRequestHeader() {}
    open(method) { assert.equal(method,"GET"); }
    send() { this.onprogress({loaded:1500, total:3000, lengthComputable:true}); }
    abort() { cancelled = true; this.onabort(); this.onloadend(); }
  }
  const ctx = { XMLHttpRequest:XHR, DOMException, el:node, initData:"stub" };
  const api = vm.runInNewContext(source("transfers") + "\nTransfers", ctx);
  const target = node();
  const controller = new AbortController();
  const pending = api.video("/api/listings/1/media/0", target, controller.signal);
  assert.equal(target.children[0]["aria-valuenow"], "50");
  controller.abort();
  await assert.rejects(pending, {name:"AbortError"});
  assert.equal(cancelled, true);
});
