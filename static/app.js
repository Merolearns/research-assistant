// Theme toggle, busy state on long submits, and delete confirmations.
(function () {
  var root = document.documentElement;
  var toggle = document.getElementById("theme-toggle");
  function label() {
    toggle.textContent =
      root.dataset.theme === "dark" ? "Light mode" : "Dark mode";
  }
  if (toggle) {
    label();
    toggle.addEventListener("click", function () {
      root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
      localStorage.setItem("theme", root.dataset.theme);
      label();
    });
  }

  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (form.dataset.confirm && !confirm(form.dataset.confirm)) {
        event.preventDefault();
        return;
      }
      var button = form.querySelector("button");
      // Prevents double submits while sources are being fetched.
      if (button && form.dataset.busyText) {
        button.disabled = true;
        button.textContent = form.dataset.busyText;
      }
    });
  });
})();
