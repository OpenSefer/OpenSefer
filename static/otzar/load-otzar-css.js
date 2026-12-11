/* OpenSefer deferred loader: fonts, the mobile display-mode row,
 * the header logo's home navigation, and the Hebrew opening word.
 *
 * The theme stylesheet is NOT loaded from here anymore. Until
 * 2026-11-11 this script appended otzar.css to <head> at runtime —
 * which flashed upstream's original light styling on every page
 * load (owner report 2026-11-11 20:22): the browser painted with
 * upstream's CSS while the deferred loader was still fetching the
 * theme. The site package's middleware now emits otzar.css as a
 * render-blocking <link> in <head>, preceded by an inline
 * ground-colour <style>, so no upstream-styled paint can occur
 * (see ../LIVE-VERIFICATION.md, Addendum 30).
 *
 * Four jobs remain for JS:
 *
 * 1. The font stylesheet (Frank Ruhl Libre + EB Garamond — the
 *    families named in otzar.css; see fonts.md). It stays a runtime
 *    append on purpose: a slow font fetch must never block first
 *    paint. Text paints in fallback faces and swaps when the fonts
 *    arrive (display=swap).
 *
 * 2. The mobile menu's display-mode row (2026-11-11). The desktop
 *    System / Light / Dark control is a React component riding the
 *    language toggle (overrides/DropdownMenu.jsx), but the mobile
 *    slide-out menu's language row (MobileInterfaceLanguageToggle)
 *    is internal to upstream's Header.jsx and no override lane can
 *    reach inside it — so this script builds the matching row into
 *    the rendered menu, directly after the language row, in the
 *    language row's own markup pattern (.mobileInterfaceLanguageToggle
 *    block, options separated by '•', the non-current options
 *    carrying upstream's 'inactive' class). Labels are read from
 *    the app's own i18n — window.Sefaria._('otzar.display_mode_*'),
 *    keys added by overrides/strings.js — never hardcoded here; if
 *    the app's strings are somehow unavailable the row is simply
 *    not built. A MutationObserver re-builds the row if React's
 *    render cycle ever drops it and re-syncs its active state.
 *    The mode contract (storage key 'otzar-color-mode', <html
 *    data-mode> stamping, the 'otzar:color-mode-change' event) is
 *    shared with overrides/DropdownMenu.jsx and the middleware's
 *    pre-paint stamp — keep the three in step.
 *
 * 3. The header logo's home navigation (2026-11-26). The logo is
 *    a plain <a href="/"> in upstream's Header.jsx, but the app
 *    intercepts in-app link clicks (ReaderApp's document-level
 *    handling routes "/" to its library panel and prevents the
 *    default), so a logo click never requests the root path and
 *    never reaches this package's home page — the one the
 *    middleware serves at "/". The capture-phase document click
 *    listener at the end of this file recognises a plain click on
 *    the logo anchor and performs a real navigation to "/"
 *    before the app's handler sees the event. Modifier and
 *    non-primary clicks are left entirely alone, as is every
 *    other link on the page.
 *
 * 4. The Hebrew opening word (2026-11-26). The chapter opening
 *    leaf (otzar.css, OPEN) gives the English column a CSS
 *    ::first-letter drop initial, but the Hebrew column opens
 *    the way a printed sefer does — its first word set larger —
 *    and no CSS selector can address a word. A ::first-letter
 *    initial on pointed Hebrew also displaces the vowel mark
 *    from its letter, while a wrapped word carries its marks
 *    with it. So this script wraps the opening segment's first
 *    Hebrew word (letters and combining marks together, across
 *    a maqaf, with attached punctuation) in a span.otzarFirstWord
 *    for the OPEN rule to style. The reader replaces its ranges
 *    on in-app navigation, so a MutationObserver re-applies the
 *    wrap to each newly rendered opening; the wrap is idempotent
 *    and a page carries exactly one.
 *
 * Versioning is owned by the middleware: its _LOADER_VERSION
 * stamps this script's URL and the otzar.css URL alike. This
 * file carries no version of its own.
 */
(function () {
  var fonts = document.createElement("link");
  fonts.rel = "stylesheet";
  fonts.href =
    "https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,500;0,600;1,400" +
    "&family=Frank+Ruhl+Libre:wght@400;500;700;900&display=swap";
  document.head.appendChild(fonts);
})();

