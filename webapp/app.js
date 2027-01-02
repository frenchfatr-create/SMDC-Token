"use strict";

const tg = window.Telegram?.WebApp;
const $ = id => document.getElementById(id);
const initData = tg?.initData;
const headers = { "X-Telegram-Init-Data": initData || "" };
const kinds = { account: "Аккаунт", currency: "Валюта", service: "Услуга", other: "Другое" };
const statuses = {
  pending: "На проверке", publishing: "Публикуется", published: "В продаже",
  rejected: "Отклонено", removed: "Снято", sold: "Продано", error: "Ошибка"
};
const lists = {
  home: ["listings", "Объявления"], favorites: ["favorites", "Сохранено"],
  mine: ["my-listings", "Все статусы"], admin: ["admin/queue", "Очередь"]
};
const form = $("listingForm");
const filter = $("filters");
const dialog = $("detail");
const perPage = 12;
let view = "home", previous = "home", page = 0, me;
let kind = "", range = {}, generation = 0;
let loading, searchTimer, toastTimer;
let cardUrls = [], detailUrls = [], previewUrls = [];
let detailLoad, sending, uploadKey;
let selectedFiles = [];

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", "#" + name);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

function button(label, fn, className = "") {
  const b = el("button", className, label);
  b.type = "button";
  b.onclick = async () => {
    b.disabled = true;
    try {
      await fn(b);
    } catch (e) {
      if (dialog.open) $("actionError").textContent = e.message;
      else toast(e.message);
    } finally { b.disabled = false; }
  };
  return b;
}

function telegramLink(label, url) {
  const a = el("a", "primary", label);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function toast(message) {
  clearTimeout(toastTimer);
  $("toast").textContent = message;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 3500);
}

async function api(path, body, signal) {
  const options = { headers: { ...headers }, signal };
  if (body) {
    options.method = "POST";
    if (body instanceof FormData) options.body = body;
    else {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
  }
  const response = await fetch("/api/" + path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw new Error(data?.error || "Ошибка сервера. Попробуй ещё раз.");
  return { data, total: Number(response.headers.get("X-Total-Count")) };
}

function empty(symbol, title, description, label, action) {
  const block = el("div", "panel empty");
  block.append(icon(symbol), el("b", "", title), el("p", "", description));
  if (label) block.append(button(label, action));
  return block;
}

function resetUrls(urls) {
  urls.forEach(url => URL.revokeObjectURL(url));
  return [];
}

async function showMedia(placeholder, item, index, thumb = false) {
  const urls = thumb ? cardUrls : detailUrls;
  const signal = thumb ? loading.signal : detailLoad.signal;
  const video = !thumb && item.media[index] === "video";
  const path = `/api/listings/${item.id}/media/${index}${thumb ? "?thumb=1" : ""}`;
  function retry(message) {
    if (signal.aborted || thumb) return;
    placeholder.replaceChildren(el("small", "", message),
      button("Повторить", () => showMedia(placeholder, item, index)));
  }
  try {
    let blob;
    if (video) {
      blob = await Transfers.video(path, placeholder, signal);
    } else {
      if (!thumb) placeholder.textContent = "Загрузка фото…";
      const response = await fetch(path, { headers, signal });
      if (!response.ok || response.status === 204) throw new Error();
      blob = await response.blob();
    }
    if (signal.aborted || !placeholder.isConnected || urls !== (thumb ? cardUrls : detailUrls)) return;
    const file = el(video ? "video" : "img");
    if (video) {
      file.controls = true;
      file.playsInline = true;
      file.preload = "metadata";
      file.setAttribute("aria-label", "Видео товара " + item.title);
      file.onplay = () => {
        for (const other of dialog.querySelectorAll("video")) if (other !== file) other.pause();
      };
    } else file.alt = thumb ? "" : item.title;
    file.onerror = () => retry("Файл не удалось открыть");
    file.src = URL.createObjectURL(blob);
    urls.push(file.src);
    if (thumb) placeholder.prepend(file);
    else placeholder.replaceChildren(file);
  } catch (error) {
    retry(error.status === 413 ? "Файл можно посмотреть в боте" : "Не удалось загрузить вложение");
  }
}

const observer = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (entry.isIntersecting) {
      observer.unobserve(entry.target);
      showMedia(entry.target, entry.target.item, 0, true);
    }
  }
}, { rootMargin: "100px" });

