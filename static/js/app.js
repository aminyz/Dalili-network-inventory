// تغییر تم تیره/روشن (انتخاب کاربر ذخیره می‌شود؛ پیش‌فرض: تنظیم سیستم‌عامل)
document.addEventListener("click", function (event) {
  const button = event.target.closest("[data-theme-toggle]");
  if (!button) return;
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  document.documentElement.dataset.bsTheme = next;
  try { localStorage.setItem("theme", next); } catch (e) {}
  document.dispatchEvent(new CustomEvent("themechange", { detail: next }));
});

// میان‌بر «/» برای رفتن به جست‌وجوی سراسری
document.addEventListener("keydown", function (event) {
  if (event.key === "Escape") document.body.classList.remove("nav-open");
  if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
  const tag = (event.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select" || event.target.isContentEditable) return;
  const box = document.getElementById("global-search");
  if (box) { event.preventDefault(); box.focus(); box.select(); }
});

// منوی کشویی موبایل
(function () {
  const toggle = document.getElementById("nav-toggle");
  if (!toggle) return;
  toggle.addEventListener("click", function () { document.body.classList.toggle("nav-open"); });
  document.getElementById("scrim").addEventListener("click", function () { document.body.classList.remove("nav-open"); });
  document.getElementById("sidebar").addEventListener("click", function (event) {
    if (event.target.closest("a")) document.body.classList.remove("nav-open");
  });
})();

// انتخابگر تاریخ شمسی (تاریخ و ساعت؛ inputهایی که data-jdp-only-date دارند فقط تاریخ)
if (window.jalaliDatepicker) {
  jalaliDatepicker.startWatch({
    time: true,
    hasSecond: false,
    persianDigits: false,
    maxDate: "attr",
    zIndex: 2000,
    showCloseBtn: true,
    // فقط روی صفحه لمسی کیبورد باز نشود؛ روی دسکتاپ می‌شود تاریخ را تایپ کرد
    autoReadOnlyInput: window.matchMedia("(pointer: coarse)").matches,
  });
}

// فرم‌ست رابط‌های شبکه: افزودن و حذف ردیف
(function () {
  const list = document.getElementById("iface-list");
  if (!list) return;
  const total = document.getElementById("id_interfaces-TOTAL_FORMS");
  const template = document.getElementById("iface-empty");

  document.getElementById("add-iface").addEventListener("click", function () {
    const index = parseInt(total.value, 10);
    list.insertAdjacentHTML("beforeend", template.innerHTML.replaceAll("__prefix__", index));
    total.value = index + 1;
    const card = list.lastElementChild;
    const first = card.querySelector("input[type=text]");
    if (first) first.focus();
  });

  list.addEventListener("click", function (event) {
    const button = event.target.closest("[data-remove-iface]");
    if (!button) return;
    const card = button.closest("[data-iface]");
    const flag = card.querySelector("input[type=checkbox][name$='-DELETE']");
    if (flag) flag.checked = true;
    card.hidden = true;
  });
})();

// فرم دارایی: طبقه و اتاق بر اساس شعبه (و اتاق بر اساس طبقه) فیلتر می‌شوند
(function () {
  const wrapper = document.querySelector("[data-structure]");
  const branch = document.getElementById("id_branch");
  const floor = document.getElementById("id_floor");
  const room = document.getElementById("id_room");
  if (!wrapper || !branch || !floor || !room) return;

  function apply(select, predicate) {
    let selectedHidden = false;
    Array.from(select.options).forEach(function (option) {
      if (!option.value) return;
      const show = predicate(option);
      option.hidden = !show;
      option.disabled = !show;
      if (!show && option.selected) selectedHidden = true;
    });
    if (selectedHidden) select.value = "";
  }
  function refresh() {
    apply(floor, function (o) { return o.dataset.branch === branch.value; });
    apply(room, function (o) {
      return o.dataset.branch === branch.value && (!floor.value || o.dataset.floor === floor.value);
    });
  }
  branch.addEventListener("change", refresh);
  floor.addEventListener("change", refresh);
  refresh();
})();
