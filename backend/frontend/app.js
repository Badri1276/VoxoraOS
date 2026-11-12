(() => {
  const root = document.documentElement;
  const themeButton = document.getElementById("theme-toggle");
  const menuButton = document.getElementById("menu-toggle");
  const scrim = document.getElementById("mobile-scrim");
  const toast = document.getElementById("toast");
  let toastTimer;

  const savedTheme = localStorage.getItem("voxora-theme");
  if (savedTheme === "dark" || savedTheme === "light") root.dataset.theme = savedTheme;
  updateThemeButton();

  themeButton.addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem("voxora-theme", root.dataset.theme);
    updateThemeButton();
  });

  function updateThemeButton() {
    const isDark = root.dataset.theme === "dark";
    themeButton.setAttribute("aria-label", `Switch to ${isDark ? "light" : "dark"} theme`);
    themeButton.title = `Switch to ${isDark ? "light" : "dark"} theme`;
    themeButton.innerHTML = isDark
      ? '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/></svg>'
      : '<svg viewBox="0 0 24 24"><path d="M20.5 15.3A8.5 8.5 0 0 1 8.7 3.5 8.5 8.5 0 1 0 20.5 15.3Z"/></svg>';
  }

  function setMenu(open) {
    document.body.classList.toggle("nav-open", open);
    menuButton.setAttribute("aria-expanded", String(open));
    menuButton.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
  }
  menuButton.addEventListener("click", () => setMenu(!document.body.classList.contains("nav-open")));
  scrim.addEventListener("click", () => setMenu(false));
  document.querySelectorAll(".nav-item").forEach((item) => {
    item.addEventListener("click", (event) => {
      event.preventDefault();
      document.querySelectorAll(".nav-item").forEach((link) => {
        link.classList.remove("is-active");
        link.removeAttribute("aria-current");
      });
      item.classList.add("is-active");
      item.setAttribute("aria-current", "page");
      const label = item.querySelector("span").textContent;
      document.querySelector(".breadcrumbs strong").textContent = label;
      if (label !== "Overview") showToast(`${label} will be ready as your workspace grows.`);
      setMenu(false);
    });
  });

  document.querySelectorAll("#create-button, #setup-button").forEach((button) => {
    button.addEventListener("click", () => showToast("Employee setup is the next step in the VoxoraOS workspace."));
  });

  function showToast(message) {
    toast.textContent = message;
    toast.classList.add("is-visible");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => toast.classList.remove("is-visible"), 3000);
  }
})();
