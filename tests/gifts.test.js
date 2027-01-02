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
  dom.openGifts.dataset.view = "nft";
  const filters = [...html.matchAll(/data-gifts="(.*?)"/g)].map(m => {
    const b = new Element(); b.dataset.gifts = m[1]; return b;
  });
  const calls = [];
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
      querySelectorAll: sel => ({"[data-gifts]":filters,"[data-view]":[dom.openGifts],
        ".view":[dom.nftView,dom.homeView]})[sel] || []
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
  dom.nftView.id = "nftView"; dom.homeView.id = "homeView";
  vm.createContext(ctx);
  vm.runInContext(read("gifts.js"), ctx);
  vm.runInContext(read("app.js"), ctx);
  await next();
  return {dom, filters, back, calls, searchFor(value) {
    dom.giftQuery.value = value;
    dom.giftQuery.oninput();
  }};
}

test("either entry point shows 123 distinct collections, leaves ordinary listings intact",async()=>{
  const {dom, calls, back} = await start({search:""});
  assert.ok(calls.some(url=>url.startsWith("/api/listings?")));
  dom.openGifts.onclick();
  await next();
  assert.equal(dom.nftView.hidden,false);
  assert.equal(dom.catalog.hidden,true);
  const items = new Set();
  for (let i=0; i<11; i++) {
    for (const tile of dom.giftGrid.children) items.add(tile.children[0]["aria-label"]);
    if (i<10) await dom.giftPager.children.at(-1).onclick();
  }
  assert.equal(items.size,123);
  back();
  await next();
  assert.equal(dom.catalog.hidden,false);
  assert.equal(dom.nftView.hidden,true);
});

test("Russian aliases, saved collections per account, winter filter and invalid links",async()=>{
  const stored = {};
  const {dom,filters,searchFor} = await start({stored});
  searchFor("кепка дурова");
  assert.equal(dom.giftGrid.children.length,1);
  assert.match(dom.giftGrid.children[0].children[0]["aria-label"], /Durov/);
  await dom.giftGrid.children[0].children[1].onclick();
  searchFor("");
  filters[1].onclick();
  assert.match(dom.giftCount.textContent, /12$/);
  filters[2].onclick();
  assert.equal(dom.giftGrid.children.length,1);
  const second=await start({stored,uid:72});
  second.filters[2].onclick();
  assert.match(second.dom.giftCount.textContent,/0$/);
  filters[0].onclick();
  for (const s of ["https://example.net/nft/X-7","https://t.me/nft/%2f-4","PlushPepe-0","Plush Pepe #2147483648"]) {
    searchFor(s);
    assert.match(dom.giftCount.textContent,/0$/);
  }
  searchFor("https://t.me/nft/NewCollection-22");
  assert.equal(dom.giftGrid.children[0].children[0]["aria-label"],"NewCollection №22");
});

test("Telegram URL, exact serial, per-mille figures, close and cancel stale response",async()=>{
  let release, signal;
  const gift={title:"Plush Pepe",number:42,model:{rarity:"rare"},
              backdrop:{per_mille:10},symbol:{per_mille:5,name:"Symbol"}};
  const {dom,calls,back,searchFor} = await start({detail:async(url,opts)=>{
    signal=opts.signal;
    if (url.endsWith("-43")) await new Promise(resolve=>{release=resolve;});
    return gift;
  }});
  searchFor("https://t.me/nft/PlushPepe-42?ref=ignored");
  await dom.giftGrid.children[0].children[0].onclick();
  assert.equal(calls.at(-1),"/api/gifts/PlushPepe-42");
  const [form, info] = dom.detailBody.children;
  assert.equal(info.children[1].children[2].textContent,"Редкая");
  assert.equal(info.children[3].children[2].textContent,"0,5%");
  form.children[1].value="43";
  form.onsubmit({preventDefault(){}});
  assert.equal(calls.at(-1),"/api/gifts/PlushPepe-43");
  back();
  assert.equal(signal.aborted,true);
  release();
  await next();
  assert.equal(dom.detailBody.children.length,0);
  assert.equal(dom.nftView.hidden,false);
});

test("personal gift albums are isolated by user and number", async () => {
  const stored = {};
  async function open(uid, number) {
    const {dom, searchFor} = await start({uid, stored, detail: async () => ({
      title:"Plush Pepe", number, model:{}, backdrop:{}, symbol:{}
    })});
    searchFor("Plush Pepe #" + number);
    await dom.giftGrid.children[0].children[0].onclick();
    return dom.detailBody.children[1].children[0].children;
  }
  const album = await open(71, 42);
  album[3].value = "My note";
  await album[6].onclick();
  assert.equal((await open(71,42))[3].value, "My note");
  assert.equal((await open(71,43))[3].value, "");
  assert.equal((await open(72,42))[3].value, "");
  album[5].files = Array(6).fill({});
  await album[5].onchange();
  assert.match(album[7].textContent, /максимум 5/);
});