const stars = rating => "★ " + Number(rating).toFixed(1).replace(".", ",");
const price = item => item.price_label.replaceAll("⭐", "★");
const seller = item => item.username ? "@" + item.username.replace(/^@/, "") : "Продавец";
const post = item => "listings/" + item.id;

function renderCard(item) {
  const card = el("article", "card");
  const open = button("", () => showDetail(item), "open");
  const type = Object.hasOwn(kinds, item.kind) ? item.kind : "other";
  const cover = el("span", "cover " + type);
  cover.append(icon(type));
  if (item.media[0] === "photo" || item.video_cover) {
    cover.item = item;
    observer.observe(cover);
  }
  const media = item.media[0] === "video" ? "▶ " : "";
  cover.append(el("small", "", media + kinds[type]));
  const copy = el("span", "copy");
  const meta = el("small", "", "#" + item.number);
  if (view === "home" || view === "favorites") {
    meta.append(el("span", "rating", "  ·  " + stars(item.rating)));
  } else meta.append(el("span", "status " + item.status, " · " + (statuses[item.status] || item.status)));
  copy.append(meta, el("b", "", item.title), el("strong", "", price(item)));
  open.append(cover, copy);
  card.append(open);
  if (view === "home" || view === "favorites") {
    const like = button("", async b => {
      const result = await api(post(item) + "/favorite", {});
      item.favorite = result.data.favorite;
      update();
      if (view === "favorites" && !item.favorite) await load();
      toast(item.favorite ? "Добавлено в избранное" : "Убрано из избранного");
    }, "like");
    function update() {
      like.setAttribute("aria-pressed", String(item.favorite));
      like.setAttribute("aria-label", item.favorite ? "Убрать из избранного" : "В избранное");
    }
    like.append(icon("heart"));
    update();
    card.append(like);
  }
  return card;
}

function showDetail(item) {
  detailLoad?.abort();
  detailLoad = new AbortController();
  const slideSignal = detailLoad.signal;
  const body = $("detailBody");
  $("detailTitle").textContent = "#" + item.number + " · " + (kinds[item.kind] || "Другое");
  $("actionError").textContent = "";
  body.replaceChildren();
  if (item.media.length) {
    const gallery = el("div", "gallery");
    body.append(gallery);
    // Start the visible clip automatically, without downloading offscreen videos.
    const visible = new IntersectionObserver(entries => {
      if (slideSignal.aborted) return;
      for (const entry of entries) {
        const slide = entry.target;
        if (!entry.isIntersecting || entry.intersectionRatio < 0.45) {
          slide.querySelector("video")?.pause();
        } else if (!slide.started) {
          slide.started = true;
          showMedia(slide, item, slide.index);
        }
      }
    }, { root: gallery, threshold: [0, 0.45] });
    slideSignal.addEventListener("abort", () => visible.disconnect(), { once: true });
    item.media.forEach((type, i) => {
      const slide = el("div", "slide transfer", type === "video" ? "Видео" : "Фото");
      slide.index = i;
      gallery.append(slide);
      visible.observe(slide);
    });
    if (item.media.length > 1) body.append(el("small", "", "Листай вложения → " + item.media.length));
  }
  body.append(el("h2", "", item.title), el("strong", "", price(item)));
  if (item.tokens) body.append(el("b", "", "Токенов: " + item.tokens));
  const date = new Date(item.created_at * 1000).toLocaleDateString("ru-RU");
  body.append(el("small", "status " + item.status, (statuses[item.status] || item.status) + " · " + date),
              el("p", "", item.description), el("b", "", seller(item) + "  ·  " + stars(item.rating)));
  if (item.review_note) body.append(el("p", "", "Причина отклонения: " + item.review_note));
  if (item.link?.startsWith("https://t.me/")) body.append(telegramLink("Открыть пост в канале", item.link));

  if (view === "admin") {
    body.append(el("small", "", "Telegram ID " + item.user_id + " · " + item.contact));
    const label = el("label", "reason", "Причина отказа (необязательно)");
    const note = el("textarea");
    note.maxLength = 200;
    label.append(note);
    const actions = el("div", "split");
    async function decide(status) {
      actions.inert = true;
      try {
        await api("admin/listings/" + item.id + "/moderate", { status, note: note.value.trim() });
        dialog.close();
        toast(status === "approved" ? "Опубликовано" : "Отклонено");
        await load();
      } finally { actions.inert = false; }
    }
    actions.append(button("Отклонить", () => decide("rejected")),
                   button("Одобрить", () => decide("approved"), "primary"));
    body.append(label, actions);
  } else if (item.status === "published" && item.mine) {
    body.append(button("Отметить проданным", b => {
      const confirm = button("Да, продано", async () => {
        await api(post(item) + "/sold", {});
        dialog.close();
        toast("Товар скрыт из каталога");
        await load();
      }, "primary");
      b.replaceWith(el("p", "", "Убрать товар из продажи?"), confirm);
    }));
  } else if (item.status === "published") {
    body.append(button("Связаться с продавцом", async b => {
      const { data } = await api(post(item) + "/contact");
      const match = data.contact.match(/^(?:@|https:\/\/t\.me\/)([\w]{5,32}(?:\/\d+)?)$/i);
      b.replaceWith(match ? telegramLink("Открыть Telegram ↗", "https://t.me/" + match[1])
                          : el("p", "", "Контакт: " + data.contact));
    }, "primary"));
  }
  dialog.showModal();
  dialog.scrollTop = 0;
  syncBack();
}

