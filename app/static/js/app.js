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
});
