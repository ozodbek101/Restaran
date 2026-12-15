// Kichik yordamchi skriptlar. Sahifalar JavaScript'siz ham ishlaydi.
(function () {
  "use strict";

  // Telefonda jadval kataklariga ustun nomini yozamiz (.stack jadvallar uchun).
  document.querySelectorAll("table.stack").forEach(function (table) {
    var heads = Array.prototype.map.call(table.querySelectorAll("thead th"), function (th) {
      return th.textContent.trim();
    });
    table.querySelectorAll("tbody tr").forEach(function (tr) {
      var i = 0;
      Array.prototype.forEach.call(tr.children, function (td) {
        if (!td.hasAttribute("data-l")) td.setAttribute("data-l", heads[i] || "");
        i += td.colSpan || 1;
      });
    });
  });

  // Telefonda chap menyuni ochish/yopish.
  var side = document.getElementById("side");
  var burger = document.querySelector("[data-side-open]");
  var setSide = function (open) {
    document.body.classList.toggle("side-open", open);
    if (burger) burger.setAttribute("aria-expanded", open ? "true" : "false");
    if (open && side) { var first = side.querySelector(".side-nav a"); if (first) first.focus(); }
    if (!open && burger && side && side.contains(document.activeElement)) burger.focus();
  };
  if (burger) burger.addEventListener("click", function () { setSide(true); });
  document.querySelectorAll("[data-side-close]").forEach(function (el) {
    el.addEventListener("click", function () { setSide(false); });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && document.body.classList.contains("side-open")) setSide(false);
  });

  // Tungi / kunduzgi rejim tugmasi (oy / quyosh).
  var root = document.documentElement;
  var syncTheme = function () {
    var label = root.getAttribute("data-theme") === "dark" ? "Kunduzgi rejimga o'tish" : "Tungi rejimga o'tish";
    document.querySelectorAll("[data-theme-toggle]").forEach(function (b) {
      b.setAttribute("aria-label", label);
      b.setAttribute("title", label);
    });
  };
  document.querySelectorAll("[data-theme-toggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem("ombor-theme", next); } catch (e) {}
      syncTheme();
    });
  });
  // Foydalanuvchi o'zi tanlamagan bo'lsa, qurilma sozlamasi o'zgarishiga ergashamiz.
  if (window.matchMedia) {
    var mq = window.matchMedia("(prefers-color-scheme: dark)");
    var follow = function (e) {
      var saved = null;
      try { saved = localStorage.getItem("ombor-theme"); } catch (err) {}
      if (saved !== "light" && saved !== "dark") { root.setAttribute("data-theme", e.matches ? "dark" : "light"); syncTheme(); }
    };
    if (mq.addEventListener) mq.addEventListener("change", follow); else if (mq.addListener) mq.addListener(follow);
  }
  syncTheme();

  // Tanlov o'zgarsa formani darhol yuborish.
  document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { el.form.submit(); });
  });

  // Kirim/chiqim formasi: sana yoki filial o'zgarsa, qoldiqlar yangilansin.
  var form = document.getElementById("entry-form");
  if (form) {
    form.querySelectorAll("[data-reload]").forEach(function (el) {
      el.addEventListener("change", function () {
        var p = new URLSearchParams();
        p.set("kind", form.elements.kind.value);
        p.set("day", form.elements.day.value);
        p.set("branch", form.elements.branch.value);
        location.href = "/entry?" + p.toString();
      });
    });

    var inputs = Array.prototype.slice.call(form.querySelectorAll(".qty-input"));
    var counter = document.getElementById("filled-count");
    var refresh = function () {
      var n = 0;
      inputs.forEach(function (inp) {
        var filled = inp.value.trim() !== "";
        inp.classList.toggle("filled", filled);
        if (filled) n++;
      });
      if (counter) counter.textContent = n ? n + " ta mahsulot to'ldirildi" : "";
    };
    inputs.forEach(function (inp, idx) {
      inp.addEventListener("input", refresh);
      inp.addEventListener("focus", function () { inp.select(); });
      // Enter — keyingi maydonga o'tish (tez kiritish uchun).
      inp.addEventListener("keydown", function (e) {
        if (e.key !== "Enter") return;
        e.preventDefault();
        for (var j = idx + 1; j < inputs.length; j++) {
          if (inputs[j].closest("tr").style.display !== "none") { inputs[j].focus(); return; }
        }
        form.querySelector("button[type=submit]").focus();
      });
    });
    refresh();

    var sending = false;
    form.addEventListener("submit", function (e) {
      if (sending) { e.preventDefault(); return; }
      sending = true;
      var btn = form.querySelector("button[type=submit]");
      if (btn) { btn.disabled = true; btn.textContent = "Saqlanmoqda…"; }
    });
  }

  // Mahsulot qidirish (jadvaldagi qatorlarni yashirish).
  document.querySelectorAll("[data-filter]").forEach(function (input) {
    var body = document.querySelector(input.getAttribute("data-filter"));
    if (!body) return;
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      body.querySelectorAll("tr").forEach(function (tr) {
        if (tr.classList.contains("cat-row")) { tr.style.display = q ? "none" : ""; return; }
        var name = tr.getAttribute("data-name") || "";
        tr.style.display = !q || name.indexOf(q) !== -1 ? "" : "none";
      });
    });
  });

  // Excel/PDF yuklash: joriy filtr (sana, filial va h.k.) bilan yuklaydi, "Enter" esa Ko'rsatishni ishlatadi.
  document.querySelectorAll("button[formaction][form]").forEach(function (btn) {
    var form = document.getElementById(btn.getAttribute("form"));
    if (!form) return;
    btn.addEventListener("click", function () {
      var qs = new URLSearchParams(new FormData(form)).toString();
      window.location.href = btn.getAttribute("formaction") + (qs ? "?" + qs : "");
    });
  });

  // Parol maydoni: ko'zcha tugmasi bosilsa parol ochiq matn sifatida ko'rinadi.
  document.querySelectorAll("[data-pw-show]").forEach(function (btn) {
    var input = btn.parentElement.querySelector("input");
    if (!input) return;
    btn.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.classList.toggle("on", show);
      var label = show ? "Parolni yashirish" : "Parolni ko'rsatish";
      btn.setAttribute("aria-label", label);
      btn.setAttribute("title", label);
    });
  });

  // Foydalanuvchilar jadvali: ko'zcha tugmasi -> yangi parol oynasi.
  document.querySelectorAll("[data-pw-toggle]").forEach(function (btn) {
    var dialog = document.getElementById(btn.getAttribute("data-pw-toggle"));
    if (!dialog) return;
    btn.addEventListener("click", function () { dialog.showModal(); });
    dialog.querySelectorAll("[data-pw-close]").forEach(function (b) {
      b.addEventListener("click", function () { dialog.close(); });
    });
    dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });
  });

  // Foydalanuvchi formasi: superuser uchun filial maydoni kerak emas.
  document.querySelectorAll("[data-role-select]").forEach(function (sel) {
    var field = sel.form.querySelector("[data-branch-field]");
    var sync = function () { if (field) field.style.display = sel.value === "superuser" ? "none" : ""; };
    sel.addEventListener("change", sync);
    sync();
  });

  // Xavfli amal (masalan, o'chirish): yuborishdan oldin tasdiqlash so'raladi.
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (!window.confirm(f.getAttribute("data-confirm"))) e.preventDefault();
    });
  });

  // Ikki marta bosilib, ikki marta saqlanishining oldini olish (boshqa formalar).
  document.querySelectorAll("form[method=post]").forEach(function (f) {
    if (f.id === "entry-form") return;
    f.addEventListener("submit", function (e) {
      if (e.defaultPrevented) return; // masalan, data-confirm bekor qilingan bo'lsa
      setTimeout(function () {
        f.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = true; });
      }, 0);
    });
  });
})();