function metrics(p, map) {
  const block = el("div", "metrics");
  for (const [field, title] of Object.entries(map)) {
    const stat = el("div", "stat");
    stat.append(el("small", "", title), el("b", "", p[field]));
    block.append(stat);
  }
  return block;
}

async function loadAvatar(avatar, photoUrl, signal, manual) {
  async function display(url) {
    const image = el("img");
    image.alt = "";
    image.referrerPolicy = "no-referrer";
    image.src = url;
    await image.decode();
    if (!signal.aborted) avatar.replaceChildren(image);
  }

  // initData belongs to the launch, even after the profile's refresh button
  // is pressed. Always ask the server for the current Telegram photo first.
  let unavailable = "Не удалось обновить фото. Попробуй ещё раз.";
  try {
    const response = await fetch("/api/profile/photo", { headers, signal, cache: "no-store" });
    if (response.status === 200) {
      const url = URL.createObjectURL(await response.blob());
      try {
        await display(url);
        return;
      } finally {
        URL.revokeObjectURL(url);
      }
    }
    if (response.status === 204) unavailable = "Telegram не передал фото профиля боту.";
  } catch {
    // Keep the placeholder if Telegram or the image decoder is unavailable.
  }
  if (signal.aborted) return;
  if (photoUrl?.startsWith("https://")) {
    try {
      await display(photoUrl);
      if (manual && !signal.aborted) toast("Доступно только фото на момент открытия приложения.");
      return;
    } catch { /* The launch URL may have expired. */ }
  }
  if (manual && !signal.aborted) toast(unavailable);
}

function renderProfile(p, signal, manual) {
  const info = el("div", "profile panel");
  const name = el("div");
  name.append(el("b", "", p.name), el("small", "", "Telegram ID " + p.telegram_id),
              el("span", "rating", stars(p.rating) + " / 5"),
              el("small", "", p.rating_count ? "Оценка администрации" : "Стартовая оценка"));
  const avatar = el("span", "avatar");
  avatar.append(icon("person"));
  avatar.setAttribute("aria-hidden", "true");
  info.append(avatar, name);
  const stats = metrics(p, {
    ads: "Объявления", published: "В продаже", pending: "На проверке", sold: "Продано",
    completed: "Заказы выполнены", favorites: "Избранное", referrals: "Приглашено"
  });
  const badges = el("div", "panel");
  for (const a of p.achievements) {
    const row = el("div", "badge" + (a.earned ? " earned" : ""));
    const title = el("div");
    title.append(el("b", "", a.name), el("small", "", (a.earned ? "Получено · " : "") + a.description));
    row.append(icon("reward"), title);
    badges.append(row);
  }
  $("profileBody").replaceChildren(info, stats, el("h3", "", "Достижения"), badges);
  return loadAvatar(avatar, p.photo_url, signal, manual);
}

