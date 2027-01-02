"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const read = file => fs.readFileSync(__dirname + "/../webapp/" + file, "utf8");
const next = () => new Promise(resolve => setImmediate(resolve));

class Element {
  constructor() {
    this.value = "";
    this.children = [];
    this.style = { setProperty() {} };
    this.dataset = {};
    this.classList = { add() {}, toggle() {} };
    this.parentElement = {};
  }
  setAttribute(name, value) { this[name] = value; }
  removeAttribute(name) { delete this[name]; }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  showModal() { this.open = true; }
  close() { this.open = false; this.onclose(); }
  scrollIntoView() {}
  querySelectorAll() { return []; }
}

async function start({search = "?section=nft", stored = {}, uid = 71, detail} = {}) {
  const html = read("index.html");
  const dom = Object.fromEntries([...html.matchAll(/id="(.*?)"/g)].map(m => [m[1], new Element()]));
  dom.listingForm.elements = Object.fromEntries([...html.matchAll(/name="(.*?)"/g)].map(m => [m[1], new Element()]));
  dom.listingForm.elements.currency.value = "₽";
  dom.kind.value = "account";
  const filters = [...html.matchAll(/data-gifts="(.*?)"/g)].map(m => {
    const b = new Element(); b.dataset.gifts = m[1]; return b;
  });
  const calls = []; const nfi = new Element(); nfi.dataset.kind = "nfi";
  let back;
  const ctx = {
    URL, URLSearchParams, AbortController, setTimeout, clearTimeout,
    IntersectionObserver: class { disconnect() {} },
    window: { location: {search}, scrollTo() {}, Telegram: { WebApp: {
      initData: "offline", ready() {}, expand() {}, BackButton: {
        show() {}, hide() {}, onClick(fn) { back = fn; }
      }
    }}},
    document: {
      addEventListener() {}, createElement:()=>new Element(), createElementNS:()=>new Element(),
      getElementById: name => dom[name],
      querySelectorAll: sel => ({"[data-kind]":[nfi],"[data-gifts]":filters,"[data-view]":[],
        ".view":[dom.homeView]})[sel] || []
    },
    localStorage: {getItem: k=>stored[k], setItem: (k,v)=>{stored[k]=v;}},
    fetch: async (url, opts) => {
      calls.push(url);
      assert.equal(opts.headers["X-Telegram-Init-Data"],"offline");
      const data = url === "/api/profile" ? {telegram_id: uid} :
        url.startsWith("/api/gifts/") ? await detail(url,opts) : [];
      return {ok:true,headers:{get:()=>0},json:async()=>data};
    }
  };
  dom.homeView.id = "homeView";
  vm.createContext(ctx);
  vm.runInContext(read("app.js"), ctx);
  await next();
  return {nfi, dom, filters, back, calls, searchFor(value) {
    dom.giftQuery.value = value;
    dom.giftQuery.oninput();
  }};
}

test("legacy links open the catalog and NFI requests only its own category", async () => {
  const html = read("index.html");
  assert.doesNotMatch(html, /openGifts|nftView|gifts\.js/);
  assert.match(html, /data-kind="nfi"[^>]*>НФИ/);
  const {dom,nfi,calls} = await start();
  const listings = () => calls.filter(url => url.startsWith("/api/listings?"));
  assert.equal(listings().length,1);
  nfi.onclick();
  await next();
  assert.equal(nfi["aria-pressed"], "true");
  assert.equal(dom.listTitle.textContent,"НФИ");
  assert.equal(listings().length,2);
  const category = url => new URLSearchParams(url.split("?")[1]).get("kind");
  assert.equal(category(listings()[0]), "");
  assert.equal(category(listings()[1]), "nfi");
  assert.ok(html.includes('<option value="nfi">НФИ</option>'));
});