(function () {
  var STORAGE_KEY = "otzar-color-mode";
  var MODE_EVENT = "otzar:color-mode-change";
  var MODES = ["system", "light", "dark"];
  var ROW_ID = "otzarModeRow";

  function readMode() {
    try {
      var m = window.localStorage.getItem(STORAGE_KEY);
      return MODES.indexOf(m) >= 0 ? m : "system";
    } catch (e) {
      return document.documentElement.getAttribute("data-mode") || "system";
    }
  }

  function stampMode(mode) {
    var el = document.documentElement;
    if (mode === "dark") {
      el.setAttribute("data-mode", "dark");
    } else if (mode === "light") {
      el.setAttribute("data-mode", "light");
    } else {
      el.removeAttribute("data-mode");
    }
  }

  function applyMode(mode) {
    try {
      window.localStorage.setItem(STORAGE_KEY, mode);
    } catch (e) {
      /* storage unavailable: the stamp still applies the choice
         for this page view. */
    }
    stampMode(mode);
    window.dispatchEvent(new CustomEvent(MODE_EVENT, { detail: mode }));
  }

  function labelFor(mode) {
    // The app's own i18n, or null while it is not up yet.
    try {
      var S = window.Sefaria;
      if (S && typeof S._ === "function") {
        var v = S._("otzar.display_mode_" + mode);
        if (typeof v === "string" && v && v !== "otzar.display_mode_" + mode) {
          return v;
        }
      }
    } catch (e) {
      /* fall through */
    }
    return null;
  }

  function syncRow(row) {
    var current = readMode();
    var links = row.querySelectorAll("a[data-otzar-mode]");
    for (var i = 0; i < links.length; i++) {
      var isCurrent = links[i].getAttribute("data-otzar-mode") === current;
      links[i].classList.toggle("inactive", !isCurrent);
      links[i].setAttribute("aria-pressed", isCurrent ? "true" : "false");
    }
  }

  function buildRow() {
    var row = document.createElement("div");
    row.className = "mobileInterfaceLanguageToggle otzarModeRow";
    row.id = ROW_ID;
    var icon = document.createElement("i");
    icon.className = "fa fa-adjust otzarModeIcon";
    icon.setAttribute("aria-hidden", "true");
    row.appendChild(icon);
    MODES.forEach(function (m, i) {
      var label = labelFor(m);
      if (label === null) return;
      if (i > 0) {
        var sep = document.createElement("span");
        sep.className = "separator";
        sep.textContent = "•";
        row.appendChild(sep);
      }
      var a = document.createElement("a");
      a.href = "#";
      a.setAttribute("data-otzar-mode", m);
      a.textContent = label;
      row.appendChild(a);
    });
    if (!row.querySelectorAll("a[data-otzar-mode]").length) return null;
    row.addEventListener("click", function (e) {
      var a =
        e.target && e.target.closest
          ? e.target.closest("a[data-otzar-mode]")
          : null;
      if (!a) return;
      e.preventDefault();
      applyMode(a.getAttribute("data-otzar-mode"));
      syncRow(row);
    });
    return row;
  }

  function ensureRow() {
    var anchor = document.querySelector(".mobileInterfaceLanguageToggle:not(.otzarModeRow)");
    var row = document.getElementById(ROW_ID);
    if (!anchor) {
      if (row) row.remove();
      return;
    }
    if (row) {
      if (row.previousElementSibling === anchor) {
        syncRow(row);
        return;
      }
      row.parentNode.removeChild(row); // misplaced (menu re-rendered): rebuild
    }
    if (labelFor("system") === null) return; // app strings not up yet
    row = buildRow();
    if (!row) return;
    anchor.parentNode.insertBefore(row, anchor.nextSibling);
    syncRow(row);
  }

  ensureRow();
  // The menu may render (or re-render) after this deferred script
  // runs; watch for the language row and keep ours beside it.
  if (window.MutationObserver) {
    var observer = new MutationObserver(function () {
      ensureRow();
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
    });
  }
  // Belt and braces for slow app boot: retry briefly even if no DOM
  // mutation happens to fire the observer.
  var tries = 0;
  var timer = window.setInterval(function () {
    tries += 1;
    ensureRow();
    if (document.getElementById(ROW_ID) || tries >= 40) {
      window.clearInterval(timer);
    }
  }, 250);
  window.addEventListener(MODE_EVENT, function () {
    var row = document.getElementById(ROW_ID);
    if (row) syncRow(row);
  });
  window.addEventListener("storage", function (event) {
    if (event.key !== STORAGE_KEY && event.key !== null) return;
    stampMode(readMode());
    var row = document.getElementById(ROW_ID);
    if (row) syncRow(row);
  });
})();

