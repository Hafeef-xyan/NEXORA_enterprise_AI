// Apply the saved theme before the first paint, so dark-mode users never
// see a white flash. Mirrors resolveTheme() in src/ui/theme/theme.ts.
//
// A file rather than an inline script: the Content-Security-Policy
// (security-headers.conf) allows scripts from this origin only.
(function () {
  var pref = "system";
  try {
    pref = localStorage.getItem("nexora.theme") || "system";
  } catch (e) {
    // Storage can be blocked (private modes, policies): follow the system.
  }
  var dark =
    pref === "dark" ||
    (pref !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
