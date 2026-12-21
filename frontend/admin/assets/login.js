(() => {
  const $ = (id) => document.getElementById(id);
  const form = $("loginForm"), button = $("loginButton"), message = $("loginMessage");
  let language = "en";
  $("year").textContent = new Date().getFullYear();

  function setLanguage(next) {
    language = next;
    document.documentElement.lang = next;
    document.querySelectorAll("[data-en][data-am]").forEach(el => {
      el.textContent = el.dataset[next];
    });
    $("languageToggle").textContent = next === "en" ? "አማርኛ" : "English";
    $("username").placeholder = next === "en" ? "Enter your username" : "የተጠቃሚ ስም ያስገቡ";
    $("password").placeholder = next === "en" ? "Enter your password" : "የይለፍ ቃል ያስገቡ";
  }
  $("languageToggle").addEventListener("click", () => setLanguage(language === "en" ? "am" : "en"));
  $("togglePassword").addEventListener("click", () => {
    const field = $("password");
    const showing = field.type === "text";
    field.type = showing ? "password" : "text";
    $("togglePassword").textContent = showing ? (language === "en" ? "Show" : "አሳይ") : (language === "en" ? "Hide" : "ደብቅ");
  });

  async function checkSession() {
    try {
      const response = await fetch("/api/admin/me", { credentials: "same-origin" });
      if (response.ok) window.location.replace("/admin/dashboard.html");
    } catch (_) { /* The server connection will be checked when the user submits. */ }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    message.textContent = "";
    button.disabled = true;
    button.querySelector("span").textContent = language === "en" ? "Signing in…" : "በመግባት ላይ…";
    try {
      const response = await fetch("/api/admin/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: $("username").value.trim(), password: $("password").value })
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || data.message || (language === "en" ? "Login failed. Check your username and password." : "መግባት አልተሳካም። የተጠቃሚ ስምና የይለፍ ቃል ያረጋግጡ።"));
      window.location.assign("/admin/dashboard.html");
    } catch (error) {
      message.textContent = error.message || (language === "en" ? "Could not connect to the server." : "ከሰርቨሩ ጋር መገናኘት አልተቻለም።");
    } finally {
      button.disabled = false;
      button.querySelector("span").textContent = language === "en" ? "Sign in securely" : "በደህና ይግቡ";
    }
  });
  checkSession();
})();