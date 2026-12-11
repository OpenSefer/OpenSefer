/* OpenSefer PDF-edition download (2026-11-25, v2).
 *
 * The books' printed-edition PDFs live outside git, in a directory
 * on this host, served by the site package at /pdfs/<slug>.pdf
 * (see sites/otzar/pdfs.py). This script adds a prominent download
 * block for the edition PDF inside the book page's "Download Text"
 * sidebar module, directly under its Download button — the PDF is
 * presented as part of the page's download options. It fetches
 * /pdfs/index.json (Sefaria title -> {url, pages, bytes}, built
 * server-side from the store's manifest) and matches the current
 * book from the URL's first path segment. If the sidebar module is
 * absent, the block falls back to the TOC tools row (.tocTools).
 *
 * The reader is a React SPA: the sidebar renders after load and
 * navigation does not reload the page, so a MutationObserver plus
 * a light URL poll re-run the placement, and a block placed for a
 * previous book is removed when the URL moves on. Dependency-free
 * and silent on any failure — a book without a PDF, or any error,
 * leaves the page exactly as upstream renders it.
 */
(function () {
  var map = null;
  var lastUrl = "";

  function norm(s) {
    return s.replace(/_/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
  }

  function currentTitle() {
    var seg = location.pathname.split("/").filter(Boolean)[0];
    if (!seg) return null;
    try {
      seg = decodeURIComponent(seg);
    } catch (e) {}
    return norm(seg);
  }

  function lookup() {
    var t = currentTitle();
    if (!t || !map) return null;
    if (Object.prototype.hasOwnProperty.call(map, t)) return map[t];
    // A work loaded as several indexes ("Haamek Davar on Genesis",
    // "... on Exodus") shares one edition PDF under its base title.
    for (var k in map) {
      if (t.indexOf(k + " on ") === 0) return map[k];
    }
    return null;
  }

  function entryUrl(e) {
    return typeof e === "string" ? e : e && e.url;
  }

  function fmtSize(bytes) {
    if (!bytes && bytes !== 0) return "";
    if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    return Math.max(1, Math.round(bytes / 1024)) + " KB";
  }

  function buildBlock(entry) {
    var url = entryUrl(entry);
    var block = document.createElement("div");
    block.className = "otzarPdfBlock";

    var label = document.createElement("div");
    label.className = "otzarPdfLabel";
    label.textContent = "Printed Edition";
    block.appendChild(label);

    var a = document.createElement("a");
    a.className = "otzarPdfLink";
    a.href = url;
    a.setAttribute("download", "");
    a.setAttribute("rel", "noopener");
    var badge = document.createElement("span");
    badge.className = "otzarPdfBadge";
    badge.textContent = "PDF";
    a.appendChild(badge);
    var txt = document.createElement("span");
    txt.textContent = "Download PDF Edition";
    a.appendChild(txt);
    block.appendChild(a);

    var meta = [];
    if (entry && entry.pages) meta.push(entry.pages.toLocaleString() + " pages");
    if (entry && entry.bytes) meta.push(fmtSize(entry.bytes));
    if (meta.length) {
      var m = document.createElement("div");
      m.className = "otzarPdfMeta";
      m.textContent = "The complete printed edition · " + meta.join(" · ");
      block.appendChild(m);
    }
    return block;
  }

  function place() {
    var entry = lookup();
    var url = entry && entryUrl(entry);
    var existing = document.querySelector(".otzarPdfBlock");
    if (!url) {
      if (existing) existing.remove();
      return;
    }
    if (existing) {
      var cur = existing.querySelector("a.otzarPdfLink");
      var host = existing.parentNode;
      var inModule = host && host.classList.contains("downloadTextModule");
      if (cur && cur.getAttribute("href") === url && (inModule || !document.querySelector(".downloadTextModule"))) return;
      existing.remove();
    }
    var module = document.querySelector(".downloadTextModule");
    if (module) {
      module.appendChild(buildBlock(entry));
      return;
    }
    var tools = document.querySelector(".tocTools");
    if (tools) tools.appendChild(buildBlock(entry));
  }

  function run() {
    if (location.href !== lastUrl) lastUrl = location.href;
    place();
  }

  fetch("/pdfs/index.json")
    .then(function (r) {
      return r.json();
    })
    .then(function (m) {
      map = m;
      run();
      new MutationObserver(run).observe(document.body, {
        childList: true,
        subtree: true,
      });
      setInterval(run, 1500);
    })
    .catch(function () {});
})();