function renderStats(p) {
  const chart = el("div", "panel");
  const series = el("div", "chart");
  const max = Math.max(1, ...p.week.map(d => d.count));
  for (const day of p.week) {
    const bar = el("div");
    const fill = el("i");
    fill.style.height = Math.max(2, 78 * day.count / max) + "px";
    bar.append(el("b", "", day.count), fill, el("small", "", day.date.slice(5).split("-").reverse().join(".")));
    series.append(bar);
  }
  chart.append(el("b", "", "Заявки за 7 дней · " + p.week.reduce((n, d) => n + d.count, 0)), series);
  $("analytics").replaceChildren(metrics(p, {
    pending: "На проверке", published: "В продаже", sold: "Продано", rejected: "Отклонено",
    users: "Пользователи", complaints: "Открытые жалобы", orders: "Заказы", ads: "Все объявления"
  }), chart);
}

function changePage(next) {
  page = next;
  load();
  $("catalog").scrollIntoView();
}

function renderList(items, total) {
  $("count").textContent = total;
  if (!items.length && page > 0) return changePage(Math.max(0, Math.ceil(total / perPage) - 1));
  if (!items.length) {
    const filtered = view === "home" && (kind || $("query").value || Object.keys(range).length);
    const messages = {
      home: ["glass", "Пока нет объявлений", "Здесь появятся товары после проверки.", "Выставить товар", () => go("form")],
      favorites: ["heart", "Пока пусто", "Нажми на сердечко в карточке, чтобы сохранить товар.", "В каталог", () => go("home")],
      mine: ["bag", "У тебя пока нет объявлений", "Создай первое объявление и отправь его на проверку.", "Создать", () => go("form")],
      admin: ["shield", "Все заявки проверены", "Когда продавцы добавят товары, они появятся здесь."]
    };
    $("cards").append(filtered ? empty("glass", "Ничего не найдено", "Попробуй другой запрос.", "Сбросить всё", resetSearch)
                               : empty(...messages[view]));
  } else $("cards").append(...items.map(renderCard));
  if (total > perPage) {
    if (page) $("pager").append(button("←", () => changePage(page-1)));
    $("pager").append(el("small", "", (page+1) + " / " + Math.ceil(total/perPage)));
    if ((page+1)*perPage < total) $("pager").append(button("→", () => changePage(page+1)));
  }
}

async function load(manual = false) {
  clearTimeout(searchTimer);
  const ticket = ++generation;
  loading?.abort();
  loading = new AbortController();
  const signal = loading.signal;
  observer.disconnect();
  cardUrls = resetUrls(cardUrls);
  $("cards").replaceChildren();
  $("count").textContent = "";
  $("pager").replaceChildren();
  $("notice").hidden = true;
  $("catalog").hidden = !lists[view];
  if (view === "nft") $("nftView").hidden = !me;
  $("controls").hidden = view !== "home";
  $("sortBy").parentElement.hidden = !["home", "favorites"].includes(view);
  if (view === "form") return;
  if (!initData) {
    $("catalog").hidden = true;
    $("notice").hidden = false;
    $("notice").textContent = "Открой SMDC Market через Telegram, чтобы увидеть каталог и свой профиль.";
    return;
  }
  const sort = $("sortBy").value;
  $("groupNote").hidden = !["low","high"].includes(sort) || (view === "home" && range.currency) ||
                           $("sortBy").parentElement.hidden;
  if (lists[view]) {
    $("listTitle").textContent = lists[view][1];
    $("count").textContent = "…";
  }
  try {
    if (!me || view === "profile") {
      const {data} = await api("profile", null, signal);
      if (ticket !== generation) return;
      me = data;
      $("adminTab").hidden = !me.is_admin;
      if (me.support) {
        $("support").hidden = false;
        $("support").href = me.support;
      }
    }
    if (view === "nft") {
      $("nftView").hidden = false;
      return Gifts.show(me.telegram_id);
    }
    if (view === "profile") return renderProfile(me, signal, manual === true);
    const q = new URLSearchParams({ limit: perPage, offset: page*perPage });
    if (view === "home") {
      q.set("q", $("query").value.trim());
      q.set("kind", kind);
      for (const [k,v] of Object.entries(range)) q.set(k,v);
    }
    if (view === "home" || view === "favorites") q.set("sort", sort);
    const [result, analytics] = await Promise.all([
      api(lists[view][0] + "?" + q, null, signal),
      view === "admin" ? api("admin/stats", null, signal) : null
    ]);
    if (ticket !== generation) return;
    if (analytics) renderStats(analytics.data);
    renderList(result.data, result.total);
  } catch (error) {
    if (signal.aborted) return;
    $("count").textContent = "";
    $("notice").hidden = false;
    $("notice").replaceChildren(el("p", "", error.message), button("Повторить", load));
  }
}

