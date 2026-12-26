/* The film helper: the button at the bottom right grows into a panel with the conversation. The panel is outside
   <main>, so it stays while app.js swaps pages, and an answer goes on while you look around.
   Typewriter, Follow, the fading letters and the text rules come from two other chats of ours, in
   cecedabro/local-ai-agent: chat/static/js/stream.js and assistant/terminal/terminal/static/text.js.
   What the assistant says goes in as text, never as HTML; a "part" is HTML that Scopeo itself made. */
const box = document.querySelector("[data-helper]");
const find = (what) => box.querySelector(what);
const words = box.dataset; // the texts in the person's language
const opener = find(".helper-open");
const panel = find(".helper-panel");
const scroller = find(".helper-scroll");
const talk = find(".talk");
const form = find(".helper-form");
const input = form.elements.text;
const send = form.querySelector("button");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const narrow = matchMedia("(max-width: 40rem)");
const KEEP = 60 * 60000; // as long as the server remembers a conversation (services/helper.py)
const FADE = 220; // ms in which new letters appear

let about = ""; // the title of the page: "movie-5"
let conversation = "";
let turn = null; // the answer that is being written

function make(tag, kind, text) {
  const e = document.createElement(tag);
  if (kind) e.className = kind;
  if (text !== undefined) e.textContent = text;
  return e;
}

// ---- smooth text
// Writes at a steady pace, however bursty the text arrives: 30 to 600 letters a second, faster when more is waiting.
class Typewriter {
  constructor(onFrame) {
    Object.assign(this, { onFrame, text: "", at: 0, shown: 0, rate: 0, pieces: [], last: 0, running: false, waiters: [] });
  }
  push(text) {
    this.text += text;
    if (this.running) return;
    this.running = true;
    this.last = performance.now();
    requestAnimationFrame((now) => this.frame(now));
  }
  frame(now) {
    if (!this.running) return;
    const seconds = Math.min(0.064, Math.max(0, (now - this.last) / 1000));
    this.last = now;
    const speed = Math.max(30, Math.min(600, (this.text.length - this.at) * 3.5));
    this.rate += (speed - this.rate) * Math.min(1, seconds * 4);
    this.at = calm.matches ? this.text.length : Math.min(this.text.length, this.at + this.rate * seconds);
    const to = Math.floor(this.at);
    this.pieces = this.pieces.filter((p) => now - p.at < FADE);
    if (to > this.shown) {
      this.pieces.push({ length: to - this.shown, at: now });
      this.shown = to;
      this.onFrame(this.text.slice(0, to), this.pieces);
    }
    if (this.shown < this.text.length) requestAnimationFrame((t) => this.frame(t));
    else this.end();
  }
  end() {
    this.running = false;
    this.waiters.splice(0).forEach((ready) => ready());
  }
  // Everything that came in is on the screen.
  finish() {
    return this.running ? new Promise((ready) => this.waiters.push(ready)) : Promise.resolve();
  }
  // Nothing more than what is on the screen now.
  stop() {
    this.text = this.text.slice(0, this.shown);
    this.end();
  }
}

// Keeps the newest text in view until the reader scrolls up; back at the bottom it follows again.
class Follow {
  constructor(e) {
    Object.assign(this, { e, on: true, top: 0 });
    e.addEventListener("wheel", (event) => { if (event.deltaY < 0) this.on = false; }, { passive: true });
    e.addEventListener("scroll", () => {
      if (this.gap() <= 4) this.on = true;
      else if (e.scrollTop < this.top - 2) this.on = false;
      this.top = e.scrollTop;
    }, { passive: true });
  }
  gap() {
    return this.e.scrollHeight - this.e.scrollTop - this.e.clientHeight;
  }
  stick() {
    if (this.on) this.top = this.e.scrollTop = this.e.scrollHeight;
  }
  bottom() {
    this.on = true;
    this.stick();
  }
}
const follow = new Follow(scroller);

// **bold**, *italic*, and [1] for a page on the web. An unfinished one stays text until the rest is there.
const PIECES = /(\*\*[^\n*]+\*\*|\*[^\s*][^*\n]*\*|\[\d{1,2}\])/;
function written(text, sources) {
  const out = document.createDocumentFragment();
  text.split(PIECES).forEach((piece, n) => {
    if (n % 2 === 0) return out.append(piece);
    if (piece.startsWith("**")) return out.append(make("strong", "", piece.slice(2, -2)));
    if (piece[0] === "*") return out.append(make("em", "", piece.slice(1, -1)));
    const source = sources.get(piece.slice(1, -1));
    if (source) out.append(outside(source, "cite", String(source.n)));
  });
  return out;
}
function outside(source, kind, ...inside) {
  const a = make("a", kind);
  Object.assign(a, { href: source.url, target: "_blank", rel: "noopener noreferrer", title: source.title });
  a.append(...inside);
  return a;
}

