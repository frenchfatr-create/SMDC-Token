"use strict";

// XMLHttpRequest exposes both upload and download byte counts in Telegram WebViews.
const Transfers = (() => {
  const MB = 1024 * 1024;
  const mb = size => (size / MB).toLocaleString("ru-RU", { maximumFractionDigits: 1 }) + " МБ";
  const formats = {
    mp4: "video/mp4", mov: "video/quicktime", webm: "video/webm",
    jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png"
  };

  function describe(file) {
    const type = Object.values(formats).includes(file.type)
      ? file.type : formats[file.name.split(".").pop().toLowerCase()];
    if (!type) throw new Error("Выбери MP4, MOV, WebM, JPEG или PNG");
    if (!file.size) throw new Error("Выбран пустой файл");
    const video = type.startsWith("video/");
    if (file.size > (video ? 500 : 5) * MB) {
      throw new Error(video ? "Видео больше 500 МБ" : "Фото больше 5 МБ");
    }
    return { type, size: file.size };
  }

  function meter(parent) {
    const ring = el("span", "ring");
    const value = el("span");
    const title = el("b");
    const caption = el("small");
    const text = el("div");
    text.append(title, caption);
    ring.append(value);
    ring.setAttribute("role", "progressbar");
    parent.replaceChildren(ring, text);
    return (label, percent, detail = "") => {
      const known = Number.isFinite(percent);
      const amount = known ? Math.max(0, Math.min(100, Math.floor(percent))) : 0;
      ring.classList.toggle("spinning", !known);
      ring.style.setProperty("--sweep", amount * 3.6 + "deg");
      ring.setAttribute("aria-label", label);
      if (known) ring.setAttribute("aria-valuenow", String(amount));
      else ring.removeAttribute("aria-valuenow");
      value.textContent = known ? amount + "%" : "";
      title.textContent = label;
      caption.textContent = detail;
    };
  }

  function transfer(url, signal, onBytes, chunk = null) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const stop = () => xhr.abort();
      const cancelled = () => reject(new DOMException("Загрузка отменена", "AbortError"));
      if (signal.aborted) return cancelled();
      const counter = chunk ? xhr.upload : xhr;
      counter.onprogress = e => onBytes(e.loaded, e.lengthComputable ? e.total : 0);
      xhr.open(chunk ? "PUT" : "GET", url);
      xhr.setRequestHeader("X-Telegram-Init-Data", initData);
      xhr.timeout = 150000;
      xhr.responseType = chunk ? "json" : "blob";
      xhr.onload = () => {
        if (xhr.status === 200 && xhr.response) return resolve(xhr.response);
        const fallback = xhr.status === 413 ? "Сервер отклонил размер файла" : "Ошибка передачи файла";
        reject(Object.assign(new Error(xhr.response?.error || fallback), { status: xhr.status }));
      };
      xhr.ontimeout = xhr.onerror = () => reject(new Error("Соединение прервано"));
      xhr.onabort = cancelled;
      xhr.onloadend = () => signal.removeEventListener("abort", stop);
      signal.addEventListener("abort", stop, { once: true });
      xhr.send(chunk);
    });
  }

  async function video(url, target, signal) {
    const update = meter(target);
    update("Получаем видео");
    return transfer(url, signal, (loaded, total) =>
      update("Загрузка видео", total ? 100 * loaded / total : null,
             total ? mb(loaded) + " из " + mb(total) : mb(loaded)));
  }

  async function control(url, method, signal, payload) {
    const response = await fetch(url, {
      method, signal, cache: "no-store",
      headers: { ...headers, "Content-Type": "application/json" },
      body: payload ? JSON.stringify(payload) : undefined
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.state) {
      throw Object.assign(new Error(data.error || "Не удалось проверить загрузку"),
                          { status: response.status });
    }
    return data;
  }

  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

  async function upload(files, fields, key, signal) {
    const url = "/api/uploads/" + key;
    const total = files.reduce((sum, f) => sum + f.size, 0);
    const update = meter($("uploadMeter"));
    const cancel = $("cancelUpload");
    const progress = (i, loaded) => {
      const sent = files.slice(0, i).reduce((sum, f) => sum + f.size, loaded);
      update("Загрузка " + (i + 1) + " из " + files.length, 100 * sent / total,
             mb(sent) + " из " + mb(total));
    };
    async function retry(action) {
      for (let attempt = 0; ; attempt++) {
        try {
          if (signal.aborted) throw new DOMException("Отменено", "AbortError");
          return await action();
        } catch (e) {
          if (signal.aborted || (e.status && e.status < 500) || attempt === 3) throw e;
          update("Восстанавливаем связь", null, "Попытка " + (attempt + 1) + " из 3");
          await wait(800 * 2 ** attempt);
        }
      }
    }
    update("Проверяем файлы", null, mb(total));
    const info = { ...fields, files: files.map(describe) };
    let job = await retry(() => control(url, "POST", signal, info));
    while (job.state === "uploading") {
      const { index, offset, chunk_size } = job;
      const chunk = files[index].slice(offset, offset + chunk_size);
      progress(index, offset);
      // A repeated PUT reports the server's next offset even if its previous
      // response was lost. Never append a duplicate chunk locally.
      job = await retry(() => transfer(url + "?index=" + index + "&offset=" + offset,
        signal, loaded => progress(index, offset + loaded), chunk));
    }
    cancel.hidden = true;
    while (job.state !== "done") {
      if (job.state === "error") throw Object.assign(new Error(job.error), { status: 422 });
      const label = {
        queued: "В очереди на обработку", encoding: "Подготовка видео",
        sending: "Передача в Telegram", saving: "Сохраняем объявление"
      }[job.state];
      const detail = job.state === "encoding" || job.state === "sending"
        ? "Файл " + (job.index + 1) + " из " + files.length : "Загружено " + mb(total);
      update(label, job.state === "encoding" ? job.percent : null, detail);
      await wait(1100);
      job = await retry(() => control(url, "GET", signal));
    }
    return job;
  }

  function key() {
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
  }

  return { video, upload, mb, describe, key,
           cancel: key => control("/api/uploads/" + key, "DELETE") };
})();
