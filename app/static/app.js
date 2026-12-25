/* Instant pages, live search and self-refreshing status. The site works without it (forms and links are
   plain HTML): this fetches the same pages and swaps in the part that changed. Forms still load normally,
   and that also empties everything remembered here, so nothing old is shown after a change. */
(function () {
  "use strict";
  var SEARCH_DELAY = 300; // ms after the last key
  var SUGGEST_DELAY = 80;
  var REFRESH_BUSY = 2000; // ms, while something is on its way (services/downloads.py: BUSY)
  var REFRESH_IDLE = 15000;
  var PACE = 2 * REFRESH_BUSY; // a look at Radarr and a refresh can just miss each other
  var KEEP = 5 * 60000; // how long a page fetched ahead may be shown; its status is refreshed at once
  var AHEAD = 12; // titles fetched ahead per screen, one after the other

  function parse(html) {
    return new DOMParser().parseFromString(html, "text/html");
  }

  function getPage(url, signal) {
    return fetch(url, { credentials: "same-origin", signal: signal }).then(function (r) {
      return r.text().then(function (html) {
        return { response: r, html: html, doc: parse(html) };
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
    turn += 1; // a page still on its way must not replace these results
    document.querySelector("main").setAttribute("aria-busy", "true");
    getPage(url, mine.signal)
      .then(function (page) {
        if (mine.signal.aborted) return;
        if (!page.response.ok || !page.doc.querySelector(".topbar")) {
          location.assign(url); // signed out or an error: show that page itself
          return;
        }
        remember(url, Promise.resolve(page.html));
        if (location.pathname !== "/search") leave(url);
        else history.replaceState({}, "", url);
        swap(page.doc);
        scrollTo(0, 0);
      })
      .catch(function (error) {
        if (error.name !== "AbortError") location.assign(url);
      });
  }

  // --- instant pages ---
  var PAGES = /^\/(discover|requests|account|search|genre|title|uitkijk|helper)(\/|$)/;
  var pages = new Map(); // address -> {at, html (a promise)}: fetched ahead
  var left = new Map(); // address -> the parts of a page we left, for going back
  var turn = 0;
  var calm = matchMedia("(prefers-reduced-motion: reduce)");
  history.scrollRestoration = "manual";

  function here() {
    return location.pathname + location.search;
  }

  function put(map, key, value, most) {
    map.delete(key);
    map.set(key, value);
    if (map.size > most) map.delete(map.keys().next().value);
  }

  function remember(url, html) {
    put(pages, url, { at: Date.now(), html: html }, 60);
  }

  function load(url) {
    var known = pages.get(url);
    if (known && Date.now() - known.at < KEEP) return known;
    var html = fetch(url, { credentials: "same-origin" }).then(function (r) {
      if (!r.ok || r.redirected) throw new Error("open it normally");
      return r.text();
    });
    html.catch(function () {
      pages.delete(url);
    });
    remember(url, html);
    return pages.get(url);
  }

  // Put another page's parts in place. The bar itself stays, so nothing flashes.
  function swap(from) {
    [".tabs", ".tools", "main"].forEach(function (part) {
      document.querySelector(part).replaceWith(from.querySelector(part));
    });
    prepare();
    planRefresh();
    lookAhead();
  }

  // Remember this page as it is now, and make `url` the address.
  function leave(url) {
    var strips = Array.from(document.querySelectorAll(".strip"));
    put(left, here(), {
      at: Date.now(),
      box: box.value,
      parts: [".tabs", ".tools", "main"].map(function (p) {
        return document.querySelector(p);
      }),
    }, 20);
    history.replaceState({ y: scrollY, x: strips.map(function (e) { return e.scrollLeft; }) }, "");
    history.pushState({}, "", url);
  }

  function restore(state) {
    document.querySelectorAll(".strip").forEach(function (e, i) {
      e.scrollLeft = (state.x || [])[i] || 0;
    });
    scrollTo(0, state.y || 0);
  }

  function onScreen(e) {
    var r = e.getBoundingClientRect();
    return r.width && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
  }

  // The poster of `path` on this page: the big one on the title's own page, else the one on its card.
  function posterOf(path) {
    var big = document.querySelector(".detail-poster");
    if (big && big.dataset.title === path) return big;
    return Array.from(document.querySelectorAll('a.card[href="' + CSS.escape(path) + '"] .poster')).find(onScreen);
  }

  // Do `change` with a short fade; the poster of the title we go to or come from moves along.
  function paint(path, still, change) {
    if (still || calm.matches || !document.startViewTransition) return change();
    var title = [path, location.pathname].find(function (p) {
      return p.indexOf("/title/") === 0;
    });
    var named = [];
    function name() {
      var poster = title && posterOf(title);
      if (!poster || !onScreen(poster)) return;
      poster.style.viewTransitionName = "poster";
      named.push(poster);
    }
    function clear() {
      named.splice(0).forEach(function (e) {
        e.style.viewTransitionName = "";
      });
    }
    name();
    var moving = document.startViewTransition(function () {
      clear();
      change();
      name();
    });
    moving.ready.catch(function () {}); // skipped by a next tap: the page is there all the same
    moving.finished.finally(clear);
  }

  function go(url, how) {
    var mine = (turn += 1);
    if (running) running.abort();
    clearTimeout(timer);
    closeSuggestions();
    var page = load(url);
    var slow = setTimeout(function () {
      if (mine === turn) document.querySelector("main").setAttribute("aria-busy", "true");
    }, 120);
    page.html
      .then(function (html) {
        clearTimeout(slow);
        if (mine !== turn) return;
        document.querySelector("main").removeAttribute("aria-busy");
        var doc = parse(html);
        if (!doc.querySelector(".topbar")) return location.assign(url);
        var path = url.split("?")[0];
        paint(path, how.still, function () {
          if (how.push && url !== here()) leave(url);
          box.value = doc.querySelector(".searchbar input").value;
          swap(doc);
          restore(how.state || {});
          var main = document.querySelector("main");
          main.tabIndex = -1;
          main.focus({ preventScroll: true });
        });
        if (Date.now() - page.at > REFRESH_BUSY) refresh();
      })
      .catch(function () {
        clearTimeout(slow);
        if (mine !== turn) return;
        if (url === here()) location.reload();
        else location.assign(url);
      });
  }

  function goBack(event) {
    var url = here();
    var state = event.state || {};
    var page = left.get(url);
    if (!PAGES.test(location.pathname)) return location.reload();
    if (!page || Date.now() - page.at > KEEP) {
      return go(url, { state: state, still: event.hasUAVisualTransition });
    }
    turn += 1;
    if (running) running.abort();
    closeSuggestions();
    // The address has changed already, the page has not: find its poster by the big one.
    var big = document.querySelector(".detail-poster");
    var path = big ? big.dataset.title : location.pathname;
    paint(path, event.hasUAVisualTransition, function () {
      box.value = page.box;
      [".tabs", ".tools", "main"].forEach(function (part, i) {
        document.querySelector(part).replaceWith(page.parts[i]);
      });
      document.querySelector("main").removeAttribute("aria-busy");
      restore(state);
      prepare();
      planRefresh();
      lookAhead();
    });
    refresh();
  }

  function pageLink(event) {
    var a = event.target.closest && event.target.closest("a[href]");
    if (!a || a.target || a.origin !== location.origin || !PAGES.test(a.pathname)) return null;
    return a.pathname + a.search;
  }

  // A finger on a link, or a mouse resting on it: start now, the tap itself comes later.
  function hurry(url) {
    load(url)
      .html.then(function (html) {
        var picture = /class="backdrop" src="([^"]+)"/.exec(html);
        if (picture) new Image().src = picture[1];
      })
      .catch(function () {}); // the tap will show what is wrong
  }
  var resting = null;
  document.addEventListener("pointerdown", function (event) {
    var url = event.button === 0 && pageLink(event);
    if (url) hurry(url);
  });
  document.addEventListener("pointerover", function (event) {
    clearTimeout(resting);
    var url = event.pointerType === "mouse" && pageLink(event);
    if (url) resting = setTimeout(hurry, 60, url);
  });

  // When the page is quiet: the two tabs, then the titles on screen, one at a time.
  var quiet = null;
  var waiting = [];
  var fetching = false;
  function lookAhead() {
    clearTimeout(quiet);
    waiting = [];
    var net = navigator.connection;
    if (!box || (net && (net.saveData || /2g/.test(net.effectiveType || "")))) return;
    quiet = setTimeout(function () {
      var links = Array.from(document.querySelectorAll("main a.card, main a.row")).filter(onScreen);
      waiting = Array.from(document.querySelectorAll(".tabs a")).concat(links.slice(0, AHEAD));
      next();
    }, 400);
  }
  function next() {
    if (fetching || document.hidden) return;
    var a = waiting.shift();
    if (!a) return;
    var url = a.pathname + a.search;
    if (url === here() || pages.has(url)) return next();
    fetching = true;
    load(url)
      .html.catch(function () {
        waiting = []; // signed out or a problem: do not go on asking
      })
      .then(function () {
        fetching = false;
        next();
      });
  }
  document.addEventListener("scroll", lookAhead, { capture: true, passive: true });

  // --- titles under the box while typing ---
  var suggestTimer = null;
  var suggesting = null;

  function closeSuggestions() {
    if (!bar) return;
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
    addEventListener("popstate", goBack);
  }

  document.addEventListener("click", function (event) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; // opens a new tab: leave it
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
    } else if (box && !event.defaultPrevented && pageLink(event)) {
      event.preventDefault();
      go(pageLink(event), { push: true });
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
      form.querySelector("button").disabled = !form.querySelector("[name=season]:checked");
    });
    fill();
  }
  document.addEventListener("change", prepare);
  document.addEventListener("change", function (event) {
    if (event.target.name !== "picture") return;
    event.target.closest("[data-quality]").querySelector("summary span").textContent = event.target.value;
  });
  document.documentElement.classList.add("js");
  prepare();

  // The address changes while searching: the language switch must come back to where we are now.
  document.addEventListener("submit", function (event) {
    if (event.target.matches("[data-language]")) {
      event.target.elements.back.value = location.pathname + location.search;
    }
  });

  // --- a tapped button answers at once, and cannot be tapped twice ---
  document.addEventListener("submit", function (event) {
    var button = event.target.querySelector("button[data-busy]");
    if (!button || event.defaultPrevented) return;
    button.textContent = button.dataset.busy;
    button.disabled = true;
  });
  addEventListener("pageshow", function (event) {
    if (event.persisted) location.reload(); // back to before a form was sent: show how it is now
  });

  // --- request from a list, without leaving it ---
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.matches("[data-quick]")) return;
    event.preventDefault();
    var item = form.closest("li");
    var button = form.querySelector("button");
    if (button.disabled) return;
    button.disabled = true;
    item.classList.add("sending");
    fetch(form.action, {
      method: "POST",
      credentials: "same-origin",
      body: new URLSearchParams(new FormData(form)),
    })
      .then(function (r) {
        return r.text().then(function (html) {
          pages.clear(); // the other pages show this title differently from now on
          left.clear();
          var doc = parse(html);
          item.classList.remove("sending");
          if (!item.isConnected) return;
          var fresh = doc.getElementById(item.id);
          if (!r.ok || !fresh) {
            if (!doc.querySelector(".topbar")) return location.reload();
            swap(doc); // it says what went wrong
            return scrollTo(0, 0);
          }
          var flag = fresh.querySelector(".flag");
          if (flag) {
            item.querySelector(".poster").append(flag);
            form.remove();
          } else button.textContent = button.dataset.done;
          item.classList.add("changed");
        });
      })
      .catch(function () {
        item.classList.remove("sending"); // no connection: let them try again
        button.disabled = false;
      });
  });

  // --- the film helper ---
  // Text goes in as plain text; a "part" is HTML that Scopeo itself made.
  function askHelper(helper, text) {
    var talk = helper.querySelector(".talk");
    var button = helper.querySelector(".helper-form button");
    if (!text.trim() || button.disabled) return;
    var form = new URLSearchParams({
      text: text,
      about: helper.dataset.about,
      conversation: helper.dataset.conversation || "",
    });
    function add(kind, words) {
      var p = document.createElement("p");
      p.className = kind;
      p.textContent = words;
      talk.append(p);
      return p;
    }
    var question = add("mine", text);
    var status = add("status muted", helper.dataset.thinking + "…");
    var answer = null;
    var ended = false;
    button.disabled = true;
    // Keep the newest part in view, until the question itself is at the top.
    function follow() {
      if (question.getBoundingClientRect().top < 160) return;
      status.scrollIntoView({ block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
    }
    follow();

    function take(event) {
      if (event.type === "conversation") helper.dataset.conversation = event.id;
      else if (event.type === "status") status.textContent = event.text.replace(/\.$/, "") + "…";
      else if (event.type === "text") {
        if (!answer) status.before((answer = add("answer", "")));
        answer.textContent += event.text;
      } else if (event.type === "part") {
        status.before.apply(status, Array.from(parse(event.html).body.children));
      } else if (event.type === "error") {
        status.before(add("error", event.text));
        ended = true;
      } else if (event.type === "done") ended = true;
      follow();
    }
    fetch("/helper/ask", { method: "POST", credentials: "same-origin", body: form })
      .then(function (r) {
        if (!r.ok || !r.body) throw new Error("no answer");
        var reader = r.body.getReader();
        var decoder = new TextDecoder();
        var rest = "";
        function more() {
          return reader.read().then(function (got) {
            rest += decoder.decode(got.value || new Uint8Array(), { stream: !got.done });
            var events = rest.split("\n\n");
            rest = events.pop();
            events.forEach(function (e) {
              take(JSON.parse(e.slice(6))); // after "data: "
            });
            if (!got.done) return more();
          });
        }
        return more();
      })
      .catch(function () {}) // said below
      .then(function () {
        if (!ended) status.before(add("error", helper.dataset.lost));
        status.remove();
        button.disabled = false;
      });
  }
  document.addEventListener("submit", function (event) {
    if (!event.target.matches(".helper-form")) return;
    event.preventDefault();
    var words = event.target.elements.text;
    if (event.target.querySelector("button").disabled) return;
    askHelper(event.target.closest("[data-helper]"), words.value);
    words.value = "";
  });
  document.addEventListener("click", function (event) {
    var chip = event.target.closest("[data-say]");
    if (!chip) return;
    var helper = chip.closest("[data-helper]");
    if (!chip.hasAttribute("data-more-words")) return askHelper(helper, chip.dataset.say);
    var words = helper.querySelector(".helper-form input"); // they still have to finish this one
    words.value = chip.dataset.say + " ";
    words.focus();
  });

  // --- status that refreshes itself ---
  // Change only what differs, so a tap or the focus on a card is not lost and the bar can glide.
  function update(old, fresh) {
    if (old.isEqualNode(fresh)) return;
    var same = old.nodeName === fresh.nodeName && old.childNodes.length === fresh.childNodes.length;
    if (!same) return old.replaceWith(fresh);
    if (old.nodeType !== Node.ELEMENT_NODE) {
      old.nodeValue = fresh.nodeValue;
      return;
    }
    Array.from(old.attributes).forEach(function (a) {
      if (!fresh.hasAttribute(a.name) && a.name !== "style") old.removeAttribute(a.name);
    });
    Array.from(fresh.attributes).forEach(function (a) {
      if (old.getAttribute(a.name) !== a.value) old.setAttribute(a.name, a.value);
    });
    var next = Array.from(fresh.childNodes);
    Array.from(old.childNodes).forEach(function (child, i) {
      update(child, next[i]);
    });
  }

  // How far a download is, for the bar and the poster that fills up with it (style.css: --done). The first time
  // it goes there quickly; after that slowly enough to be still on its way when the next refresh comes.
  function fill() {
    document.querySelectorAll("[data-live] progress").forEach(function (bar) {
      var card = bar.closest("[data-phase]");
      if (!card || card.style.getPropertyValue("--done") === String(bar.value)) return;
      card.offsetWidth; // so that it glides from where it was, also the first time
      if (card.style.getPropertyValue("--done")) card.style.setProperty("--pace", PACE + "ms");
      card.style.setProperty("--done", bar.value);
    });
  }

  // Put the cards in their new order, so that each one is compared with itself.
  function sort(old, fresh) {
    var list = old.querySelector(".rows");
    var wanted = fresh.querySelector(".rows");
    if (!list || !wanted) return;
    function ids(ul) {
      return Array.from(ul.children, function (e) { return e.id; }).join();
    }
    if (ids(list) === ids(wanted)) return; // moving a card restarts its animations
    var mine = Array.from(list.children);
    // The spaces between the cards too: update() compares node by node.
    list.replaceChildren.apply(list, Array.from(wanted.childNodes, function (item) {
      return mine.find(function (e) { return e.id === item.id; }) || item.cloneNode(true);
    }));
  }

  // Bring `old` up to date. Cards glide to their new place, and one in a new phase gets the class "changed"
  // for a moment: the next round takes it away again.
  function renew(old, fresh) {
    var cards = Array.from(old.querySelectorAll(".row-item"));
    var before = cards.concat(old).map(function (e) {
      return { card: e, phase: e.dataset.phase, top: e.getBoundingClientRect().top };
    });
    sort(old, fresh);
    update(old, fresh);
    fill();
    before.forEach(function (was) {
      if (!was.card.isConnected) return;
      if (was.phase && was.phase !== was.card.dataset.phase) was.card.classList.add("changed");
      var moved = was.top - was.card.getBoundingClientRect().top;
      if (was.card === old || Math.abs(moved) < 2 || calm.matches) return;
      was.card.animate([{ transform: "translateY(" + moved + "px)" }, { transform: "none" }], {
        duration: 450,
        easing: "cubic-bezier(0.2, 0.8, 0.2, 1)",
      });
    });
  }

  function refresh() {
    var old = document.querySelector("[data-live]");
    if (!old || document.hidden) return Promise.resolve();
    return getPage(location.href)
      .then(function (page) {
        var fresh = page.doc.querySelector("[data-live]");
        if (!page.response.ok || !fresh || !old.isConnected) return;
        renew(old, fresh);
        remember(here(), Promise.resolve(page.html));
      })
      .catch(function () {}); // offline for a moment: the next round tries again
  }
  var refreshing = null;
  function planRefresh() {
    clearTimeout(refreshing);
    var busy = document.querySelector("[data-live] [data-moving]");
    refreshing = setTimeout(function () {
      refresh().then(planRefresh);
    }, busy ? REFRESH_BUSY : REFRESH_IDLE);
  }
  document.addEventListener("visibilitychange", function () {
    refresh();
    next();
  });
  planRefresh();
  lookAhead();
})();