// Draws the text again and lets the newest letters fade in, each as far along as it is old.
function draw(e, text, pieces, sources) {
  e.replaceChildren(written(text, sources));
  if (calm.matches) return;
  const now = performance.now();
  const walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
  let node = null;
  while (walker.nextNode()) if (walker.currentNode.data.trim()) node = walker.currentNode;
  for (const piece of pieces.toReversed()) {
    const length = node ? Math.min(piece.length, node.data.length) : 0;
    if (!length) break;
    const tail = node.splitText(node.data.length - length);
    const letters = make("span", "fresh");
    letters.style.animationDelay = `${piece.at - now}ms`;
    tail.replaceWith(letters);
    letters.append(tail);
    if (!node.data) node = null;
  }
}

// ---- one question and its answer
class Turn {
  constructor(question) {
    this.e = make("div", "turn");
    this.steps = make("ol", "looked");
    this.now = make("p", "status");
    this.now.append(find(".orb").cloneNode(true), make("span", "shimmer", words.thinking + "…"));
    this.step = ""; // what it is doing now, for the list of steps
    this.answer = null;
    this.sources = new Map();
    this.later = []; // parts that come under the text wait until it is written
    this.ended = "";
    this.abort = new AbortController();
    this.writer = new Typewriter((text, pieces) => {
      draw(this.answer, text, pieces, this.sources);
      follow.stick();
    });
    this.e.append(this.steps, this.now);
    talk.append(make("p", "mine", question), this.e);
  }

  add(e) {
    if (this.now.isConnected) this.now.before(e);
    else this.e.append(e);
  }

  stepDone() {
    if (this.step) this.steps.append(make("li", "", this.step));
    this.step = "";
  }

  take(event) {
    if (this.ended) return;
    if (event.type === "conversation") conversation = event.id;
    else if (event.type === "status") {
      this.stepDone();
      if (event.step) this.step = event.text.replace(/\.$/, "");
      this.now.lastChild.textContent = event.text.replace(/\.$/, "") + "…";
    } else if (event.type === "text") {
      if (!this.answer) {
        this.stepDone();
        this.answer = make("p", "answer");
        this.now.replaceWith(this.answer);
      }
      this.writer.push(event.text);
    } else if (event.type === "sources") {
      event.items.forEach((source) => this.sources.set(String(source.n), source));
    } else if (event.type === "part") {
      // DOMParser never runs a script, and this HTML is Scopeo's own
      const part = Array.from(new DOMParser().parseFromString(event.html, "text/html").body.children);
      if (this.answer) this.later.push(...part);
      else part.forEach((e) => this.add(e));
    } else if (event.type === "error") this.end("error", event.text);
    else if (event.type === "done" || event.type === "stopped") this.end(event.type);
    follow.stick();
  }

  end(how, text = "") {
    if (this.ended) return;
    this.ended = how;
    if (how === "stopped") {
      this.writer.stop();
      this.later = [];
    }
    this.error = text;
  }

  // After the last event: wait for the letters, then everything that belongs under them.
  async close() {
    await this.writer.finish();
    this.stepDone();
    this.now.remove();
    const text = this.writer.text;
    if (this.answer) draw(this.answer, text, [], this.sources);
    this.e.append(...this.later);
    if (this.steps.children.length) {
      const looked = make("details", "looked-at");
      looked.append(make("summary", "", words.looked), this.steps.cloneNode(true));
      this.steps.replaceWith(looked);
    } else this.steps.remove();
    const cited = [...this.sources.values()].filter((source) => text.includes(`[${source.n}]`));
    if (cited.length) {
      const list = make("ul", "sources");
      list.setAttribute("aria-label", words.sources);
      for (const source of cited) {
        const item = make("li");
        item.append(outside(source, "", make("span", "cite", String(source.n)), make("span", "one-line", source.title), make("small", "muted", source.host)));
        list.append(item);
      }
      this.e.append(list);
    }
    if (this.ended === "stopped") this.e.append(make("p", "muted", words.stopped));
    if (this.ended === "error") this.e.append(make("p", "error", this.error));
    find("[data-said]").textContent = this.error || text; // read aloud once, not letter by letter
    follow.stick();
  }
}

async function ask(text) {
  if (!text.trim() || turn) return;
  const mine = (turn = new Turn(text.trim()));
  working();
  follow.bottom();
  try {
    const answer = await fetch("/helper/ask", {
      method: "POST",
      credentials: "same-origin",
      body: new URLSearchParams({ text, about, conversation }),
      signal: mine.abort.signal,
    });
    if (!answer.ok || !answer.headers.get("content-type")?.startsWith("text/event-stream")) throw new Error("no answer");
    const reader = answer.body.getReader();
    const decoder = new TextDecoder();
    let rest = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      const events = (rest + decoder.decode(value, { stream: true })).split("\n\n");
      rest = events.pop();
      events.forEach((event) => mine.take(JSON.parse(event.slice(6)))); // after "data: "
    }
  } catch {
    // said below
  }
  mine.end("error", words.lost); // only when nothing else ended it
  await mine.close();
  turn = null;
  working();
  if (words.state === "closed") words.news = "";
  remember();
}

