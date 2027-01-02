"use strict";

const Gifts = (() => {
  // Collection identifiers adapted from Gift Club (CC BY 4.0, snapshot 2026-11-08).
  // https://gift-club.github.io/telegram-gifts-dataset/gift-collections/
  // Russian search terms and display order are specific to SMDC.
  const normalize = value => value.toLowerCase().replaceAll("ё", "е").replace(/[^a-zа-я0-9]/g, "");
  const collections = [
    ["Plush Pepe", "плюшевый пепе лягушка"],
    ["Durov’s Cap", "кепка дурова"],
    ["Heart Locket", "медальон сердце"],
    ["Precious Peach", "персик"],
    ["Jelly Bunny", "кролик заяц"],
    ["Santa Hat", "шапка санты"],
    ["Snow Globe", "снежный шар"],
    ["Astral Shard", "осколок"],
    ["Neko Helmet", "кошачий шлем"],
    ["Toy Bear", "плюшевый мишка медведь"],
    ["Signet Ring", "печатка кольцо"],
    ["Sakura Flower", "цветок сакуры"],
    ["Algorithm Cup", "кубок алгоритм"],
    ["Artisan Brick", "кирпич"],
    ["B-Day Candle", "свеча на день рождения"],
    ["Berry Box", "коробка ягод"],
    ["Big Year", "год"],
    ["Bling Binky", "соска"],
    ["Bonded Ring", "кольцо"],
    ["Bow Tie", "галстук бабочка"],
    ["Bunny Muffin", "кекс зайчик"],
    ["Candy Cane", "леденец трость"],
    ["Chill Flame", "холодное пламя"],
    ["Clover Pin", "клевер"],
    ["Cookie Heart", "печенье сердце"],
    ["Crystal Ball", "хрустальный шар"],
    ["Cupid Charm", "амулет купидона"],
    ["Desk Calendar", "календарь"],
    ["Diamond Ring", "кольцо с бриллиантом"],
    ["Durov’s Glasses", "очки дурова"],
    ["Easter Egg", "пасхальное яйцо"],
    ["Electric Skull", "электрический череп"],
    ["Eternal Candle", "свеча"],
    ["Eternal Rose", "роза"],
    ["Evil Eye", "глаз"],
    ["Faith Amulet", "амулет"],
    ["Fine Pen", "ручка"],
    ["Flying Broom", "метла"],
    ["Fresh Socks", "носки"],
    ["Gem Signet", "перстень"],
    ["Genie Lamp", "лампа джинна"],
    ["Ginger Cookie", "пряник"],
    ["Hanging Star", "звезда"],
    ["Happy Brownie", "брауни"],
    ["Heroic Helmet", "шлем героя"],
    ["Hex Pot", "котелок"],
    ["Holiday Drink", "праздничный напиток"],
    ["Homemade Cake", "торт"],
    ["Hypno Lollipop", "леденец"],
    ["Ice Cream", "мороженое"],
    ["Input Key", "клавиша"],
    ["Instant Ramen", "рамен лапша"],
    ["Intelligence Cup", "кубок интеллект"],
    ["Ion Gem", "кристалл"],
    ["Ionic Dryer", "фен"],
    ["Jack-in-the-Box", "шкатулка"],
    ["Jester Hat", "шутовской колпак"],
    ["Jingle Bells", "бубенцы колокольчики"],
    ["Jolly Chimp", "шимпанзе"],
    ["Joyful Bundle", "свёрток"],
    ["Khabib’s Papakha", "папаха хабиба"],
    ["Kissed Frog", "лягушка"],
    ["Liberty Figure", "статуя свободы"],
    ["Light Sword", "световой меч"],
    ["Lol Pop", "леденец"],
    ["Loot Bag", "сумка"],
    ["Love Candle", "свеча любви"],
    ["Love Potion", "зелье любви"],
    ["Low Rider", "машина"],
    ["Lucky Locket", "медальон удачи"],
    ["Lunar Snake", "лунная змея"],
    ["Lush Bouquet", "букет"],
    ["Mad Pumpkin", "тыква"],
    ["Magic Potion", "волшебное зелье"],
    ["Mighty Arm", "рука"],
    ["Mini Oscar", "оскар"],
    ["Mirage Lamp", "лампа мираж"],
    ["Money Pot", "горшок"],
    ["Mood Pack", "настроение"],
    ["Moon Pendant", "лунная подвеска"],
    ["Mousse Cake", "торт"],
    ["Nail Bracelet", "браслет"],
    ["Party Sparkler", "бенгальский огонь"],
    ["Perfume Bottle", "духи"],
    ["Pet Snake", "змея"],
    ["Pool Float", "круг"],
    ["Pretty Posy", "букет цветов"],
    ["Rare Bird", "птица"],
    ["Record Player", "проигрыватель"],
    ["Resistance Dog", "собака"],
    ["Restless Jar", "банка"],
    ["Scared Cat", "кот"],
    ["Sharp Tongue", "язык"],
    ["Skull Flower", "череп цветок"],
    ["Sky Stilettos", "туфли"],
    ["Sleigh Bell", "колокольчик"],
    ["Snake Box", "коробка змея"],
    ["Snoop Cigar", "сувенир снупа"],
    ["Snoop Dogg", "снуп догг"],
    ["Snow Mittens", "варежки"],
    ["Spiced Wine", "зимний напиток"],
    ["Spring Basket", "корзина"],
    ["Spy Agaric", "мухомор"],
    ["Star Notepad", "блокнот"],
    ["Stellar Rocket", "ракета"],
    ["Surge Board", "доска"],
    ["Swag Bag", "сумка"],
    ["Swiss Watch", "часы"],
    ["Tama Gadget", "тамагочи"],
    ["Timeless Book", "книга"],
    ["Top Hat", "цилиндр шляпа"],
    ["Trapped Heart", "сердце"],
    ["UFC Strike", "юфс"],
    ["Valentine Box", "валентинка"],
    ["Vice Cream", "мороженое"],
    ["Victory Medal", "медаль"],
    ["Vintage Cigar", "винтаж"],
    ["Voodoo Doll", "кукла вуду"],
    ["Westside Sign", "жест"],
    ["Whip Cupcake", "кекс"],
    ["Winter Wreath", "венок"],
    ["Witch Hat", "шляпа ведьмы"],
    ["Xmas Stocking", "рождественский носок"],
  ].map(([title, alias], index) => ({
    title, alias: normalize(alias), slug: normalize(title),
    name: title.replace(/[^a-zA-Z0-9]/g, ""), hue: [157, 214, 333, 19, 278, 356, 194, 247][index % 8]
  }));
  const winter = new Set(["santahat", "snowglobe", "snowmittens", "sleighbell", "jinglebells",
    "winterwreath", "xmasstocking", "candycane", "gingercookie", "partysparkler", "bigyear", "holidaydrink"]);
  const pageSize = 12;
  let filter = "all", page = 0, storageKey, saved;
  const validNumber = value => /^[1-9][0-9]{0,9}$/.test(value) && Number(value) <= 2147483647;

  function find(raw) {
    // A pasted link is text only. Never fetch a URL supplied by the user.
    const value = raw.trim();
    const link = value.match(/^(?:https?:\/\/)?t\.me\/nft\/([a-z0-9]+)-([0-9]+)\/?(?:[?#].*)?$/i);
    const parts = link || value.match(/^(.+?)\s*(?:[#№-]|\s)\s*([0-9]+)$/);
    const number = parts?.[2];
    const query = normalize(parts ? parts[1] : value);
    if ((number && !validNumber(number)) || (value && !query) || (!link && /[/:]/.test(value))) {
      return { items: [] };
    }
    const items = collections.filter(item => {
      if (filter === "winter" && !winter.has(item.slug)) return false;
      if (filter === "saved" && !saved.has(item.slug)) return false;
      if (link) return item.slug === query;
      return item.slug.includes(query) || item.alias.includes(query);
    });
    if ($("giftSort").value === "az") items.sort((a,b) => a.title.localeCompare(b.title, "en"));
    if (link && !items.length && filter === "all" && /^[a-z][a-z0-9]{0,62}$/i.test(link[1])) {
      // A newer collection may be missing from the bundled index.
      items.push({ title:link[1], name:link[1], slug:query, hue:210, direct:true });
    }
    return { items, number };
  }

  function picture(item, gift) {
    const box = el("span", gift ? "giftArt giftPortrait" : "giftArt");
    box.style.setProperty("--hue", item.hue);
    if (gift) {
      box.style.setProperty("--center", gift.center);
      box.style.setProperty("--edge", gift.edge);
    }
    box.append(icon("gift"));
    if (item.direct && !gift) return box;
    const image = el("img");
    image.alt = "";
    image.loading = gift ? "eager" : "lazy";
    image.referrerPolicy = "no-referrer";
    const source = "https://nft.fragment.com/gift/" + item.slug + "-";
    let fallback = gift ? gift.thumbnail : source + "1.small.jpg";
    image.onload = () => box.classList.add("ready");
    image.onerror = () => {
      if (!fallback) {
        image.remove();
        if (gift) box.append(el("small", "", "Изображение недоступно"));
        return;
      }
      image.className = gift ? "sticker" : "full";
      image.src = fallback;
      fallback = null;
    };
    if (gift) image.className = "full";
    image.src = gift ? source + gift.number + ".medium.jpg"
                     : "https://fragment.com/file/gifts/" + item.slug + "/thumb.webp";
    box.append(image);
    return box;
  }

  function card(item, number) {
    const tile = el("article", "card giftCard");
    const open = button("", () => inspect(item, number || "1"), "open");
    open.setAttribute("aria-label", item.title + (number ? " №" + number : ""));
    open.append(picture(item), el("b", "", item.title + (number ? " #" + number : "")));
    tile.append(open);
    if (item.direct) return tile;
    const like = button("", () => {
      if (saved.has(item.slug)) saved.delete(item.slug);
      else saved.add(item.slug);
      try { localStorage.setItem(storageKey, JSON.stringify([...saved])); }
      catch { toast("Сохранено только до закрытия приложения"); }
      if (filter === "saved") render();
      else refresh();
    }, "like");
    function refresh() {
      const active = saved.has(item.slug);
      like.setAttribute("aria-pressed", String(active));
      like.setAttribute("aria-label", (active ? "Убрать из сохранённых " : "Сохранить ") + item.title);
    }
    refresh();
    like.append(icon("heart"));
    tile.append(like);
    return tile;
  }

  function render() {
    const { items, number } = find($("giftQuery").value);
    const count = items.length;
    const pages = Math.ceil(count / pageSize);
    page = Math.min(page, Math.max(0, pages - 1));
    $("giftCount").textContent = (number ? "Поиск · " : "Коллекции · ") + count;
    for (const b of document.querySelectorAll("[data-gifts]")) {
      b.setAttribute("aria-pressed", String(filter === b.dataset.gifts));
    }
    const grid = $("giftGrid"), pager = $("giftPager");
    pager.replaceChildren();
    grid.replaceChildren(...items.slice(page * pageSize, (page + 1) * pageSize).map(item => card(item, number)));
    if (!count) {
      const blank = filter === "saved" && !saved.size;
      grid.append(empty("gift", blank ? "Пока нет сохранённых" : "Ничего не найдено",
        blank ? "Нажми на сердечко, чтобы сохранить коллекцию на этом устройстве."
              : "Попробуй другое название, номер с названием или ссылку t.me/nft/…",
        "Все коллекции", () => { $("giftQuery").value = ""; reset("all"); }));
    }
    if (pages <= 1) return;
    function turn(by) {
      page += by;
      render();
      $("nftView").scrollIntoView();
    }
    if (page) pager.append(button("←", () => turn(-1)));
    pager.append(el("small", "", (page + 1) + " / " + pages));
    if (page + 1 < pages) pager.append(button("→", () => turn(1)));
  }

  function reset(next) {
    page = 0;
    filter = next;
    render();
  }

  function frequency(part) {
    if (part.rarity) return ({uncommon:"Необычная", rare:"Редкая", epic:"Эпическая",
                             legendary:"Легендарная"})[part.rarity] || part.rarity;
    return part.per_mille > 0 ? String(part.per_mille / 10).replace(".", ",") + "%" : "—";
  }

  function album(item, data) {
    const key = storageKey + ".album." + item.slug + "." + data.number;
    const panel = el("section", "stack");
    const gallery = el("div", "gallery");
    gallery.style.minWidth = "0";
    const hint = el("small");
    const note = el("textarea");
    note.placeholder = "Описание подарка";
    note.maxLength = 500;
    note.setAttribute("aria-label", note.placeholder);
    const files = el("input");
    files.type = "file";
    files.multiple = true;
    files.accept = "image/png,image/jpeg,image/webp";
    files.setAttribute("aria-label", "Добавить скриншоты");
    const status = el("small");
    status.setAttribute("role", "status");
    let photos = [];
    try {
      const record = JSON.parse(localStorage.getItem(key) || "{}");
      note.value = String(record.note || "").slice(0, 500);
      photos = (record.photos || []).filter(p => typeof p === "string" && p.startsWith("data:image/jpeg;base64,")).slice(0, 5);
    } catch { status.textContent = "Не удалось прочитать альбом."; }

    function draw() {
      gallery.replaceChildren(picture(item, data));
      for (const [i, src] of photos.entries()) {
        const slide = el("div", "stack");
        const img = el("img");
        img.src = src;
        img.alt = "Скриншот " + (i + 1);
        img.style.cssText = "width:100%;height:30dvh;object-fit:contain";
        slide.append(img, button("Убрать фото " + (i + 1), () => {
          photos.splice(i, 1);
          draw();
          status.textContent = "Сохрани изменения.";
        }));
        gallery.append(slide);
      }
      hint.textContent = photos.length ? "Листай → · Скриншоты " + photos.length + " из 5" : "До 5 скриншотов · Только на этом устройстве";
    }
    const save = button("Сохранить на устройстве", () => {
      try {
        if (photos.length || note.value.trim()) localStorage.setItem(key, JSON.stringify({photos, note: note.value}));
        else localStorage.removeItem(key);
        status.textContent = "Сохранено на этом устройстве";
      } catch { status.textContent = "Не удалось сохранить. Проверь свободное место или убери часть фото."; }
    }, "primary");
    files.onchange = async () => {
      const batch = Array.from(files.files);
      files.value = "";
      if (batch.length + photos.length > 5) {
        status.textContent = "Можно добавить максимум 5 скриншотов.";
        return;
      }
      files.disabled = save.disabled = true;
      status.textContent = "Обработка…";
      try {
        const additions = [];
        for (const file of batch) {
          if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 10485760) throw Error();
          const img = new Image();
          const url = URL.createObjectURL(file);
          try {
            img.src = url;
            await img.decode();
            const canvas = document.createElement("canvas");
            const scale = Math.min(1, 1200 / Math.max(img.naturalWidth, img.naturalHeight));
            canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
            canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
            canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
            const src = canvas.toDataURL("image/jpeg", 0.8);
            if (!src.startsWith("data:image/jpeg;base64,")) throw Error();
            additions.push(src);
          } finally { URL.revokeObjectURL(url); }
        }
        photos.push(...additions);
        draw();
        status.textContent = "Сохрани изменения.";
      } catch { status.textContent = "Выбери PNG, JPEG или WebP до 10 МБ на файл."; }
      finally { files.disabled = save.disabled = false; }
    };
    draw();
    panel.append(gallery, hint, el("b", "", data.title + " #" + data.number), note,
      el("small", "", "Личный альбом · Фото и описание видны только тебе на этом устройстве"), files, save, status);
    if (!item.direct) {
      const favorite = button("", () => {
        if (saved.has(item.slug)) saved.delete(item.slug);
        else saved.add(item.slug);
        try { localStorage.setItem(storageKey, JSON.stringify([...saved])); }
        catch { toast("Сохранено только до закрытия приложения"); }
        refresh();
        render();
      });
      function refresh() {
        favorite.textContent = saved.has(item.slug) ? "♥ Убрать коллекцию из избранного" : "♡ В избранное · коллекция";
        favorite.setAttribute("aria-pressed", String(saved.has(item.slug)));
      }
      refresh();
      panel.append(favorite);
    }
    return panel;
  }

  async function inspect(item, number) {
    detailLoad?.abort();
    detailLoad = new AbortController();
    const signal = detailLoad.signal;
    const body = $("detailBody");
    $("actionError").textContent = "";
    $("detailTitle").textContent = item.title + " #" + number;
    const form = el("form", "giftNumber");
    const input = el("input");
    input.inputMode = "numeric";
    input.maxLength = 10;
    input.value = number;
    input.setAttribute("aria-label", "Номер подарка");
    const submit = el("button", "primary", "Показать");
    submit.type = "submit";
    form.append(el("b", "", "№"), input, submit);
    form.onsubmit = event => {
      event.preventDefault();
      if (!validNumber(input.value.trim())) {
        $("actionError").textContent = "Введи целый номер от 1 до 2 147 483 647.";
        return;
      }
      inspect(item, input.value.trim());
    };
    const info = el("div", "giftInfo");
    info.style.gridTemplateColumns = "minmax(0,1fr)";
    info.setAttribute("role", "status");
    info.append(el("p", "", "Загружаем подарок из Telegram…"));
    body.replaceChildren(form, info);
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    syncBack();
    try {
      const { data } = await api("gifts/" + item.name + "-" + number, null, signal);
      if (signal.aborted) return;
      $("detailTitle").textContent = data.title + " #" + data.number;
      $("actionError").textContent = "";
      info.replaceChildren(album(item, data));
      for (const [label, part] of [["Модель", data.model], ["Фон", data.backdrop], ["Символ", data.symbol]]) {
        const row = el("div", "giftTrait");
        row.append(el("small", "", label), el("b", "", part.name), el("span", "", frequency(part)));
        info.append(row);
      }
      if (data.burned) info.append(el("small", "", "Этот экземпляр использован для создания другого подарка."));
    } catch (error) {
      if (!signal.aborted) info.replaceChildren(el("p", "", error.message),
        button("Повторить", () => inspect(item, number)));
    }
  }

  function show(uid) {
    const key = "smdc.gifts." + uid;
    if (key !== storageKey) {
      storageKey = key;
      try { saved = new Set(JSON.parse(localStorage.getItem(key) || "[]")); }
      catch { saved = new Set(); }
      $("giftQuery").oninput = $("giftSort").onchange = () => reset(filter);
      $("giftQuery").onkeydown = event => {
        if (event.key !== "Enter") return;
        const {items, number} = find(event.target.value);
        if (items.length === 1) inspect(items[0], number || "1");
      };
      for (const b of document.querySelectorAll("[data-gifts]")) b.onclick = () => reset(b.dataset.gifts);
    }
    render();
  }
  return { show };
})();
