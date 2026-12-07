// The review page: reads the lists from the API and sends each decision back.
// Filed texts are always put on the page as text, never as HTML.

const views = ["summary", "occupations", "employers", "held"];

function make(tag, options = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === "text") node.textContent = value;
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) node.append(child);
  return node;
}

async function api(path, body) {
  const options = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {};
  const answer = await fetch(path, options);
  const data = await answer.json();
  if (!answer.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((item) => item.msg).join("; ") : data.detail;
    throw new Error(detail || "الطلب ما نجح");
  }
  return data;
}

function say(text, isError = false) {
  const message = document.getElementById("message");
  message.textContent = text;
  message.className = isError ? "message error" : "message";
  message.hidden = false;
}

function sourceField(placeholder) {
  const input = make("input", { type: "text", placeholder });
  return { input, block: make("div", { class: "grow" }, [make("label", { text: "المصدر: شو قرأت وأثبت القرار؟" }), input]) };
}

async function send(button, path, body, done) {
  if (body.source.trim().length < 10) {
    say("اكتب المصدر أول: شو قرأت وأثبت القرار؟ كل قرار لازم يكون إله مصدر.", true);
    return;
  }
  button.disabled = true;
  try {
    await api(path, body);
    say("انحفظ القرار في ملف القواعد. شغّل clean.py من جديد عشان البيانات تتبعه.");
    await done();
    await showSummary();
  } catch (error) {
    say(error.message, true);
    button.disabled = false;
  }
}

async function showSummary() {
  const summary = await api("/api/summary");
  document.getElementById("count-occupations").textContent = summary.occupations;
  document.getElementById("count-employers").textContent = summary.employer_spellings;
  document.getElementById("count-held").textContent = summary.held_filings;

  const number = (value, label) => make("div", { class: "number" }, [make("b", { text: value }), make("span", { text: label })]);
  const checks = summary.quality_checks;
  const checksText = checks.passed === null ? "ما في تشغيل بعد" : checks.passed ? "نجحت" : "فشلت";
  const view = document.getElementById("view-summary");
  view.replaceChildren(
    make("div", { class: "numbers" }, [
      number(summary.occupations, "مهنة بدون تصنيف"),
      number(summary.employer_spellings, "مجموعة أسماء شركات للمراجعة"),
      number(summary.held_filings, `سجل معلّق (${summary.held_names} اسم)`),
      number(checksText, `فحوص الجودة، ${Number(checks.rows).toLocaleString("en")} سجل`),
    ]),
  );
  for (const issue of checks.issues || []) view.append(make("p", { class: "warn", text: issue }));

  const files = summary.unsaved_rule_files;
  const card = make("div", { class: "card" }, [make("h2", { text: "قرارات لسا ما انحفظت في git" })]);
  if (files.length === 0) {
    card.append(make("p", { class: "note", text: "ما في. كل ملفات القواعد زي آخر commit." }));
  } else {
    for (const file of files) card.append(make("p", { class: "latin", text: file }));
    card.append(make("p", { class: "note", text: "بعد ما تخلص: شغّل clean.py ثم geocode.py ثم resolve.py --apply، راجع الفروق، واعمل commit." }));
  }
  view.append(card);
}

async function showOccupations() {
  const [occupations, categories] = await Promise.all([api("/api/occupations"), api("/api/categories")]);
  const view = document.getElementById("view-occupations");
  view.replaceChildren();
  if (occupations.length === 0) {
    view.append(make("p", { class: "empty", text: "ما في مهن جديدة. كل مهنة في آخر تشغيل إلها تصنيف." }));
    return;
  }
  for (const item of occupations) {
    const select = make("select");
    for (const category of categories) {
      const option = make("option", { value: category, text: category });
      option.selected = category === item.suggested_category;
      select.append(option);
    }
    const source = sourceField("مثال: نفس المتبرع كاتب REGISTERED NURSE في باقي سجلاته");
    const button = make("button", { class: "act", text: "احفظ التصنيف" });
    button.addEventListener("click", () =>
      send(button, "/api/occupations", { occupation: item.occupation, category: select.value, source: source.input.value }, showOccupations),
    );
    view.append(
      make("div", { class: "card" }, [
        make("h2", { class: "latin", text: item.occupation }),
        make("p", { class: "note", text: `${item.filings} سجل. الاقتراح من آخر كلمة معروفة في النص: ${item.suggested_category}` }),
        make("div", { class: "row" }, [make("div", { class: "grow" }, [make("label", { text: "التصنيف" }), select]), source.block, button]),
      ]),
    );
  }
}