// Stops at once on the screen; the server hears it too, so that the model is free for the next question.
function stop() {
  const mine = turn;
  if (!mine || mine.ended) return;
  mine.end("stopped");
  send.disabled = true;
  const cut = () => mine.abort.abort();
  if (!conversation) return cut();
  fetch("/helper/stop", { method: "POST", credentials: "same-origin", body: new URLSearchParams({ conversation }) }).catch(cut);
  setTimeout(cut, 2000);
}

// The look of the button and the form, while an answer is on its way or not.
function working() {
  box.toggleAttribute("data-busy", Boolean(turn));
  send.disabled = false;
  send.textContent = turn ? words.stop : words.send;
  follow.stick(); // the suggestions take room from the talk
}

// ---- open and closed
function grow(open, still) {
  if (still) box.classList.add("still");
  words.state = open ? "open" : "closed";
  if (still) setTimeout(() => box.classList.remove("still"), 50);
  delete words.news;
  opener.setAttribute("aria-expanded", open);
  panel.inert = !open;
  opener.inert = open;
  if (open) follow.stick();
}
opener.addEventListener("click", () => {
  grow(true);
  // On a phone the keyboard would cover half of it at once.
  if (matchMedia("(hover: hover)").matches) input.focus({ preventScroll: true });
  else panel.focus({ preventScroll: true });
  remember();
});
function close() {
  grow(false);
  opener.focus({ preventScroll: true });
  remember();
}
find("[data-close]").addEventListener("click", close);
box.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && words.state === "open") close();
});
// A phone's panel covers the page: make room for the title that was tapped.
talk.addEventListener("click", (event) => {
  if (narrow.matches && event.target.closest('a[href^="/"]')) close();
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (turn) return stop();
  const text = input.value;
  input.value = "";
  ask(text);
});
box.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-say]");
  if (!chip) return;
  if (!chip.hasAttribute("data-more-words")) return ask(chip.dataset.say);
  input.value = chip.dataset.say + " "; // they still have to finish this one
  input.focus();
});
find("[data-new]").addEventListener("click", () => {
  if (turn) {
    stop();
    turn.e.previousSibling?.remove();
    turn.e.remove();
  }
  conversation = "";
  talk.replaceChildren();
  remember();
});

// Going down the page the button becomes only the ball; going up, or at the top, its words are back.
let before = 0;
addEventListener("scroll", () => {
  if (Math.abs(scrollY - before) < 12) return;
  box.toggleAttribute("data-small", scrollY > before && scrollY > 80);
  before = scrollY;
}, { passive: true });

// ---- the page behind it
// Every page says what the helper can be asked there (templates/_app.html).
function look() {
  const page = document.querySelector("[data-helper-page]");
  box.hidden = !page;
  box.removeAttribute("data-small");
  if (!page) return;
  about = page.dataset.about;
  find("[data-label]").textContent = page.dataset.label;
  const line = find("[data-about-line]");
  line.hidden = !about;
  line.lastElementChild.textContent = page.dataset.name;
  find(".chips").replaceChildren(page.content.cloneNode(true));
  measure();
}
document.addEventListener("scopeo:page", look);
// The panel grows out of the button, so it has to know how wide the button is with these words.
const measure = () => box.style.setProperty("--from", opener.offsetWidth + "px");
new ResizeObserver(measure).observe(opener);

// iOS lays the keyboard over the page: keep the panel in the part above it.
function fit() {
  const seen = window.visualViewport;
  if (!seen) return;
  const keys = innerHeight - seen.height - seen.offsetTop;
  box.style.setProperty("--keys", Math.max(0, Math.round(keys)) + "px");
  box.style.setProperty("--seen", Math.round(seen.height) + "px");
  box.toggleAttribute("data-keys", keys > 100);
  follow.stick();
}
window.visualViewport?.addEventListener("resize", fit);
window.visualViewport?.addEventListener("scroll", fit);

// A form (a request, the language) loads the site again: put the conversation back, in this tab only.
function remember() {
  if (turn) return;
  try {
    const state = { at: Date.now(), html: talk.innerHTML, conversation, open: words.state === "open" };
    sessionStorage.setItem("helper", JSON.stringify(state));
  } catch {
    // full or not allowed: then it starts empty
  }
}
function recall() {
  try {
    const state = JSON.parse(sessionStorage.getItem("helper"));
    if (!state || Date.now() - state.at > KEEP) return;
    talk.innerHTML = state.html;
    conversation = state.conversation;
    if (state.open && !narrow.matches) grow(true, true);
  } catch {
    // nothing usable
  }
}

box.classList.add("still"); // no growing while the page loads
setTimeout(() => box.classList.remove("still"), 50);
look();
fit();
working();
recall();
