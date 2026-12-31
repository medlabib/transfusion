(() => {
  const announcer = document.getElementById("live-announcer");
  const announce = (msg) => {
    if (!announcer) return;
    announcer.textContent = "";
    window.setTimeout(() => {
      announcer.textContent = msg;
    }, 30);
  };

  /* Theme toggle */
  const themeBtn = document.getElementById("theme-toggle");
  const themeLabel = document.getElementById("theme-toggle-label");
  const storageKey = "transfusion-theme";

  const currentEffectiveTheme = () => {
    const explicit = document.documentElement.getAttribute("data-theme");
    if (explicit === "light" || explicit === "dark") return explicit;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  };

  const syncThemeButton = () => {
    if (!themeBtn || !themeLabel) return;
    const eff = currentEffectiveTheme();
    const next = eff === "dark" ? "light" : "dark";
    themeBtn.setAttribute("aria-label", `Switch to ${next} theme`);
    themeLabel.textContent = eff === "dark" ? "Light" : "Dark";
  };

  try {
    const saved = window.localStorage.getItem(storageKey);
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch {
    /* ignore storage errors */
  }
  syncThemeButton();

  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = currentEffectiveTheme() === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        window.localStorage.setItem(storageKey, next);
      } catch {
        /* ignore storage errors */
      }
      syncThemeButton();
      announce(`Switched to ${next} theme.`);
    });
  }

  /* Popover mobile nav fallback & aria-expanded sync */
  const menuBtn = document.querySelector(".menu-toggle");
  const menuEl = document.getElementById("mobile-nav-menu");
  if (menuBtn && menuEl) {
    menuEl.addEventListener("toggle", (ev) => {
      menuBtn.setAttribute("aria-expanded", String(ev.newState === "open"));
    });
    menuEl.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        if (typeof menuEl.hidePopover === "function" && menuEl.matches(":popover-open")) {
          menuEl.hidePopover();
        }
      });
    });
  }

  /* Copy buttons for code blocks */
  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const block = btn.closest(".code-block");
      const code = block ? block.querySelector("code") : null;
      if (!code) return;
      const text = code.textContent || "";
      try {
        await navigator.clipboard.writeText(text);
        const orig = btn.textContent;
        btn.setAttribute("data-copied", "true");
        btn.textContent = "Copied";
        announce("Code snippet copied to clipboard.");
        window.setTimeout(() => {
          btn.removeAttribute("data-copied");
          btn.textContent = orig;
        }, 1600);
      } catch {
        announce("Could not copy automatically. Select the code block and press Ctrl+C.");
      }
    });
  });

  /* Accessible tabs on landing page */
  document.querySelectorAll("[data-tabs]").forEach((container) => {
    const tabs = Array.from(container.querySelectorAll('[role="tab"]'));
    const panels = Array.from(container.querySelectorAll('[role="tabpanel"]'));

    const activate = (nextTab, focus = false) => {
      const targetId = nextTab.getAttribute("aria-controls");
      tabs.forEach((t) => {
        const selected = t === nextTab;
        t.setAttribute("aria-selected", String(selected));
        t.setAttribute("tabindex", selected ? "0" : "-1");
      });
      panels.forEach((p) => {
        p.hidden = p.id !== targetId;
      });
      if (focus) nextTab.focus();
    };

    tabs.forEach((tab, idx) => {
      tab.addEventListener("click", () => activate(tab, false));
      tab.addEventListener("keydown", (ev) => {
        let nextIdx = -1;
        if (ev.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
        else if (ev.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
        else if (ev.key === "Home") nextIdx = 0;
        else if (ev.key === "End") nextIdx = tabs.length - 1;
        if (nextIdx >= 0) {
          ev.preventDefault();
          activate(tabs[nextIdx], true);
        }
      });
    });
  });

  /* Scrollspy fallback for browsers without CSS scroll-target-group */
  const toc = document.querySelector(".docs-toc");
  if (toc) {
    const links = Array.from(toc.querySelectorAll('a[href^="#"]'));
    const sections = links
      .map((l) => document.getElementById(l.getAttribute("href").slice(1)))
      .filter(Boolean);

    const setCurrent = (id) => {
      links.forEach((l) => {
        const match = l.getAttribute("href") === `#${id}`;
        l.classList.toggle("is-current", match);
        if (match) l.setAttribute("aria-current", "location");
        else l.removeAttribute("aria-current");
      });
    };

    if ("IntersectionObserver" in window && sections.length > 0) {
      const observer = new IntersectionObserver(
        (entries) => {
          const visible = entries
            .filter((e) => e.isIntersecting)
            .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
          if (visible.length > 0) {
            setCurrent(visible[0].target.id);
          }
        },
        { rootMargin: "-15% 0px -70% 0px", threshold: 0 }
      );
      sections.forEach((sec) => observer.observe(sec));
    }
    if (window.location.hash) {
      setCurrent(window.location.hash.slice(1));
    } else if (sections[0]) {
      setCurrent(sections[0].id);
    }
  }
})();