(function () {
  // Job 3 from the header comment: the header logo goes home for
  // real. Registered once — this script is deferred and runs once
  // per page load, but the guard keeps any duplicate injection
  // from stacking a second listener.
  if (window.__otzarLogoHomeNav) return;
  window.__otzarLogoHomeNav = true;
  document.addEventListener(
    "click",
    function (e) {
      // Plain primary-button clicks only. Modifier clicks (open
      // in a new tab or window) and middle clicks belong to the
      // browser; anything else is the app's business.
      if (e.button !== 0) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var a =
        e.target && e.target.closest ? e.target.closest("a.home") : null;
      if (!a) return;
      var path;
      try {
        path = new URL(a.href).pathname;
      } catch (err) {
        return;
      }
      if (path !== "/") return;
      // This listener sits in the document's capture phase and
      // was registered before the app mounted its own handlers,
      // so stopping the event here keeps the app's router from
      // ever seeing the click; the navigation below is then a
      // plain full load of the root path.
      e.stopImmediatePropagation();
      e.preventDefault();
      window.location.assign("/");
    },
    true
  );
})();

(function () {
  // Job 4 from the header comment: wrap the opening segment's
  // first Hebrew word for the OPEN rule to style. Registered
  // once, behind the same kind of guard as job 3.
  if (window.__otzarFirstWord) return;
  window.__otzarFirstWord = true;

  var WORD_CLASS = "otzarFirstWord";
  // The same scope the OPEN CSS keys the leaf and the English
  // initial to: the first rendered range of the basetext, in a
  // non-continuous reader panel.
  var TARGET =
    ".readerPanel:not(.continuous) .basetext .text " +
    ".rangeSpan:first-of-type .segment .segmentText " +
    ".contentSpan.he.primary";

  // A Hebrew word: letters, each carrying its combining marks
  // (nikud, dagesh, cantillation — the marks travel with the
  // word, which is the point of wrapping it), continued across
  // a maqaf (U+05BE), which joins its two parts into one word.
  // Punctuation attached to the word — an opening quote or
  // parenthesis before it, a stop directly after it — is part
  // of the wrapped run.
  var WORDCHARS =
    "[\\u0591-\\u05BD\\u05BF\\u05C1\\u05C2\\u05C4-\\u05C7" +
    "\\u05D0-\\u05EA\\u05F0-\\u05F2]";
  var WORD_RE = new RegExp(
    "^(\\s*)" +
      "([\"'\\(\\[\\{\\u00AB\\u2039\\u2018\\u2019\\u201C\\u201D\\u05F3\\u05F4]*)" +
      "(" + WORDCHARS + "+(?:\\u05BE" + WORDCHARS + "+)*)" +
      "([.,:;!?%\\u05C0\\u05C3]*)"
  );

  function wrapOpeningWord() {
    var he = document.querySelector(TARGET);
    if (!he) return;
    if (he.querySelector("." + WORD_CLASS)) return; // already wrapped
    var node = he.firstChild;
    // Only a plain leading text node can be split safely. A
    // span that opens with markup is left exactly as rendered.
    if (!node || node.nodeType !== 3) return;
    var m = WORD_RE.exec(node.nodeValue);
    if (!m) return;
    var start = m[1].length;
    var total = m[2].length + m[3].length + m[4].length;
    if (!m[3] || !total) return;
    node.splitText(start + total);
    var wordNode = node.splitText(start);
    var wrap = document.createElement("span");
    wrap.className = WORD_CLASS;
    wordNode.parentNode.replaceChild(wrap, wordNode);
    wrap.appendChild(wordNode);
  }

  wrapOpeningWord();
  // The reader renders (and re-renders, on in-app navigation)
  // its ranges after this deferred script runs; watch for the
  // opening range and keep its first Hebrew word wrapped. The
  // wrap itself fires this observer once more and is then a
  // no-op — the wrapped span is detected above.
  if (window.MutationObserver) {
    var observer = new MutationObserver(function () {
      wrapOpeningWord();
    });
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
    });
  }
})();
