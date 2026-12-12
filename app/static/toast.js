// Global toast popup notifications for Pocket Ledger web UI.
// Success auto-dismisses after 3.5s; errors stay until closed manually so a
// failure can never scroll by unseen. Sources: pl_flash cookie (server
// redirect flash), sessionStorage (client-side navigation), inline error
// notices, HTMX error fragments, and window.plToast() calls from app.js.
(function () {
  var ICONS = { success: "✅", error: "❌", info: "ℹ️" };
  var stack = null;

  function ensureStack() {
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "pl-toast-stack";
      stack.setAttribute("aria-live", "polite");
      document.body.appendChild(stack);
    }
    return stack;
  }

  function show(kind, message) {
    if (!message) return;
    if (!ICONS[kind]) kind = "info";
    var el = document.createElement("div");
    el.className = "pl-toast pl-toast-" + kind;
    el.setAttribute("role", kind === "error" ? "alert" : "status");
    el.dataset.testid = "toast-" + kind;
    var icon = document.createElement("span");
    icon.className = "pl-toast-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = ICONS[kind];
    var msg = document.createElement("span");
    msg.className = "pl-toast-msg";
    msg.textContent = message;
    var close = document.createElement("button");
    close.type = "button";
    close.className = "pl-toast-close";
    close.setAttribute("aria-label", "Dismiss notification");
    close.textContent = "✕";
    close.addEventListener("click", function () { el.remove(); });
    el.append(icon, msg, close);
    var s = ensureStack();
    while (s.children.length >= 4) s.firstChild.remove();
    s.appendChild(el);
    if (kind !== "error") {
      window.setTimeout(function () { el.remove(); }, 3500);
    }
    return el;
  }

  window.plToast = show;
  window.plFlashNext = function (kind, message) {
    try { sessionStorage.setItem("pl_flash", JSON.stringify({ kind: kind, message: message })); } catch (e) {}
  };

  function consume(raw) {
    if (!raw) return;
    try {
      var data = JSON.parse(raw);
      if (data && data.message) show(data.kind || "success", data.message);
    } catch (e) { /* malformed flash: ignore */ }
  }

  document.addEventListener("DOMContentLoaded", function () {
    if (document.documentElement.dataset.plToastInit === "1") return;
    document.documentElement.dataset.plToastInit = "1";
    // 1) Server flash cookie set on redirect-after-POST.
    var match = document.cookie.match(/(?:^|;\s*)pl_flash=([^;]*)/);
    if (match) {
      document.cookie = "pl_flash=; Max-Age=0; Path=/; SameSite=Lax";
      consume(decodeURIComponent(match[1]));
    }
    // 2) Client-side flash (e.g. linked-delete fetch then navigate).
    try {
      var stored = sessionStorage.getItem("pl_flash");
      if (stored) { sessionStorage.removeItem("pl_flash"); consume(stored); }
    } catch (e) {}
    // 3) Inline error notices rendered by the server become error popups too.
    document.querySelectorAll(".notice.status-error").forEach(function (notice) {
      var text = notice.textContent.trim();
      if (text) show("error", text.indexOf("Failed") === 0 ? text : "Failed: " + text);
    });

    // 4) HTMX error fragments swapped into the page (transaction form etc.).
    document.body.addEventListener("htmx:afterSwap", function (event) {
      var target = event.detail && event.detail.target;
      if (!target) return;
      target.querySelectorAll(".status-error").forEach(function (node) {
        var text = node.textContent.trim();
        if (text) show("error", text.indexOf("Failed") === 0 ? text : "Failed: " + text + " Your input is kept — fix it and save again.");
      });
    });
    document.body.addEventListener("htmx:responseError", function (event) {
      var xhr = event.detail && event.detail.xhr;
      if (xhr && xhr.responseText && xhr.responseText.indexOf("status-error") >= 0) return; // handled by swap
      show("error", "Failed: the server rejected the request" + (xhr ? " (" + xhr.status + ")" : "") + ". Your input is kept — check it and try again.");
    });
    document.body.addEventListener("htmx:sendError", function () {
      show("error", "Failed: could not reach the server. Your input is kept — check the connection and try again.");
    });

    // 5) Double-submit guard + Saving… state on every POST form.
    document.querySelectorAll('form[method="post" i]').forEach(function (form) {
      form.addEventListener("submit", function () {
        if (form.dataset.plSubmitting === "1") return;
        form.dataset.plSubmitting = "1";
        form.querySelectorAll('button[type="submit"], button:not([type]), input[type="submit"]').forEach(function (btn) {
          if (btn.disabled) return;
          btn.disabled = true;
          btn.classList.add("pl-saving");
          if (btn.tagName === "BUTTON" && btn.textContent.trim()) {
            btn.dataset.plLabel = btn.textContent;
            btn.textContent = "Saving…";
          }
        });
        // HTMX forms stay on the page: re-enable when the request settles.
        if (form.hasAttribute("hx-post")) {
          var reset = function () {
            form.dataset.plSubmitting = "";
            form.querySelectorAll(".pl-saving").forEach(function (btn) {
              btn.disabled = false;
              btn.classList.remove("pl-saving");
              if (btn.dataset.plLabel) btn.textContent = btn.dataset.plLabel;
            });
            form.removeEventListener("htmx:afterRequest", reset);
          };
          form.addEventListener("htmx:afterRequest", reset);
        }
      });
    });

    // 6) Client-side validation failures become a clear error popup (debounced
    //    so a form with several invalid fields shows one popup, not many).
    var invalidTimer = null;
    document.addEventListener("invalid", function (event) {
      var field = event.target;
      if (!field || !field.form) return;
      window.clearTimeout(invalidTimer);
      invalidTimer = window.setTimeout(function () {
        var label = "";
        if (field.id) {
          var lab = document.querySelector('label[for="' + field.id + '"]');
          if (lab) label = lab.textContent.trim();
        }
        if (!label && field.closest("label")) label = field.closest("label").textContent.trim().split("\n")[0];
        show("error", "Failed: please check the highlighted field" + (label ? ' "' + label + '"' : "") + ". Nothing was saved; your input is kept.");
      }, 250);
    }, true);
  });
})();
