document.addEventListener("DOMContentLoaded", () => {
  const toastRoot = document.getElementById("toast-root");

  function showToast(message, level = "success") {
    if (!toastRoot) return;
    const toast = document.createElement("div");
    toast.className = `toast toast--${level}`;
    toast.setAttribute("role", "status");
    toast.textContent = message;
    toastRoot.append(toast);
    window.setTimeout(() => toast.remove(), 4200);
  }

  document.body.addEventListener("toast", (event) => {
    const detail = event.detail || {};
    showToast(detail.message || "Listo", detail.level || "success");
  });

  document.body.addEventListener("htmx:beforeSwap", (event) => {
    const xhr = event.detail.xhr;
    const isErrorFragment = xhr.getResponseHeader("X-Error-Fragment") === "1";
    const status = xhr.status;
    if (isErrorFragment && [400, 404, 409, 422, 500].includes(status)) {
      event.detail.shouldSwap = true;
      event.detail.isError = false;
    }
  });

  document.body.addEventListener("htmx:responseError", (event) => {
    const xhr = event.detail.xhr;
    if (xhr.getResponseHeader("X-Error-Fragment") !== "1") {
      showToast("No se pudo completar la operación.", "error");
    }
  });

  document.body.addEventListener("htmx:sendError", () => {
    showToast("Sin conexión con el servidor.", "error");
  });

  const formDialog = document.getElementById("form-dialog");
  const formDialogContent = document.getElementById("form-dialog-content");

  function openFormDialog() {
    if (!formDialog) return;
    if (!formDialog.open) formDialog.showModal();
    const invalid = formDialog.querySelector('[aria-invalid="true"]');
    const field = formDialog.querySelector("input:not([type='hidden']), select, textarea");
    (invalid || field || formDialog.querySelector("[data-dialog-close]"))?.focus();
  }

  document.body.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.target === formDialogContent) openFormDialog();
  });

  document.body.addEventListener("closeDialog", () => {
    if (formDialog?.open) formDialog.close();
  });

  formDialog?.addEventListener("click", (event) => {
    const target = event.target;
    if (target === formDialog || (target instanceof Element && target.closest("[data-dialog-close]"))) {
      formDialog.close();
    }
  });

  formDialog?.addEventListener("close", () => {
    if (formDialogContent) formDialogContent.innerHTML = "";
  });
});