function syncBack() {
  if (dialog.open || view !== "home") tg?.BackButton?.show();
  else tg?.BackButton?.hide();
}

function go(next) {
  if (sending) return toast("Дождись завершения отправки");
  if (view === "form") document.querySelectorAll("#preview video").forEach(v => v.pause());
  if (next === "admin" && !me?.is_admin) return;
  if (next === "form" && !initData) return toast("Открой приложение через Telegram");
  if (next === "form" && view !== next) {
    previous = view;
    if (!form.elements.contact.value && me?.username) form.elements.contact.value = "@" + me.username;
  }
  view = next;
  page = 0;
  document.querySelectorAll(".view").forEach(s => { s.hidden = s.id !== view + "View"; });
  document.querySelectorAll("nav button").forEach(b => {
    if (b.dataset.view === (view === "nft" ? "home" : view)) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  window.scrollTo(0, 0);
  syncBack();
  load();
}

function updateKind(value) {
  kind = value;
  document.querySelectorAll("[data-kind]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.kind === kind)));
}

function toggleFilters(open) {
  filter.hidden = !open;
  $("openFilters").setAttribute("aria-expanded", String(open));
}

function resetSearch() {
  updateKind("");
  $("query").value = "";
  $("sortBy").value = "new";
  filter.reset();
}

function syncForm() {
  const tokens = $("kind").value === "currency";
  $("tokenField").hidden = !tokens;
  form.elements.tokens.disabled = !tokens;
  form.elements.tokens.required = tokens;
  const unit = form.elements.currency.value;
  form.elements.price.min = unit === "₽" ? "50" : unit === "⭐" ? "1" : "0.01";
  form.elements.price.step = unit === "⭐" ? "1" : "0.01";
  $("priceHint").textContent = unit === "₽" ? "Минимальная цена — 50 ₽." :
    unit === "⭐" ? "Укажи целое число Stars." : "Об оплате в этой валюте покупатель договаривается с продавцом.";
}

function refreshPreview() {
  previewUrls = resetUrls(previewUrls);
  $("preview").replaceChildren();
  for (const [index, file] of selectedFiles.entries()) {
    const meta = Transfers.describe(file);
    const video = meta.type.startsWith("video/");
    const node = el(video ? "video" : "img");
    if (video) {
      node.controls = true;
      node.playsInline = true;
      node.preload = "metadata";
    } else node.alt = file.name;
    node.src = URL.createObjectURL(file);
    previewUrls.push(node.src);
    const row = el("div", "attachment");
    const line = el("div", "row");
    const remove = button("Убрать", () => {
      if (sending) return;
      selectedFiles.splice(index, 1);
      uploadKey = null;
      refreshPreview();
    });
    line.append(el("small", "", (video ? "Видео" : "Фото") + " · " + Transfers.mb(file.size)), remove);
    row.append(node, line);
    node.onerror = () => {
      node.replaceWith(el("small", "", "Предпросмотр недоступен на этом устройстве"));
    };
    $("preview").append(row);
  }
}

function selectFiles() {
  const input = form.elements.media;
  const files = Array.from(input.files);
  input.value = "";
  if (sending) return;
  try {
    if (files.length + selectedFiles.length > 3) throw new Error("Максимум три вложения");
    files.forEach(Transfers.describe);
    selectedFiles.push(...files);
    uploadKey = null;
    $("uploadError").hidden = true;
    refreshPreview();
  } catch (error) { toast(error.message); }
}

function uploadMessage(message) {
  $("uploadError").textContent = message;
  $("uploadError").hidden = !message;
  if (message) $("uploadError").scrollIntoView({ block: "center" });
}

$("cancelUpload").onclick = () => sending?.abort();

form.onsubmit = async event => {
  event.preventDefault();
  if (sending) return;
  const data = new FormData(form);
  data.delete("media");
  const submit = form.querySelector('button[type="submit"]');
  const controller = sending = new AbortController();
  const attachments = selectedFiles.length > 0;
  const controls = [...form.querySelectorAll("input,textarea,select,button")]
    .filter(control => control.id !== "cancelUpload" && !control.disabled);
  controls.forEach(control => { control.disabled = true; });
  uploadMessage("");
  $("uploadProgress").hidden = !attachments;
  if (attachments) {
    document.querySelectorAll("#preview video").forEach(v => v.pause());
    $("uploadProgress").scrollIntoView({ block: "center" });
  }
  $("cancelUpload").hidden = false;
  submit.textContent = "Отправляем…";
  let result;
  try {
    if (attachments) {
      uploadKey ||= Transfers.key();
      result = await Transfers.upload(selectedFiles, Object.fromEntries(data), uploadKey, controller.signal);
    } else {
      result = (await api("listings", Object.fromEntries(data))).data;
    }
  } catch (error) {
    if (controller.signal.aborted) {
      try {
        const reply = await Transfers.cancel(uploadKey);
        if (reply.state === "cancelled") {
          uploadKey = null;
          uploadMessage("Загрузка отменена. Выбранные файлы сохранены в форме.");
        } else if (reply.state === "done") result = reply;
        else uploadMessage("Файлы уже на сервере. Нажми «Продолжить», чтобы проверить обработку.");
      } catch {
        uploadMessage("Проверь соединение и нажми «Продолжить».");
      }
    } else {
      if (error.status && error.status < 500) uploadKey = null;
      uploadMessage(error.message);
    }
  } finally {
    sending = null;
    $("uploadProgress").hidden = true;
    controls.forEach(control => { control.disabled = false; });
    submit.textContent = uploadKey && !result ? "Продолжить" : "Отправить на проверку";
  }
  if (result) {
    uploadKey = null;
    selectedFiles = [];
    form.reset();
    refreshPreview();
    syncForm();
    go("mine");
    toast("Заявка №" + result.number + " отправлена на проверку");
  }
};

form.oninput = () => {
  if (!sending) uploadKey = null;
};
form.elements.media.onchange = selectFiles;
form.elements.kind.onchange = form.elements.currency.onchange = syncForm;
filter.onsubmit = event => {
  event.preventDefault();
  const values = Object.fromEntries([...new FormData(filter)].filter(([,v]) => v));
  if ((values.min || values.max) && !values.currency) return toast("Выбери валюту");
  if (values.min && values.max && +values.min > +values.max) return toast("Проверь диапазон цен");
  range = values;
  $("openFilters").classList.toggle("on", Boolean(Object.keys(range).length));
  toggleFilters(false);
  page = 0;
  load();
};
filter.onreset = () => {
  range = {};
  $("openFilters").classList.remove("on");
  toggleFilters(false);
  page = 0;
  load();
};
$("openFilters").onclick = () => toggleFilters(filter.hidden);
$("sortBy").onchange = () => { page = 0; load(); };
$("query").oninput = () => {
  clearTimeout(searchTimer);
  page = 0;
  searchTimer = setTimeout(load, 260);
};
document.querySelectorAll("[data-kind]").forEach(b => {
  b.onclick = () => { updateKind(b.dataset.kind); page = 0; load(); };
});
document.querySelectorAll("[data-view]").forEach(b => { b.onclick = () => go(b.dataset.view); });
$("refreshProfile").onclick = async () => {
  const button = $("refreshProfile");
  if (button.disabled) return;
  button.disabled = true;
  try { await load(true); }
  finally { button.disabled = false; }
};
$("closeForm").onclick = () => go(previous);
$("close").onclick = () => dialog.close();
dialog.onclose = () => {
  detailLoad?.abort();
  dialog.querySelectorAll?.("video").forEach(video => video.pause());
  detailUrls = resetUrls(detailUrls);
  $("detailBody").replaceChildren();
  syncBack();
};
document.addEventListener("click", e => {
  const link = e.target.closest("a");
  if (tg?.openTelegramLink && link?.href.startsWith("https://t.me/")) {
    e.preventDefault();
    tg.openTelegramLink(link.href);
  }
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && view !== "form" && !dialog.open) load();
});
tg?.ready();
tg?.expand();
tg?.BackButton?.onClick(() => {
  if (dialog.open) dialog.close();
  else go(view === "form" ? previous : "home");
});
syncForm();
if (new URLSearchParams(window.location?.search).get("section") === "nft") go("nft");
else load();
