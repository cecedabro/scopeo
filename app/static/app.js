/* Live search and self-refreshing status. The pages work without it (forms and links are plain HTML):
   this fetches the same pages and swaps in the part that changed. */
(function () {
  "use strict";
  var SEARCH_DELAY = 300; // ms after the last key
  var REFRESH_EVERY = 15000; // ms; Seerr itself updates once a minute

  function getPage(url, signal) {
    return fetch(url, { credentials: "same-origin", signal: signal }).then(function (r) {
      return r.text().then(function (html) {
        return { response: r, doc: new DOMParser().parseFromString(html, "text/html") };
      });
    });
  }

  // --- live search ---
  var bar = document.querySelector(".searchbar");
  var box = bar && bar.querySelector("input");
  var timer = null;
  var running = null;

  function searchUrl() {
    var params = new URLSearchParams();
    params.set("q", box.value.trim());
    var filters = document.querySelector(".filters");
    if (filters) {
      params.set("kind", filters.elements.kind.value);
      if (filters.elements.hide.checked) params.set("hide", "1");
    }
    return "/search?" + params;
  }

  function search() {
    clearTimeout(timer);
    if (running) running.abort();
    if (box.value.trim().length < 2) {
      document.querySelector("main").removeAttribute("aria-busy");
      return;
    }
    var url = searchUrl();
    var mine = (running = new AbortController());
    document.querySelector("main").setAttribute("aria-busy", "true");
    getPage(url, mine.signal)
      .then(function (page) {
        if (mine.signal.aborted) return;
        var fresh = page.doc.querySelector("main.page");
        if (!page.response.ok || !fresh || !page.doc.querySelector(".filters")) {
          location.assign(url); // signed out or an error: show that page itself
          return;
        }
        var focused = document.activeElement && document.activeElement.name;
        document.querySelector("main").replaceWith(fresh);
        document.querySelector(".tabs").replaceWith(page.doc.querySelector(".tabs"));
        if (focused && focused !== "q") {
          var again = fresh.querySelector('[name="' + focused + '"]');
          if (again) again.focus();
        }
        if (location.pathname === "/search") history.replaceState(null, "", url);
        else history.pushState(null, "", url);
        scrollTo(0, 0);
      })
      .catch(function (error) {
        if (error.name !== "AbortError") location.assign(url);
      });
  }

  if (box) {
    box.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(search, SEARCH_DELAY);
    });
    bar.addEventListener("submit", function (event) {
      if (box.value.trim().length < 2) return;
      event.preventDefault();
      box.blur(); // hides the keyboard on a phone
      search();
    });
    document.addEventListener("change", function (event) {
      if (event.target.closest(".filters")) search();
    });
    addEventListener("popstate", function () {
      location.reload();
    });
  }

  // --- a tapped button answers at once, and cannot be tapped twice ---
  document.addEventListener("submit", function (event) {
    var button = event.target.querySelector("button[data-busy]");
    if (!button || event.defaultPrevented) return;
    button.textContent = button.dataset.busy;
    button.disabled = true;
  });
  addEventListener("pageshow", function (event) {
    if (event.persisted) location.reload(); // back button: show the status of now
  });

  // --- status that refreshes itself ---
  function refresh() {
    var old = document.querySelector("[data-live]");
    if (!old || document.hidden) return;
    getPage(location.href)
      .then(function (page) {
        var fresh = page.doc.querySelector("[data-live]");
        if (page.response.ok && fresh && old.isConnected && fresh.innerHTML !== old.innerHTML) {
          old.replaceWith(fresh);
        }
      })
      .catch(function () {}); // offline for a moment: the next round tries again
  }
  setInterval(refresh, REFRESH_EVERY);
  document.addEventListener("visibilitychange", refresh);
})();
