// Mode diaporama de la page « Présentation ».
//   → , Espace, Page suivante : partie suivante
//   ← , Page précédente      : partie précédente
//   Début / Fin               : page de titre / dernière partie
//   V                         : vue présentateur dans une autre fenêtre (notes,
//                               chronomètre, partie suivante) ; les notes
//                               disparaissent alors de la page projetée.
//                               Marche avec « zensical serve » (http://localhost:8000),
//                               pas en ouvrant le fichier HTML directement.
//   C                         : affiche ou cache le chronomètre sur la page
// Le chronomètre démarre au premier passage à la partie 1.
// Le reste du site n'est pas concerné : tout est ignoré hors de la page « .pres ».
(function () {
  "use strict";

  var DUREE_TOTALE = 15 * 60;
  var chronoDebut = null;
  var chronoVisible = false;
  var vue = null; // fenêtre de la vue présentateur

  function page() {
    return document.querySelector(".md-typeset .pres");
  }

  // Regroupe chaque titre de partie (h2) et ce qui le suit dans une <section>
  // qui occupe au moins tout l'écran : une partie = une « diapositive ».
  // Ce qui précède la partie 1 devient la page de titre.
  function decouper(pres) {
    pres.dataset.decoupe = "1";
    var section = document.createElement("section");
    section.className = "pres-partie pres-couverture";
    pres.insertBefore(section, pres.firstChild);
    Array.prototype.slice.call(pres.children).forEach(function (el) {
      if (el === section) return;
      if (el.tagName === "H2") {
        section = document.createElement("section");
        section.className = "pres-partie";
        pres.insertBefore(section, el);
      }
      section.appendChild(el);
    });
  }

  function parties() {
    var pres = page();
    return pres ? Array.prototype.slice.call(pres.querySelectorAll(".pres-partie:not(.pres-couverture)")) : [];
  }

  // Index de la partie affichée (-1 = page de titre)
  function partieCourante(liste) {
    var courante = -1;
    liste.forEach(function (s, i) {
      if (s.getBoundingClientRect().top <= window.innerHeight * 0.35) courante = i;
    });
    return courante;
  }

  function aller(liste, i) {
    if (i < 0) {
      window.scrollTo({ top: 0, behavior: "instant" });
      return;
    }
    i = Math.min(i, liste.length - 1);
    if (!chronoDebut) chronoDebut = Date.now();
    liste[i].scrollIntoView({ behavior: "instant", block: "start" }); // saut immédiat, comme un diaporama
  }

  function titre(section) {
    var h = section && section.querySelector("h2");
    return h ? h.textContent.replace(/¶\s*$/, "").trim() : "";
  }

  function secondes() {
    return chronoDebut ? Math.floor((Date.now() - chronoDebut) / 1000) : 0;
  }

  function mmss(s) {
    var signe = s < 0 ? "-" : "";
    s = Math.abs(s);
    var m = Math.floor(s / 60);
    var r = s % 60;
    return signe + m + ":" + (r < 10 ? "0" : "") + r;
  }

  // Plage prévue d'une partie, lue dans le titre de ses notes : « À dire · 5:00 → 7:00 »
  function plage(section) {
    var resume = section && section.querySelector("details > summary");
    var m = resume && resume.textContent.match(/(\d+):(\d\d)\s*→\s*(\d+):(\d\d)/);
    return m ? [m[1] * 60 + +m[2], m[3] * 60 + +m[4]] : null;
  }

  // ----- Compteur en bas à droite de la page projetée -----
  function badge() {
    var b = document.getElementById("pres-badge");
    if (!b) {
      b = document.createElement("div");
      b.id = "pres-badge";
      b.innerHTML = '<span class="pres-badge-num"></span><span class="pres-badge-chrono"></span>' +
        '<div class="pres-barre"><div></div></div>';
      document.body.appendChild(b);
    }
    return b;
  }

  function majBadge() {
    var liste = parties();
    var b = document.getElementById("pres-badge");
    if (!liste.length) {
      if (b && !b.hidden) b.hidden = true;
      return;
    }
    b = badge();
    b.hidden = false;
    var i = partieCourante(liste);
    var num = b.querySelector(".pres-badge-num");
    var texte = (i < 0 ? 0 : i + 1) + " / " + liste.length;
    if (num.textContent !== texte) num.textContent = texte;
    b.querySelector(".pres-barre div").style.width = ((i + 1) / liste.length) * 100 + "%";
    var chrono = b.querySelector(".pres-badge-chrono");
    chrono.hidden = !chronoVisible;
    if (chronoVisible) {
      var s = secondes();
      chrono.textContent = mmss(s) + " / " + mmss(DUREE_TOTALE);
      chrono.classList.toggle("pres-retard", s > DUREE_TOTALE);
    }
    majVue(liste, i);
  }

  // ----- Vue présentateur -----
  var STYLE_VUE =
    ":root{color-scheme:light dark;--fond:#fcfcfb;--texte:#1b1b1a;--doux:#6b6a64;--carte:#f0efec;--accent:#e2582a;--ok:#2e7d32}" +
    "@media (prefers-color-scheme:dark){:root{--fond:#1a1a19;--texte:#f0efec;--doux:#a3a19a;--carte:#2c2c2a;--accent:#ff8a5c;--ok:#7bc67e}}" +
    "body{margin:0;padding:20px 24px;background:var(--fond);color:var(--texte);font:16px/1.5 system-ui,'Segoe UI',sans-serif}" +
    "header{display:flex;flex-wrap:wrap;gap:12px 28px;align-items:baseline;border-bottom:2px solid var(--carte);padding-bottom:12px}" +
    ".chrono{font-size:44px;font-weight:700;font-variant-numeric:tabular-nums}" +
    ".etat{font-weight:600}.etat.retard{color:var(--accent)}.etat.avance,.etat.ok{color:var(--ok)}" +
    ".doux{color:var(--doux)}h1{font-size:24px;margin:16px 0 4px}" +
    ".notes{font-size:19px;line-height:1.55;background:var(--carte);border-radius:8px;padding:4px 18px;margin-top:12px}" +
    ".notes code{font-size:.9em}.suivant{margin-top:18px;color:var(--doux)}.suivant b{color:var(--texte)}" +
    "kbd{border:1px solid var(--doux);border-radius:4px;padding:0 5px;font-size:.85em}" +
    "button{font:inherit;padding:4px 12px;border-radius:6px;border:1px solid var(--doux);background:var(--carte);color:var(--texte);cursor:pointer}";

  function ouvrirVue() {
    if (vue && !vue.closed) {
      vue.focus();
      return;
    }
    vue = window.open("", "pres-presentateur", "width=900,height=720");
    if (!vue) return; // fenêtre bloquée par le navigateur
    var d = vue.document;
    d.open();
    d.write('<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Vue présentateur</title>' +
      "<style>" + STYLE_VUE + '</style></head><body><header><span class="chrono">0:00</span>' +
      '<span class="etat"></span><span class="doux">Partie <b class="num"></b></span>' +
      '<button class="raz" title="Remet le chronomètre à zéro">Chrono à zéro</button></header>' +
      '<h1></h1><div class="doux plage"></div><div class="notes"></div><div class="suivant"></div>' +
      '<p class="doux"><kbd>→</kbd> / <kbd>←</kbd> fonctionnent aussi dans cette fenêtre.</p></body></html>');
    d.close();
    d.addEventListener("keydown", surTouche);
    d.querySelector(".raz").addEventListener("click", function () {
      chronoDebut = Date.now();
      majBadge();
    });
    vue.addEventListener("beforeunload", function () {
      document.body.classList.remove("pres-projection");
    });
    document.body.classList.add("pres-projection");
    majBadge();
  }

  function majVue(liste, i) {
    if (!vue || vue.closed) {
      if (document.body.classList.contains("pres-projection")) document.body.classList.remove("pres-projection");
      return;
    }
    var d = vue.document;
    var pres = page();
    var section = i < 0 ? pres.querySelector(".pres-couverture") : liste[i];
    var s = secondes();
    d.querySelector(".chrono").textContent = mmss(s) + " / " + mmss(DUREE_TOTALE);
    d.querySelector(".num").textContent = (i < 0 ? 0 : i + 1) + " / " + liste.length;
    d.querySelector("h1").textContent = i < 0 ? "Page de titre" : titre(section);

    var p = plage(section);
    var etat = d.querySelector(".etat");
    etat.className = "etat";
    d.querySelector(".plage").textContent = p ? "Prévu : " + mmss(p[0]) + " → " + mmss(p[1]) : "";
    if (!chronoDebut) {
      etat.textContent = "Le chrono démarre à la partie 1";
    } else if (p && s > p[1]) {
      etat.textContent = "En retard de " + mmss(s - p[1]);
      etat.classList.add("retard");
    } else if (p && s < p[0]) {
      etat.textContent = "En avance de " + mmss(p[0] - s);
      etat.classList.add("avance");
    } else if (p) {
      etat.textContent = "À l'heure · encore " + mmss(p[1] - s) + " sur cette partie";
      etat.classList.add("ok");
    } else {
      etat.textContent = "";
    }

    // Notes : contenu des blocs repliables de la partie, sans leur titre
    var cle = String(i);
    var notes = d.querySelector(".notes");
    if (notes.dataset.partie !== cle) {
      notes.dataset.partie = cle;
      notes.innerHTML = "";
      section.querySelectorAll("details").forEach(function (det) {
        var copie = det.cloneNode(true);
        var resume = copie.querySelector("summary");
        var h = d.createElement("h3");
        h.textContent = resume ? resume.textContent : "";
        if (resume) resume.remove();
        notes.appendChild(h);
        Array.prototype.slice.call(copie.childNodes).forEach(function (n) {
          notes.appendChild(d.importNode(n, true));
        });
      });
      if (!notes.childNodes.length) notes.innerHTML = "<p>(pas de notes)</p>";
      var suivant = liste[i + 1];
      d.querySelector(".suivant").innerHTML = suivant ? "Ensuite : <b></b>" : "Dernière partie.";
      if (suivant) d.querySelector(".suivant b").textContent = titre(suivant);
    }
  }

  // ----- Clavier (page projetée et vue présentateur) -----
  function surTouche(e) {
    var liste = parties();
    if (!liste.length || e.ctrlKey || e.metaKey || e.altKey) return;
    var cible = e.target;
    if (cible && (cible.isContentEditable || /^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(cible.tagName))) return;
    var i = partieCourante(liste);
    switch (e.key) {
      case "ArrowRight":
      case "PageDown":
      case " ":
        aller(liste, i + 1);
        break;
      case "ArrowLeft":
      case "PageUp":
        aller(liste, i - 1);
        break;
      case "Home":
        aller(liste, -1);
        break;
      case "End":
        aller(liste, liste.length - 1);
        break;
      case "v":
      case "V":
        ouvrirVue();
        break;
      case "c":
      case "C":
        chronoVisible = !chronoVisible;
        majBadge();
        break;
      default:
        return;
    }
    e.preventDefault();
    e.stopPropagation(); // le thème a ses propres raccourcis (P, N...) : il ne doit pas voir ces touches
  }

  // Réduit les figures d'une partie juste assez pour qu'elle tienne dans
  // l'écran (les notes repliées ne comptent pas), quel que soit le vidéoprojecteur.
  function ajusterFigures() {
    var entete = document.querySelector(".md-header");
    var dispo = window.innerHeight - (entete ? entete.offsetHeight : 48) - 16;
    parties().forEach(function (section) {
      var images = Array.prototype.slice.call(section.querySelectorAll("img")).filter(function (img) {
        return img.offsetParent !== null && !img.closest("details");
      });
      if (!images.length) return;
      images.forEach(function (img) {
        img.style.maxHeight = "";
      });
      var contenu = Array.prototype.slice.call(section.children).filter(function (el) {
        return el.tagName !== "DETAILS" && el.offsetParent !== null;
      });
      if (!contenu.length) return;
      var haut = section.getBoundingClientRect().top;
      var bas = contenu[contenu.length - 1].getBoundingClientRect().bottom - haut;
      var depasse = bas - dispo;
      if (depasse <= 0) return;
      images.forEach(function (img) {
        var h = img.getBoundingClientRect().height;
        img.style.maxHeight = Math.max(160, h - depasse / images.length) + "px";
      });
    });
  }

  // N'agit qu'une fois par affichage de la page : la mise à jour du compteur
  // modifie elle-même la page et ne doit pas relancer la surveillance en boucle.
  function preparer() {
    var pres = page();
    if (pres && !pres.dataset.decoupe) {
      decouper(pres);
      pres.querySelectorAll("img").forEach(function (img) {
        if (!img.complete) img.addEventListener("load", ajusterFigures);
      });
      ajusterFigures();
      majBadge();
    } else if (!pres) {
      var b = document.getElementById("pres-badge");
      if (b && !b.hidden) b.hidden = true;
    }
  }

  window.addEventListener("keydown", surTouche, true); // avant les raccourcis du thème
  window.addEventListener("scroll", majBadge, { passive: true });
  window.addEventListener("resize", ajusterFigures);
  setInterval(function () {
    if (chronoVisible || (vue && !vue.closed)) majBadge();
  }, 1000);

  // Le site change de page sans recharger : on surveille le contenu.
  new MutationObserver(preparer).observe(document.body, { childList: true, subtree: true });
  preparer();
})();
