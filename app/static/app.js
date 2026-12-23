/* Live search and self-refreshing status. The pages work without it (forms and links are plain HTML):
   this fetches the same pages and swaps in the part that changed. */
(function () {
  "use strict";
  var SEARCH_DELAY = 300; // ms after the last key
  var SUGGEST_DELAY = 80;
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
      if (filters.dataset.kind) params.set("kind", filters.dataset.kind);
      if (filters.dataset.hide) params.set("hide", "1");
    }
    return "/search?" + params;
  }

  function show(url) {
    if (running) running.abort();
    var mine = (running = new AbortController());
    document.querySelector("main").setAttribute("aria-busy", "true");
    getPage(url, mine.signal)
      .then(function (page) {
        if (mine.signal.aborted) return;
        var fresh = page.doc.querySelector("main.page");
        if (!page.response.ok || !fresh) {
          location.assign(url); // signed out or an error: show that page itself
          return;
        }
        document.querySelector("main").replaceWith(fresh);
        document.querySelector(".tabs").replaceWith(page.doc.querySelector(".tabs"));
        if (location.pathname === "/search") history.replaceState(null, "", url);
        else history.pushState(null, "", url);
        scrollTo(0, 0);
        prepare();
      })
      .catch(function (error) {
        if (error.name !== "AbortError") location.assign(url);
      });
  }

  // --- titles under the box while typing ---
  var suggestTimer = null;
  var suggesting = null;

  function closeSuggestions() {
    clearTimeout(suggestTimer);
    if (suggesting) suggesting.abort();
    var list = bar.querySelector(".suggest");
    if (list) list.remove();
  }

  function suggest() {
    var text = box.value.trim();
    if (!text) return closeSuggestions();
    if (suggesting) suggesting.abort();
    var mine = (suggesting = new AbortController());
    getPage("/suggest?q=" + encodeURIComponent(text), mine.signal)
      .then(function (page) {
        if (mine.signal.aborted) return;
        var fresh = page.response.ok && page.doc.querySelector(".suggest");
        var old = bar.querySelector(".suggest");
        if (old) old.remove();
        if (fresh) bar.append(fresh);
      })
      .catch(function () {}); // the normal results still come
  }

  function moveInSuggestions(event) {
    var links = Array.from(bar.querySelectorAll(".suggest a"));
    if (event.key === "Escape" && links.length) {
      event.preventDefault(); // keep what was typed
      box.focus();
      closeSuggestions();
    } else if (links.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      var stops = [box].concat(links);
      var step = event.key === "ArrowDown" ? 1 : -1;
      stops[(stops.indexOf(document.activeElement) + step + stops.length) % stops.length].focus();
    }
  }

  function search() {
    clearTimeout(timer);
    var length = box.value.trim().length;
    if (length >= 2) show(searchUrl());
    else if (length === 0 && location.pathname === "/search") show("/discover"); // box cleared
  }

  if (box) {
    box.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(search, SEARCH_DELAY);
      clearTimeout(suggestTimer);
      suggestTimer = setTimeout(suggest, SUGGEST_DELAY);
    });
    bar.addEventListener("keydown", moveInSuggestions);
    document.addEventListener("pointerdown", function (event) {
      if (!bar.contains(event.target)) closeSuggestions();
    });
    bar.addEventListener("focusout", function (event) {
      if (event.relatedTarget && !bar.contains(event.relatedTarget)) closeSuggestions();
    });
    bar.addEventListener("submit", function (event) {
      if (box.value.trim().length < 2) return;
      event.preventDefault();
      box.blur(); // hides the keyboard on a phone
      closeSuggestions();
      search();
    });
    addEventListener("popstate", function () {
      location.reload();
    });
  }

  document.addEventListener("click", function (event) {
    if (event.metaKey || event.ctrlKey || event.shiftKey) return; // opens a new tab: leave it
    var filter = event.target.closest(".filters a");
    var more = event.target.closest("[data-more]");
    var slide = event.target.closest("[data-slide]");
    if (filter) {
      event.preventDefault();
      show(filter.getAttribute("href"));
    } else if (more) {
      event.preventDefault();
      addMore(more);
    } else if (slide) {
      var strip = slide.closest(".shelf").querySelector(".strip");
      strip.scrollBy({ left: slide.dataset.slide * strip.clientWidth * 0.8, behavior: "smooth" });
    }
  });

  // "Show more" puts the next page under this one.
  function addMore(link) {
    var pager = link.closest(".pager");
    if (pager.hasAttribute("aria-busy")) return;
    pager.setAttribute("aria-busy", "true");
    getPage(link.href)
      .then(function (page) {
        var grid = document.querySelector(".grid");
        if (!page.response.ok || !grid) return location.assign(link.href);
        var have = {};
        grid.querySelectorAll("a.card").forEach(function (a) {
          have[a.getAttribute("href")] = true;
        });
        page.doc.querySelectorAll(".grid > li").forEach(function (li) {
          if (!have[li.querySelector("a").getAttribute("href")]) grid.append(li);
        });
        var next = page.doc.querySelector("[data-more]");
        if (next) pager.replaceWith(next.closest(".pager"));
        else pager.remove();
      })
      .catch(function () {
        location.assign(link.href);
      });
  }

  // --- choosing seasons: the button works once something is ticked ---
  function prepare() {
    document.querySelectorAll("form[data-pick]").forEach(function (form) {
      form.querySelector("button").disabled = !form.querySelector(":checked");
    });
  }
  document.addEventListener("change", prepare);
  document.documentElement.classList.add("js");
  prepare();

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
