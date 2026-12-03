document.addEventListener("DOMContentLoaded", function () {
  const sidebar = document.getElementById("appSidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  const toggleBtn = document.getElementById("sidebarToggleBtn");

  if (toggleBtn && sidebar && backdrop) {
    toggleBtn.addEventListener("click", function () {
      sidebar.classList.toggle("show");
      backdrop.classList.toggle("show");
    });
    backdrop.addEventListener("click", function () {
      sidebar.classList.remove("show");
      backdrop.classList.remove("show");
    });
  }

  // Confirm dialogs for forms with data-confirm attribute
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      const msg = form.getAttribute("data-confirm");
      if (msg && !window.confirm(msg)) {
        e.preventDefault();
      }
    });
  });

  // Loading indicator on submit buttons
  document.querySelectorAll("form[data-loading]").forEach(function (form) {
    form.addEventListener("submit", function () {
      const btn = form.querySelector("button[type='submit'], input[type='submit']");
      if (btn && !btn.disabled) {
        btn.disabled = true;
        if (btn.tagName === "BUTTON") {
          btn.dataset.originalText = btn.innerHTML;
          btn.innerHTML =
            '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Processing...';
        }
      }
    });
  });
});
