"use strict";
const $ = (selector, root = document) => root.querySelector(selector);

function node(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}

function button(text, action) {
  const b = node("button", text, "secondary compact");
  b.type = "button";
  b.addEventListener("click", action);
  return b;
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-confirm]");
  if (b && !window.confirm(b.dataset.confirm)) e.preventDefault();
});
$(".menu")?.addEventListener("click", e => {
  const open = document.body.classList.toggle("nav-open");
  e.currentTarget.setAttribute("aria-expanded", String(open));
});

function editor(form) {
  const kind = form.dataset.kind,
    raw = $("#document");
  let doc = JSON.parse(raw.value);
  const sync = () => {
    raw.value = JSON.stringify(doc, null, 2);
  };

  function field(parent, object, key, title, type = "text", fallback = "") {
    const label = node("label", title),
      input = node(["long", "lines"].includes(type) ? "textarea" : "input");
    let value = object[key] ?? fallback;
    if (type === "checkbox") {
      input.type = type;
      input.checked = Boolean(value);
    } else {
      if (type === "number") {
        input.type = "number";
        input.min = "0";
      }
      input.value = type === "ids" ? value.join(", ") : type === "lines" ? value.join("\n") : value;
    }
    if (object[key] === undefined && fallback !== "") object[key] = fallback;
    if (key === "id" && object === doc && form.dataset.new === "0") input.readOnly = true;
    input.addEventListener("input", () => {
      object[key] = type === "checkbox" ? input.checked : type === "number" ? Number(input.value) :
        type === "ids" ? input.value.split(",").map(x => x.trim()).filter(Boolean).map(Number) :
        type === "lines" ? input.value.split("\n").map(x => x.trim()).filter(Boolean) : input.value;
      sync();
    });
    label.append(input);
    parent.append(label);
    return input;
  }

  function collection(parent, list, label, make, draw, remove) {
    list.forEach((item, index) => {
      const box = node("details", undefined, "part");
      box.open = list.length === 1;
      box.append(node("summary", label + " " + (index + 1) + " · " + (item.title || item.text || item.id || "")));
      const body = node("div", undefined, "stack");
      box.append(body);
      draw(body, item);
      const actions = node("div", undefined, "actions");
      for (const [text, to] of [
          ["↑ Выше", index - 1],
          ["↓ Ниже", index + 1]
        ]) {
        if (to >= 0 && to < list.length) actions.append(button(text, () => {
          [list[index], list[to]] = [list[to], list[index]];
          build();
        }));
      }
      if (remove) actions.append(button("Убрать вариант", () => {
        list.splice(index, 1);
        build();
      }));
      body.append(actions);
      parent.append(box);
    });
    parent.append(button("+ " + label, () => {
      list.push(make());
      build();
      parent.lastElementChild?.focus();
    }));
  }

  function concept(body, c) {
    field(body, c, "id", "ID концепта");
    field(body, c, "title", "Название");
    field(body, c, "source_question_ids", "Исходные номера через запятую", "ids", []);
    field(body, c, "explanation", "Объяснение", "long");
    field(body, c, "details", "Технические детали", "long");
    field(body, c, "common_mistake", "Типичная ошибка", "long");
    const ex = c.example ??= {};
    body.append(node("h3", "Практический пример"));
    for (const [key, title, type] of [
        ["language", "Язык кода", "text"],
        ["code", "Пример кода", "long"],
        ["output", "Ожидаемый вывод", "long"],
        ["scenario", "Сценарий без кода", "long"],
        ["outcome", "Результат сценария", "long"],
        ["walkthrough", "Пошаговое объяснение", "long"],
        ["illustration", "URL иллюстрации (HTTPS)", "text"],
        ["diagram", "Текстовая схема", "long"]
      ]) field(body, ex, key, title, type);
    const tableLabel = node("label", "Таблица · одна строка на линию, ячейки через |");
    const ta = node("textarea");
    ta.value = c.table ? [c.table.columns, ...c.table.rows].map(r => r.join(" | ")).join("\n") : "";
    ta.oninput = () => {
      const lines = ta.value.trim().split("\n").map(l => l.split("|").map(v => v.trim()));
      c.table = ta.value.trim() ? {
        columns: lines[0],
        rows: lines.slice(1)
      } : null;
      sync();
    };
    tableLabel.append(ta);
    body.append(tableLabel);
    const oral = c.interview ??= {};
    field(body, oral, "sample_answer", "Ответ на собеседовании", "long");
    field(body, oral, "follow_up", "Дополнительный вопрос");
    field(body, oral, "follow_up_answer", "Ответ на него", "long");
    field(body, c, "references", "Ссылки, по одной на строку", "lines", []);
    field(body, c, "archived", "Архивировать концепт", "checkbox", false);
  }

  function build() {
    const target = $("#editor-fields");
    target.replaceChildren();
    target.className = "stack";
    field(target, doc, "id", "Стабильный ID");
    if (kind !== "quiz") field(target, doc, "title", "Название");
    field(target, doc, "position", "Позиция в разделе", "number", 0);
    if (kind === "subject") field(target, doc, "course_id", "ID курса", "text", "python-backend");
    if (kind === "chapter" || kind === "quiz") field(target, doc, "subject_id", "ID предмета");
    if (kind === "chapter") {
      field(target, doc, "source_section_id", "Номер исходной секции", "number", 1);
      const label = node("label", "Доступность главы"),
        s = node("select");
      for (const [v, t] of [
          ["planned", "Запланирована"],
          ["published", "Опубликована"]
        ]) {
        const o = node("option", t);
        o.value = v;
        s.append(o);
      }
      s.value = doc.status || "planned";
      s.onchange = () => {
        doc.status = s.value;
        sync();
      };
      label.append(s);
      target.append(label);
    }
    if (kind === "lesson") {
      field(target, doc, "chapter_id", "ID главы");
      field(target, doc, "overview", "Введение", "long");
      field(target, doc, "practice", "Практика", "long");
      target.append(node("h3", "Концепты урока"));
      collection(target, doc.concepts ??= [], "Концепт", () => ({
        example: {},
        interview: {}
      }), concept, false);
    }
    if (kind === "quiz") {
      field(target, doc, "is_extra_practice", "Дополнительная практика", "checkbox", false);
      field(target, doc, "prompt", "Текст задания", "long");
      field(target, doc, "source_question_id", "Номер исходного вопроса", "number", 1);
      field(target, doc, "lesson_id", "ID урока");
      field(target, doc, "concept_id", "ID концепта");
      field(target, doc, "adaptation_reason", "Причина адаптации формулировки", "long");
      const addCode = button(doc.code ? "Убрать код" : "Добавить код", () => {
        doc.code = doc.code ? null : {
          language: "python",
          code: ""
        };
        build();
      });
      target.append(addCode);
      if (doc.code) {
        field(target, doc.code, "language", "Язык");
        field(target, doc.code, "code", "Код", "long");
      }
      collection(target, doc.options ??= [], "Вариант", () => ({}), (b, o) => {
        field(b, o, "id", "ID варианта");
        field(b, o, "text", "Ответ");
        field(b, o, "explanation", "Объяснение", "long");
      }, true);
      const label = node("label", "Правильный вариант"),
        select = node("select");

      function choices() {
        select.replaceChildren(node("option", ""));
        for (const o of doc.options) {
          const op = node("option", o.id + " · " + (o.text || ""));
          op.value = o.id || "";
          select.append(op);
        }
        select.value = doc.correct_option_id || "";
      }
      choices();
      select.addEventListener("focus", choices);
      select.onchange = () => {
        doc.correct_option_id = select.value;
        sync();
      };
      label.append(select);
      target.append(label);
    }
    sync();
    preview();
  }

  function codeBlock(parent, code) {
    const pre = node("pre"),
      keywords = /\b(def|class|if|else|for|while|return|import|from|in|True|False|None|async|await|print|SELECT|WHERE|FROM)\b/g;
    let last = 0;
    for (const m of String(code).matchAll(keywords)) {
      pre.append(document.createTextNode(String(code).slice(last, m.index)), node("strong", m[0]));
      last = m.index + m[0].length;
    }
    pre.append(document.createTextNode(String(code).slice(last)));
    parent.append(pre);
  }

  function webUrl(value, allowHttp = false) {
    if (typeof value !== "string" || !URL.canParse(value)) return null;
    const url = new URL(value);
    if (url.username || url.password) return null;
    if (url.protocol === "https:" || (allowHttp && url.protocol === "http:")) return url.href;
    return null;
  }

  function preview() {
    const p = $("#preview");
    if (!p) return;
    p.replaceChildren(node("h2", doc.title || doc.prompt || "Предпросмотр"));
    if (kind === "quiz") {
      if (doc.code?.code) codeBlock(p, doc.code.code);
      for (const o of doc.options || []) p.append(node("p", (o.id === doc.correct_option_id ? "✓ " : "○ ") + (o.text || "")), node("small", o.explanation || ""));
      return;
    }
    p.append(node("p", doc.overview || ""));
    for (const c of doc.concepts || []) {
      if (c.archived) continue;
      const ex = c.example || {};
      p.append(node("h3", c.title || ""), node("p", c.explanation || ""));
      if (ex.code) codeBlock(p, ex.code);
      if (ex.output) p.append(node("pre", ex.output));
      for (const v of [ex.scenario, ex.outcome, ex.walkthrough, c.details, c.common_mistake])
        if (v) p.append(node("p", v));
      if (ex.diagram) p.append(node("pre", ex.diagram));
      const illustration = webUrl(ex.illustration);
      if (illustration) {
        const im = node("img");
        im.src = illustration;
        im.alt = c.title || "Иллюстрация";
        im.loading = "lazy";
        p.append(im);
      }
      if (c.table) {
        const t = node("table");
        for (const row of [c.table.columns, ...c.table.rows]) {
          const tr = node("tr");
          for (const cell of row) tr.append(node("td", cell));
          t.append(tr);
        }
        p.append(t);
      }
      for (const v of Object.values(c.interview || {})) p.append(node("p", v));
      for (const url of c.references || []) {
        const href = webUrl(url, true);
        if (!href) continue;
        const a = node("a", url);
        a.href = href;
        a.rel = "noreferrer";
        p.append(a, node("br"));
      }
    }
    p.append(node("h3", "Практика"), node("p", doc.practice || ""));
  }
  $("#read-json").onclick = () => {
    try {
      doc = JSON.parse(raw.value);
      build();
    } catch {
      window.alert("Проверьте структуру JSON");
    }
  };
  $("#preview-btn")?.addEventListener("click", preview);
  build();
}
if ($("#editor")) editor($("#editor"));
if ($("#import")) {
  const form = $("#import"),
    out = $("#out"),
    apply = $("#apply");
  let receipt = "";
  form.oninput = () => {
    receipt = "";
    apply.disabled = true;
  };
  async function send(run) {
    try {
      let data;
      const file = $("#file").files[0],
        folder = Array.from($("#folder").files);
      if (file && folder.length) throw Error("Выберите файл или папку");
      if (file) {
        if (file.size > 8388608) throw Error("Максимум 8 МиБ");
        data = await file.text();
      } else if (folder.length) {
        const files = {};
        let size = 0;
        for (const f of folder) {
          const path = f.webkitRelativePath.split("/").slice(1).join("/");
          if (!/^(course\.json|questions\.json|(theory|tests)\/[\w.-]+\.json)$/.test(path)) continue;
          size += f.size;
          if (size > 8388608) throw Error("Максимум 8 МиБ");
          files[path] = JSON.parse(await f.text());
        }
        data = JSON.stringify({
          files
        });
      } else throw Error("Выберите файл или папку");
      const values = new URLSearchParams(new FormData(form));
      values.set("document", data);
      values.set("action", run ? "apply" : "preview");
      values.set("receipt", receipt);
      const r = await fetch("/admin/import", {
        method: "POST",
        body: values
      });
      if (!r.headers.get("content-type")?.includes("json")) throw Error("Обновите страницу и проверьте вход");
      const res = await r.json();
      if (!r.ok) throw Error(res.error);
      receipt = res.receipt;
      apply.disabled = run;
      out.textContent = (run ? "Импорт завершён" : "Предпросмотр") + " · Добавлено: " + (res.counts.added || 0) +
        ", изменено: " + (res.counts.changed || 0) + ", без изменений: " + (res.counts.same || 0) +
        "\n" + res.changes.join("\n");
    } catch (e) {
      out.textContent = e.message;
      apply.disabled = true;
    }
  }
  form.onsubmit = e => {
    e.preventDefault();
    send(false);
  };
  apply.onclick = () => {
    if (confirm("Применить проверенные изменения?")) send(true);
  };
}