function filersTable(filers) {
  const table = make("table", {}, [
    make("tr", {}, ["المتبرع", "المدينة", "الولاية", "المهنة", "سجلات"].map((title) => make("th", { text: title }))),
  ]);
  for (const filer of filers) {
    table.append(
      make("tr", {}, [
        make("td", { class: "latin", text: filer.contributor_name }),
        make("td", { class: "latin", text: filer.contributor_city }),
        make("td", { class: "latin", text: filer.contributor_state }),
        make("td", { class: "latin", text: filer.contributor_occupation }),
        make("td", { text: filer.filings }),
      ]),
    );
  }
  return make("div", { class: "scroll" }, [table]);
}

async function showEmployers() {
  const groups = await api("/api/employer-spellings");
  const view = document.getElementById("view-employers");
  view.replaceChildren();
  if (groups.length === 0) {
    view.append(make("p", { class: "empty", text: "ما في أسماء شركات للمراجعة." }));
    return;
  }
  groups.forEach((group, index) => {
    const card = make("div", { class: "card" }, [
      make("h2", { class: "latin", text: group.maybe_one_company }),
      make("p", { class: "note", text: `ممكن يكونوا شركة وحدة. الفرق: ${group.apart_by}. اقرأ مين بيكتب كل اسم قبل ما تقرر.` }),
    ]);
    group.names.forEach((name, position) => {
      const radio = make("input", { type: "radio", name: `keep-${index}`, value: name.employer });
      radio.checked = position === 0;
      card.append(
        make("label", { class: "name-choice" }, [
          radio,
          make("span", { class: "latin", text: name.employer }),
          make("span", { class: "note", text: `${name.filings} سجل، ${name.donors} متبرع` }),
        ]),
        filersTable(name.filers),
      );
    });
    const source = sourceField("مثال: نفس العائلة ونفس المدينة بتكتب الاسمين");
    const join = make("button", { class: "act", text: "شركة وحدة، احفظ الاسم المختار" });
    const apart = make("button", { class: "act second", text: "شركات مختلفة" });
    const employers = group.names.map((name) => name.employer);
    join.addEventListener("click", () => {
      const canonical = card.querySelector(`input[name="keep-${index}"]:checked`).value;
      const variants = employers.filter((employer) => employer !== canonical);
      send(join, "/api/employer-spellings/join", { canonical, variants, source: source.input.value }, showEmployers);
    });
    apart.addEventListener("click", () =>
      send(apart, "/api/employer-spellings/apart", { maybe_one_company: group.maybe_one_company, employers, source: source.input.value }, showEmployers),
    );
    card.append(make("div", { class: "row" }, [source.block, join, apart]));
    view.append(card);
  });
}

async function showHeld() {
  const held = await api("/api/held");
  const view = document.getElementById("view-held");
  view.replaceChildren(
    make("p", { class: "note", text: "سجلات ما انثبت صاحبها، فما بتنحسب لأي متبرع. للقراءة فقط: قرار الهوية بينكتب في donor_identity_rules.csv مع إثباته." }),
  );
  if (held.length === 0) {
    view.append(make("p", { class: "empty", text: "ما في سجلات معلّقة." }));
    return;
  }
  for (const entry of held) {
    view.append(
      make("div", { class: "card" }, [
        make("h2", { class: "latin", text: entry.name }),
        make("p", { class: "note latin", text: `${entry.city}, ${entry.state}` }),
        make("p", { text: `${entry.filings} سجل، $${entry.total.toLocaleString("en")}، من ${entry.first_date} لـ ${entry.last_date}` }),
        make("p", { class: "note latin", text: entry.reason || "" }),
      ]),
    );
  }
}

const loaders = { summary: showSummary, occupations: showOccupations, employers: showEmployers, held: showHeld };

async function open(view) {
  for (const name of views) {
    document.getElementById(`view-${name}`).hidden = name !== view;
    document.querySelector(`.tab[data-view="${name}"]`).setAttribute("aria-selected", String(name === view));
  }
  try {
    await loaders[view]();
  } catch (error) {
    say(error.message, true);
  }
}

for (const tab of document.querySelectorAll(".tab")) tab.addEventListener("click", () => open(tab.dataset.view));
open("summary");
