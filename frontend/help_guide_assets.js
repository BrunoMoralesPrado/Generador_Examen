/* ==========================================================================
   Guías de ayuda con maquetas interactivas de la interfaz BUAP
   --------------------------------------------------------------------------
   Expone:
     window.BUAP_HELP_GUIDES   -> catálogo de 7 guías (id, category, title,
                                  subtitle, mockupHtml, steps, tip)
     window.BUAP_HELP_UI       -> pequeñas acciones para que las maquetas
                                  respondan al clic (contadores, mezcla, etc.)
   Las maquetas están dibujadas con HTML, clases Tailwind y SVG inline; no usan
   capturas de pantalla ni emojis. Los estilos propios llevan el prefijo "hg-".
   ========================================================================== */
(function () {
  'use strict';

  var NAVY = '#003B5C';
  var CEL = '#009CDE';

  /* ------------------------------------------------------------------ CSS */
  var CSS = [
    '.hg{color:#0f172a;line-height:1.35}',
    '.hg *{box-sizing:border-box}',
    '.hg-pin{position:absolute;z-index:5;width:24px;height:24px;border-radius:999px;background:#009CDE;color:#fff;border:2px solid #003B5C;font-weight:800;font-size:12px;line-height:20px;text-align:center;animation:hgPulse 2.2s infinite}',
    '.hg-pin-inline{position:static;display:inline-block;flex:none;animation:none}',
    '@keyframes hgPulse{0%{box-shadow:0 0 0 0 rgba(0,156,222,.55)}70%{box-shadow:0 0 0 9px rgba(0,156,222,0)}100%{box-shadow:0 0 0 0 rgba(0,156,222,0)}}',
    '.hg-cursor{position:absolute;z-index:6;pointer-events:none;animation:hgNudge 2.4s ease-in-out infinite}',
    '@keyframes hgNudge{0%,100%{transform:translate(0,0)}50%{transform:translate(7px,7px)}}',
    '.hg-flow{stroke-dasharray:6 6;animation:hgDash 1s linear infinite}',
    '@keyframes hgDash{to{stroke-dashoffset:-12}}',
    '.hg-travel{animation:hgTravel 2.6s ease-in-out infinite}',
    '@keyframes hgTravel{0%{transform:translateX(0);opacity:0}15%{opacity:1}85%{opacity:1}100%{transform:translateX(34px);opacity:0}}',
    '.hg-btn{cursor:pointer;user-select:none;transition:background .15s,border-color .15s,color .15s,transform .1s}',
    '.hg-btn:hover{transform:translateY(-1px)}',
    '.hg-btn:active{transform:translateY(0)}',
    '.hg-card{transition:border-color .2s,background .2s,transform .2s}',
    '.hg-card.hg-on{border-color:#009CDE!important;background:#F0F9FF!important;transform:translateY(-2px)}',
    '.hg-opt.hg-on{border-color:#009CDE!important;background:#E6F6FD!important}',
    '.hg-hide{display:none!important}',
    '.hg-fade{animation:hgFade .35s ease both}',
    '@keyframes hgFade{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}',
    '.hg-spin{animation:hgSpin .9s linear infinite}',
    '@keyframes hgSpin{to{transform:rotate(360deg)}}',
    '.hg-frac{display:inline-flex;flex-direction:column;align-items:center;vertical-align:middle;margin:0 3px;line-height:1.1;font-size:.85em}',
    '.hg-frac>span:first-child{border-bottom:1.5px solid #0f172a;padding:0 3px}',
    '.hg-sqrt{border-top:1.5px solid #0f172a;padding:0 2px;margin-left:1px}',
    '.hg-paper{background:#fff;border:1px solid #CBD5E1}',
    '.hg-range{width:100%;accent-color:#009CDE}',
    '@media (prefers-reduced-motion:reduce){.hg-pin,.hg-cursor,.hg-flow,.hg-travel,.hg-spin{animation:none!important}}'
  ].join('\n');

  function injectCss() {
    if (typeof document === 'undefined' || document.getElementById('hg-styles')) return;
    var el = document.createElement('style');
    el.id = 'hg-styles';
    el.textContent = CSS;
    (document.head || document.documentElement).appendChild(el);
  }
  injectCss();

  /* ------------------------------------------------------------- Iconos SVG */
  var P = {
    upload: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>',
    file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
    table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 4v16"/>',
    check: '<path d="M5 12l5 5 9-10"/>',
    shuffle: '<path d="M16 4h5v5M4 20 21 4M21 15v5h-5M15 15l6 5M4 5l5 5"/>',
    download: '<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>',
    save: '<path d="M5 3h11l3 3v15H5z"/><path d="M8 3v5h7V3M8 21v-7h8v7"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.7"/><path d="m21 16-5-5-8 8"/>',
    spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 17v4M17 19h4"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    pencil: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
    book: '<path d="M5 4h10a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h10"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    zip: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M10 11h2M10 14h2M10 17h2"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    key: '<circle cx="8" cy="14" r="4"/><path d="m11 11 8-8M16 6l3 3"/>',
    eraser: '<path d="m7 21-4-4 11-11 7 7-7 7z"/><path d="M10 14l5 5"/>',
    refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
    split: '<path d="M4 6h16M4 12h10M4 18h16"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>'
  };

  function ic(name, size, cls) {
    size = size || 16;
    return '<svg width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="' + (cls || '') + ' flex-none">' + (P[name] || '') + '</svg>';
  }

  function pin(n, pos) {
    return '<span class="hg-pin" style="' + (pos || '') + '">' + n + '</span>';
  }

  function pinInline(n) {
    return '<span class="hg-pin hg-pin-inline">' + n + '</span>';
  }

  function cursor(pos) {
    return '<svg class="hg-cursor" style="' + pos + '" width="26" height="26" viewBox="0 0 24 24" aria-hidden="true">' +
      '<path d="M5 3l14 7-6 2-2 6z" fill="#003B5C" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  }

  function legend(items) {
    var out = '<div class="mt-3 grid gap-1.5 sm:grid-cols-' + Math.min(items.length, 3) + '">';
    items.forEach(function (it) {
      out += '<div class="flex items-start gap-2 rounded-lg bg-white border border-slate-200 px-2.5 py-1.5 text-[11px] text-slate-600">' +
        pinInline(it[0]) + '<span><b class="text-[#003B5C]">' + it[1] + '</b> ' + it[2] + '</span></div>';
    });
    return out + '</div>';
  }

  function hint(text) {
    return '<div class="flex items-center gap-1.5 text-[11px] font-semibold text-[#003B5C] mb-2">' +
      '<span class="text-[#009CDE]">' + ic('info', 14) + '</span>' + text + '</div>';
  }

  function winBar(title) {
    return '<div class="flex items-center gap-1.5 px-3 py-2 bg-[#003B5C] text-white">' +
      '<span class="w-2 h-2 rounded-full bg-white/40"></span><span class="w-2 h-2 rounded-full bg-white/40"></span><span class="w-2 h-2 rounded-full bg-white/40"></span>' +
      '<span class="ml-2 text-[11px] font-bold tracking-wide">' + title + '</span></div>';
  }

  function wrap(id, inner) {
    return '<div class="hg relative" data-hg="' + id + '">' + inner + '</div>';
  }

  function stepper(n, label, hide) {
    return '<span class="inline-flex items-center gap-1.5"><span class="grid place-items-center w-5 h-5 rounded-full bg-[#009CDE] text-white text-[10px] font-extrabold">' + n + '</span>' + label + '</span>';
  }

  /* ----------------------------------------------------------------- Acciones */
  var UI = (window.BUAP_HELP_UI = window.BUAP_HELP_UI || {});

  function root(el) { return el.closest('[data-hg]'); }
  function $(el, sel) { return root(el).querySelector(sel); }
  function $$(el, sel) { return Array.prototype.slice.call(root(el).querySelectorAll(sel)); }
  function show(node, on) { if (node) node.classList[on ? 'remove' : 'add']('hg-hide'); }
  function setText(r, role, text) { var n = r.querySelector('[data-role="' + role + '"]'); if (n) n.textContent = text; }
  function setHtml(r, role, html) { var n = r.querySelector('[data-role="' + role + '"]'); if (n) n.innerHTML = html; }

  /* 1 · Vista general */
  UI.step = function (el, n) {
    var r = root(el);
    var cards = r.querySelectorAll('[data-step-card]');
    var cap = '';
    Array.prototype.forEach.call(cards, function (c, i) {
      var on = i + 1 === n;
      c.classList[on ? 'add' : 'remove']('hg-on');
      if (on) cap = c.getAttribute('data-cap');
    });
    var box = r.querySelector('[data-role="cap"]');
    if (box) { box.innerHTML = cap; box.classList.remove('hg-fade'); void box.offsetWidth; box.classList.add('hg-fade'); }
  };

  /* Contadores genéricos */
  UI.count = function (el, key, delta) {
    var r = root(el);
    var s = r.querySelector('[data-n="' + key + '"]');
    if (!s) return;
    var min = parseInt(s.getAttribute('data-min') || '0', 10);
    var max = parseInt(s.getAttribute('data-max') || '20', 10);
    var v = Math.max(min, Math.min(max, parseInt(s.textContent, 10) + delta));
    s.textContent = v;
    UI.refresh(r);
  };

  function num(r, key) {
    var s = r.querySelector('[data-n="' + key + '"]');
    return s ? parseInt(s.textContent, 10) || 0 : 0;
  }

  UI.refresh = function (r) {
    var id = r.getAttribute('data-hg');
    if (id === 'upload_and_templates') refreshTemplate(r);
    if (id === 'study_doc_generator') refreshStudy(r);
    if (id === 'versions_and_shuffle') refreshTopics(r);
  };

  /* 2 · Plantilla a medida */
  function badge(type) {
    var map = {
      mc: ['Opción múltiple', '#E6F6FD', '#0369A1'],
      tf: ['Verdadero / Falso', '#ECFDF5', '#047857'],
      open: ['Abierta', '#FFF7ED', '#C2410C']
    };
    var m = map[type];
    return '<span style="background:' + m[1] + ';color:' + m[2] + '" class="px-1.5 py-0.5 rounded text-[9px] font-bold whitespace-nowrap">' + m[0] + '</span>';
  }

  function refreshTemplate(r) {
    var mc = num(r, 'mc'), tf = num(r, 'tf'), op = num(r, 'open');
    var list = [];
    var i;
    for (i = 0; i < mc; i++) list.push(['mc', 'A) B) C) D)']);
    for (i = 0; i < tf; i++) list.push(['tf', 'Verdadero / Falso']);
    for (i = 0; i < op; i++) list.push(['open', 'a)  b)  c)']);
    var html = '';
    list.slice(0, 5).forEach(function (it, k) {
      var cell = 'Escribe aquí tu pregunta';
      if (k === 0) {
        cell += '<span data-role="enterline" class="hg-hide block text-[#0369A1] font-semibold">y sigue en otra línea (Enter)</span>';
      }
      html += '<tr class="border-t border-slate-200"><td class="px-1.5 py-1 font-bold text-slate-400">' + (k + 1) + '</td><td class="px-1.5 py-1">' + badge(it[0]) + '</td><td class="px-1.5 py-1 text-slate-600">' + cell + '</td><td class="px-1.5 py-1 text-slate-400 whitespace-nowrap">' + it[1] + '</td></tr>';
    });
    if (list.length > 5) {
      html += '<tr class="border-t border-slate-200"><td colspan="4" class="px-1.5 py-1 text-center text-slate-400">y ' + (list.length - 5) + ' filas más con la misma forma</td></tr>';
    }
    if (!list.length) {
      html = '<tr><td colspan="4" class="px-1.5 py-3 text-center text-slate-400">Elige al menos una pregunta</td></tr>';
    }
    setHtml(r, 'rows', html);
    setText(r, 'total', list.length + (list.length === 1 ? ' fila' : ' filas'));
    if (r.getAttribute('data-enter') === '1') {
      show(r.querySelector('[data-role="enterline"]'), true);
    }
  }

  UI.enter = function (el) {
    var r = root(el);
    var on = r.getAttribute('data-enter') !== '1';
    r.setAttribute('data-enter', on ? '1' : '0');
    show(r.querySelector('[data-role="enterline"]'), on);
    show(r.querySelector('[data-role="enterok"]'), on);
    setText(r, 'enterbtn', on ? 'Quitar el salto de línea' : 'Probar: dar Enter dentro de una celda');
  };

  UI.fmt = function (el, f) {
    var r = root(el);
    $$(el, '[data-fmt]').forEach(function (b) {
      var on = b.getAttribute('data-fmt') === f;
      b.style.background = on ? NAVY : '#fff';
      b.style.color = on ? '#fff' : '#475569';
    });
    setText(r, 'ext', f === 'docx' ? '.docx' : '.xlsx');
    setText(r, 'fmtname', f === 'docx' ? 'Tabla de Word' : 'Hoja de Excel');
  };

  /* 3 · Generar desde un documento */
  UI.doc = function (el, kind) {
    var r = root(el);
    $$(el, '[data-doc]').forEach(function (b) {
      b.classList[b.getAttribute('data-doc') === kind ? 'add' : 'remove']('hg-on');
    });
    setText(r, 'docname', { pdf: 'Apuntes_Sistemas_Operativos.pdf', docx: 'Resumen_Unidad_2.docx', txt: 'Lectura_Capitulo_3.txt' }[kind]);
  };

  function refreshStudy(r) {
    var mc = num(r, 'mc'), tf = num(r, 'tf'), op = num(r, 'open');
    show(r.querySelector('[data-card="mc"]'), mc > 0);
    show(r.querySelector('[data-card="tf"]'), tf > 0);
    show(r.querySelector('[data-card="open"]'), op > 0);
    var total = mc + tf + op;
    setText(r, 'made', total + (total === 1 ? ' pregunta lista' : ' preguntas listas') + ': ' + mc + ' de opción múltiple, ' + tf + ' de verdadero/falso y ' + op + ' abiertas');
    setText(r, 'gen-total', total ? 'Crear ' + total + (total === 1 ? ' pregunta' : ' preguntas') + ' con sus respuestas' : 'Elige cuántas preguntas quieres');
  }

  UI.generate = function (el) {
    var r = root(el);
    var load = r.querySelector('[data-role="loading"]');
    var res = r.querySelector('[data-role="results"]');
    var empty = r.querySelector('[data-role="empty"]');
    show(empty, false);
    show(res, false);
    show(load, true);
    setTimeout(function () {
      show(load, false);
      show(res, true);
      res.classList.remove('hg-fade'); void res.offsetWidth; res.classList.add('hg-fade');
    }, 1100);
  };

  /* 4 · Editor con ecuaciones */
  var MATH = {
    frac: { raw: '\\frac{a}{b}', html: '<span class="hg-frac"><span>a</span><span>b</span></span>' },
    pow: { raw: 'x^{2}', html: 'x<sup>2</sup>' },
    sqrt: { raw: '\\sqrt{x}', html: '<span>&radic;</span><span class="hg-sqrt">x</span>' },
    integral: { raw: '\\int f(x)\\,dx', html: '&int; f(x) dx' },
    pi: { raw: '\\pi', html: '&pi;' }
  };

  UI.math = function (el, kind) {
    var r = root(el);
    var prev = r.querySelector('[data-role="prev"]');
    var raw = r.querySelector('[data-role="raw"]');
    if (prev.getAttribute('data-empty') === '1') {
      prev.innerHTML = '';
      raw.textContent = '';
      prev.setAttribute('data-empty', '0');
    }
    var m = MATH[kind];
    prev.insertAdjacentHTML('beforeend', '<span class="hg-fade">' + m.html + '</span><span> &nbsp;</span>');
    raw.textContent += (raw.textContent ? '  ' : '') + m.raw;
  };

  UI.mathReset = function (el) {
    var r = root(el);
    var prev = r.querySelector('[data-role="prev"]');
    prev.innerHTML = '<span class="text-slate-400">Toca un botón de arriba y mira cómo queda</span>';
    prev.setAttribute('data-empty', '1');
    r.querySelector('[data-role="raw"]').textContent = '';
  };

  UI.image = function (el) {
    var r = root(el);
    var on = r.getAttribute('data-img') !== '1';
    r.setAttribute('data-img', on ? '1' : '0');
    show(r.querySelector('[data-role="img-empty"]'), !on);
    show(r.querySelector('[data-role="img-full"]'), on);
  };

  UI.split = function (el) {
    var r = root(el);
    var on = r.getAttribute('data-split') !== '1';
    r.setAttribute('data-split', on ? '1' : '0');
    show(r.querySelector('[data-role="inc-one"]'), !on);
    show(r.querySelector('[data-role="inc-many"]'), on);
    setText(r, 'splitbtn', on ? 'Volver a juntarlos' : 'Separar incisos a), b), c)');
  };

  /* 5 · Versiones y mezcla */
  function refreshTopics(r) {
    var total = 0;
    ['t1', 't2', 't3'].forEach(function (k) {
      var s = r.querySelector('[data-n="' + k + '"]');
      var v = num(r, k);
      var max = parseInt(s.getAttribute('data-max'), 10);
      total += v;
      var bar = r.querySelector('[data-bar="' + k + '"]');
      if (bar) bar.style.width = Math.round((v / max) * 100) + '%';
    });
    setText(r, 'tot', total);
    var cv = r.querySelector('[data-role="vers"]');
    setText(r, 'perexam', total + ' preguntas en cada examen');
  }

  UI.versions = function (el) {
    var r = root(el);
    var n = parseInt(el.value, 10);
    setText(r, 'vn', n);
    setText(r, 'vlabel', n === 1 ? 'versión' : 'versiones');
    var chips = '';
    var shown = Math.min(n, 4);
    for (var i = 1; i <= shown; i++) {
      chips += '<span class="px-2 py-0.5 rounded-md bg-[#E6F6FD] border border-[#009CDE]/40 text-[#003B5C] text-[10px] font-bold">Caso #' + ('00' + i).slice(-3) + '</span>';
    }
    if (n > shown) chips += '<span class="px-2 py-0.5 text-[10px] font-bold text-slate-500">y ' + (n - shown) + ' más</span>';
    setHtml(r, 'chips', chips);
    setText(r, 'zipcount', n === 1 ? '1 examen + 1 clave maestra' : n + ' exámenes + 1 clave maestra');
  };

  UI.sheet = function (el, which) {
    var r = root(el);
    $$(el, '[data-sheet-tab]').forEach(function (b) {
      var on = b.getAttribute('data-sheet-tab') === which;
      b.style.background = on ? NAVY : '#fff';
      b.style.color = on ? '#fff' : '#475569';
    });
    $$(el, '[data-sheet]').forEach(function (s) {
      var on = which === 'both' || s.getAttribute('data-sheet') === which;
      show(s, on);
    });
  };

  /* 6 · Diseño y descarga */
  UI.style = function (el, mode) {
    var r = root(el);
    $$(el, '[data-style]').forEach(function (b) {
      b.classList[b.getAttribute('data-style') === mode ? 'add' : 'remove']('hg-on');
    });
    ['buap', 'logo', 'ink'].forEach(function (m) {
      show(r.querySelector('[data-head="' + m + '"]'), m === mode);
    });
    setText(r, 'stylename', { buap: 'Oficial BUAP', logo: 'Tu propio logotipo', ink: 'Ahorro de tinta' }[mode]);
  };

  UI.export = function (el, f) {
    var r = root(el);
    $$(el, '[data-exp]').forEach(function (b) {
      var on = b.getAttribute('data-exp') === f;
      b.style.background = on ? NAVY : '#fff';
      b.style.color = on ? '#fff' : '#475569';
    });
    var ext = f === 'pdf' ? '.pdf' : '.docx';
    Array.prototype.forEach.call(r.querySelectorAll('[data-role="ext"]'), function (n) { n.textContent = ext; });
  };

  /* 7 · Panel lateral y biblioteca */
  var SAMPLES = {
    computacion: ['Sistemas Operativos', 18],
    matematicas: ['Matemáticas y Álgebra', 15],
    quimica: ['Química General', 14],
    fisica: ['Física y Control', 12],
    espanol: ['Español y Redacción', 10]
  };

  function lib(r, state, note) {
    setText(r, 'q-count', state.q);
    setText(r, 'q-subject', state.subject || 'Sin materia');
    setText(r, 'q-prof', state.prof || 'Sin nombre');
    var s = r.querySelector('[data-role="q-subject"]'); if (s) s.style.color = state.subject ? '#fff' : 'rgba(186,230,253,.55)';
    var p = r.querySelector('[data-role="q-prof"]'); if (p) p.style.color = state.prof ? '#fff' : 'rgba(186,230,253,.55)';
    var n = r.querySelector('[data-role="note"]');
    if (n) { n.innerHTML = note; n.classList.remove('hg-fade'); void n.offsetWidth; n.classList.add('hg-fade'); }
    r.__st = state;
  }

  UI.libSample = function (sel) {
    var r = root(sel);
    var v = sel.value;
    if (!v || !SAMPLES[v]) return;
    var st = r.__st || {};
    lib(r, { q: SAMPLES[v][1], subject: SAMPLES[v][0], prof: st.prof || 'Mtra. Elena Torres' },
      '<b>Probar ejemplo de ' + SAMPLES[v][0] + '</b>: se cargaron ' + SAMPLES[v][1] + ' preguntas de muestra con su materia. Sirve para ver cómo funciona todo sin preparar nada.');
    sel.value = '';
  };

  UI.libClear = function (el) {
    var r = root(el);
    var st = r.__st || { subject: 'Sistemas Operativos', prof: 'Mtra. Elena Torres' };
    lib(r, { q: 0, subject: st.subject, prof: st.prof },
      '<b>Vaciar preguntas</b>: quedaron 0 preguntas, pero se conservan el nombre de tu materia y de tu profesor. Útil para armar otro examen del mismo curso.');
  };

  UI.libNew = function (el) {
    var r = root(el);
    lib(r, { q: 0, subject: '', prof: '' },
      '<b>Nuevo desde cero</b>: se limpiaron las preguntas y también el encabezado. Empiezas con todo en blanco.');
  };

  UI.libSave = function (el) {
    var r = root(el);
    var st = r.__st || { q: 0, subject: '', prof: '' };
    var list = r.querySelector('[data-role="saved"]');
    if (!st.q) {
      var n = r.querySelector('[data-role="note"]');
      n.innerHTML = '<b>Mis exámenes guardados</b>: este examen no tiene preguntas todavía. Agrega algunas o prueba un ejemplo y luego guárdalo.';
      return;
    }
    var name = (st.subject || 'Examen sin nombre') + ' · ' + st.q + ' preg.';
    list.insertAdjacentHTML('afterbegin',
      '<div class="hg-fade flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px]">' +
      '<span class="text-[#009CDE]">' + ic('file', 14) + '</span><span class="font-semibold text-slate-700 flex-1 truncate">' + name + '</span>' +
      '<span class="text-[10px] text-slate-400">Guardado ahora</span></div>');
    var note = r.querySelector('[data-role="note"]');
    note.innerHTML = '<b>Mis exámenes guardados</b>: este examen completo quedó en tu lista. Puedes guardar varios y abrir cada uno cuando lo necesites.';
  };

  UI.libReset = function (el) {
    var r = root(el);
    lib(r, { q: 18, subject: 'Sistemas Operativos', prof: 'Mtra. Elena Torres' }, 'Así empieza: un examen de 18 preguntas con su encabezado completo. Prueba los botones de abajo.');
  };

  /* ---------------------------------------------------------- Maquetas HTML */

  /* ===== 1 · Vista general ===== */
  function miniStep1() {
    return '<div class="space-y-1.5">' +
      '<div class="flex items-center gap-1.5 rounded-md border-2 border-dashed border-[#009CDE]/60 bg-[#F0F9FF] px-2 py-1.5 text-[10px] font-bold text-[#003B5C]">' + ic('upload', 13) + 'Sube tu archivo</div>' +
      '<div class="rounded-md bg-slate-100 h-2 w-full"></div><div class="rounded-md bg-slate-100 h-2 w-4/5"></div><div class="rounded-md bg-slate-100 h-2 w-3/5"></div></div>';
  }
  function miniStep2() {
    return '<div class="space-y-1.5">' +
      '<div class="flex items-center gap-1.5"><span class="text-[9px] text-slate-500 w-10">Tema 1</span><span class="h-2 rounded bg-[#009CDE]" style="width:70%"></span></div>' +
      '<div class="flex items-center gap-1.5"><span class="text-[9px] text-slate-500 w-10">Tema 2</span><span class="h-2 rounded bg-[#009CDE]" style="width:45%"></span></div>' +
      '<div class="flex items-center gap-1.5"><span class="text-[9px] text-slate-500 w-10">Tema 3</span><span class="h-2 rounded bg-[#009CDE]" style="width:85%"></span></div>' +
      '<div class="inline-flex items-center gap-1 rounded bg-[#003B5C] text-white text-[9px] font-bold px-1.5 py-0.5">' + ic('shuffle', 10) + '5 versiones</div></div>';
  }
  function miniStep3() {
    return '<div class="flex gap-2 items-start"><div class="hg-paper rounded-sm w-12 p-1 space-y-1 flex-none">' +
      '<div class="h-2 rounded-sm bg-[#003B5C]"></div><div class="h-1 bg-slate-200 rounded"></div><div class="h-1 bg-slate-200 rounded w-4/5"></div><div class="h-1 bg-slate-200 rounded w-3/5"></div><div class="h-1 bg-slate-200 rounded"></div></div>' +
      '<div class="space-y-1"><div class="inline-flex items-center gap-1 rounded bg-[#009CDE] text-white text-[9px] font-bold px-1.5 py-1">' + ic('download', 10) + 'Descargar</div>' +
      '<div class="text-[9px] text-slate-500">PDF o Word + clave</div></div></div>';
  }

  function flowArrow() {
    return '<div class="hidden sm:flex items-center justify-center flex-none w-9">' +
      '<svg width="36" height="24" viewBox="0 0 36 24" aria-hidden="true"><path class="hg-flow" d="M2 12h26" stroke="#009CDE" stroke-width="2.5" fill="none" stroke-linecap="round"/><path d="M26 6l8 6-8 6" stroke="#009CDE" stroke-width="2.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>' +
      '<circle class="hg-travel" cx="2" cy="12" r="3.2" fill="#003B5C"/></svg></div>';
  }

  function overviewCard(n, icon, title, sub, mini, cap, on) {
    return '<button type="button" data-step-card data-cap="' + cap + '" onclick="BUAP_HELP_UI.step(this,' + n + ')" class="hg-card hg-btn ' + (on ? 'hg-on ' : '') + 'relative text-left flex-1 min-w-0 rounded-xl border-2 border-slate-200 bg-white p-3 pt-4">' +
      pin(n, 'top:-11px;left:-8px') +
      '<div class="flex items-center gap-2 mb-2"><span class="grid place-items-center w-7 h-7 rounded-lg bg-[#003B5C] text-white">' + ic(icon, 15) + '</span>' +
      '<div class="min-w-0"><div class="text-[12px] font-extrabold text-[#003B5C] leading-tight">' + title + '</div><div class="text-[10px] text-slate-500">' + sub + '</div></div></div>' + mini + '</button>';
  }

  var overviewHtml = wrap('quick_overview',
    hint('Toca cada tarjeta para ver qué haces en ese paso.') +
    '<div class="rounded-2xl border border-slate-200 bg-[#F2F5F8] overflow-hidden">' +
    winBar('Generador de Exámenes · BUAP') +
    '<div class="p-4 relative">' +
    '<div class="flex flex-col sm:flex-row items-stretch gap-3 sm:gap-1">' +
    overviewCard(1, 'pencil', 'Tus preguntas', 'Sube, escribe o genera', miniStep1(),
      '<b>Paso 1.</b> Sube tu archivo de Word o Excel, escribe preguntas a mano o pídele al sistema que las cree desde tus apuntes.', true) +
    flowArrow() +
    overviewCard(2, 'layers', 'Versiones y mezcla', 'Cuántas y de qué tema', miniStep2(),
      '<b>Paso 2.</b> Decide cuántas preguntas entran por tema y cuántas versiones distintas necesitas. Cada versión mezcla el orden.') +
    flowArrow() +
    overviewCard(3, 'download', 'Diseño y descarga', 'Hoja lista para imprimir', miniStep3(),
      '<b>Paso 3.</b> Elige el estilo del encabezado, revisa la hoja en vivo y descarga todo en PDF o Word, con la clave de respuestas.') +
    '</div>' +
    '<div data-role="cap" class="mt-4 rounded-xl bg-[#003B5C] text-white text-[12px] px-4 py-3">' +
    '<b>Paso 1.</b> Sube tu archivo de Word o Excel, escribe preguntas a mano o pídele al sistema que las cree desde tus apuntes.</div>' +
    cursor('right:26%;top:96px') +
    '</div></div>' +
    legend([[1, 'Tus preguntas.', 'Aquí empieza todo.'], [2, 'Versiones.', 'Evitan que se copien.'], [3, 'Descarga.', 'Y listo para imprimir.']])
  );

  /* ===== 2 · Subir archivo y plantilla ===== */
  var uploadHtml = wrap('upload_and_templates',
    hint('Cambia los números y mira cómo la tabla de Word crece sola.') +
    '<div class="rounded-2xl border border-slate-200 bg-[#F2F5F8] overflow-hidden">' +
    winBar('Paso 1 · Tus preguntas') +
    '<div class="p-3 sm:p-4 space-y-3">' +

    /* barra de subida */
    '<div class="relative flex flex-col sm:flex-row gap-2 rounded-xl bg-white border border-slate-200 p-2.5">' +
    pin(1, 'top:-11px;left:-8px') +
    '<div class="flex-1 flex items-center gap-2 rounded-lg border-2 border-dashed border-[#009CDE]/60 bg-[#F0F9FF] px-3 py-2.5">' +
    '<span class="text-[#009CDE]">' + ic('upload', 20) + '</span><div><div class="text-[12px] font-bold text-[#003B5C]">Arrastra tu archivo aquí</div><div class="text-[10px] text-slate-500">Word (.docx) o Excel (.xlsx)</div></div></div>' +
    '<div class="flex gap-2 items-stretch">' +
    '<div class="flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 text-[11px] font-semibold text-slate-600">' + ic('download', 14) + 'Plantilla lista</div>' +
    '<div class="relative flex items-center gap-1.5 rounded-lg bg-[#003B5C] text-white px-3 py-2 text-[11px] font-bold">' + ic('table', 14) + 'Crear plantilla a mi medida' + cursor('right:-4px;top:16px') + '</div>' +
    '</div></div>' +

    /* modal */
    '<div class="relative rounded-xl bg-white border-2 border-[#003B5C]/70 overflow-hidden">' +
    '<div class="flex items-center justify-between bg-[#003B5C] text-white px-3 py-2"><span class="text-[12px] font-extrabold">Crear plantilla a mi medida</span><span class="text-[10px] text-sky-200">Elige y descarga</span></div>' +
    '<div class="grid md:grid-cols-5 gap-3 p-3">' +

    '<div class="relative md:col-span-2 space-y-2">' + pin(2, 'top:-8px;left:-8px') +
    '<div class="text-[10px] font-bold uppercase tracking-wide text-slate-500 pl-4">Cuántas preguntas quieres</div>' +
    counterRow('Opción múltiple', 'mc', 5, 'A) B) C) D)') +
    counterRow('Verdadero / Falso', 'tf', 3, 'Verdadero o Falso') +
    counterRow('Abiertas', 'open', 2, 'con incisos a) b) c)') +
    '<div class="flex rounded-lg overflow-hidden border border-slate-200 text-[11px] font-bold">' +
    '<button type="button" data-fmt="docx" onclick="BUAP_HELP_UI.fmt(this,\'docx\')" class="hg-btn flex-1 py-1.5" style="background:#003B5C;color:#fff">Word</button>' +
    '<button type="button" data-fmt="xlsx" onclick="BUAP_HELP_UI.fmt(this,\'xlsx\')" class="hg-btn flex-1 py-1.5" style="background:#fff;color:#475569">Excel</button></div>' +
    '<div class="flex items-center justify-center gap-1.5 rounded-lg bg-[#009CDE] text-white text-[11px] font-bold py-2">' + ic('download', 14) + 'Descargar <span data-role="ext">.docx</span></div>' +
    '</div>' +

    '<div class="relative md:col-span-3">' + pin(3, 'top:-8px;right:-6px') +
    '<div class="flex items-center justify-between mb-1.5"><span class="text-[10px] font-bold uppercase tracking-wide text-slate-500"><span data-role="fmtname">Tabla de Word</span> que recibirás</span><span data-role="total" class="text-[10px] font-bold text-[#003B5C]">10 filas</span></div>' +
    '<div class="rounded-lg border border-slate-300 overflow-hidden"><table class="w-full text-[10px] border-collapse"><thead><tr class="bg-[#E6F6FD] text-[#003B5C]"><th class="px-1.5 py-1 text-left w-6">#</th><th class="px-1.5 py-1 text-left">Tipo</th><th class="px-1.5 py-1 text-left">Pregunta</th><th class="px-1.5 py-1 text-left">Incisos</th></tr></thead>' +
    '<tbody data-role="rows"></tbody></table></div>' +
    '<button type="button" onclick="BUAP_HELP_UI.enter(this)" class="hg-btn mt-2 w-full flex items-center justify-center gap-1.5 rounded-lg border border-[#009CDE] text-[#003B5C] bg-[#F0F9FF] text-[11px] font-bold py-1.5">' + ic('split', 13) + '<span data-role="enterbtn">Probar: dar Enter dentro de una celda</span></button>' +
    '<div data-role="enterok" class="hg-hide hg-fade mt-1.5 flex items-start gap-1.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-[11px] px-2 py-1.5"><span class="mt-px">' + ic('check', 13) + '</span><span>La fila sigue en su lugar. Cada pregunta vive en su propia celda, así que un Enter no mueve nada.</span></div>' +
    '</div></div></div>' +
    '</div></div>' +
    legend([[1, 'Sube o crea.', 'Arrastra tu archivo o abre la plantilla a medida.'], [2, 'Elige cantidades.', 'Cuántas de cada tipo.'], [3, 'Tabla ordenada.', 'Los Enter no la desacomodan.']]) +
    '<img alt="" width="1" height="1" class="hg-hide" src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==" onload="BUAP_HELP_UI.refresh(this.closest(\'[data-hg]\'))">'
  );

  function counterRow(label, key, val, hintText) {
    return '<div class="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5">' +
      '<div class="flex-1 min-w-0"><div class="text-[11px] font-bold text-slate-800">' + label + '</div><div class="text-[9px] text-slate-400 truncate">' + hintText + '</div></div>' +
      '<button type="button" aria-label="Menos" onclick="BUAP_HELP_UI.count(this,\'' + key + '\',-1)" class="hg-btn w-6 h-6 grid place-items-center rounded-md border border-slate-300 text-slate-600 hover:bg-slate-50">' + ic('minus', 12) + '</button>' +
      '<span data-n="' + key + '" data-max="20" class="w-6 text-center text-[13px] font-extrabold text-[#003B5C]">' + val + '</span>' +
      '<button type="button" aria-label="Más" onclick="BUAP_HELP_UI.count(this,\'' + key + '\',1)" class="hg-btn w-6 h-6 grid place-items-center rounded-md bg-[#003B5C] text-white">' + ic('plus', 12) + '</button></div>';
  }

  /* ===== 3 · Generar desde un documento ===== */
  function docChip(kind, ext, label, on) {
    return '<button type="button" data-doc="' + kind + '" onclick="BUAP_HELP_UI.doc(this,\'' + kind + '\')" class="hg-card hg-btn ' + (on ? 'hg-on ' : '') + 'flex-1 flex flex-col items-center gap-1 rounded-lg border-2 border-slate-200 bg-white py-2">' +
      '<span class="text-[#003B5C]">' + ic('file', 22) + '</span><span class="text-[11px] font-extrabold text-[#003B5C]">' + ext + '</span><span class="text-[9px] text-slate-500">' + label + '</span></button>';
  }

  var studyHtml = wrap('study_doc_generator',
    hint('Elige un tipo de archivo, ajusta las cantidades y toca "Crear".') +
    '<div class="rounded-2xl border border-slate-200 bg-[#F2F5F8] overflow-hidden">' +
    winBar('Generar preguntas desde un tema o apunte') +
    '<div class="grid md:grid-cols-2 gap-3 p-3 sm:p-4">' +

    '<div class="space-y-3">' +
    '<div class="relative rounded-xl bg-white border border-slate-200 p-3">' + pin(1, 'top:-11px;left:-8px') +
    '<div class="text-[10px] font-bold uppercase tracking-wide text-slate-500 mb-2 pl-4">Tu documento</div>' +
    '<div class="flex gap-2">' + docChip('pdf', 'PDF', 'Libro o artículo', true) + docChip('docx', 'Word', 'Tus apuntes') + docChip('txt', 'TXT', 'Texto simple') + '</div>' +
    '<div class="mt-2 flex items-center gap-2 rounded-lg bg-[#F0F9FF] border border-[#009CDE]/40 px-2.5 py-1.5 text-[11px] text-[#003B5C]">' + ic('check', 13) + '<span data-role="docname" class="font-semibold truncate">Apuntes_Sistemas_Operativos.pdf</span></div>' +
    '<svg class="mx-auto mt-1.5" width="24" height="26" viewBox="0 0 24 26" aria-hidden="true"><path class="hg-flow" d="M12 2v16" stroke="#009CDE" stroke-width="2.5" fill="none" stroke-linecap="round"/><path d="M6 14l6 8 6-8" stroke="#009CDE" stroke-width="2.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>' +
    '</div>' +

    '<div class="relative rounded-xl bg-white border border-slate-200 p-3 space-y-1.5">' + pin(2, 'top:-11px;left:-8px') +
    '<div class="text-[10px] font-bold uppercase tracking-wide text-slate-500 pl-4">Cuántas preguntas quieres</div>' +
    counterRow('Opción múltiple', 'mc', 4, 'Cuatro opciones, una correcta') +
    counterRow('Verdadero / Falso', 'tf', 2, 'Con la respuesta marcada') +
    counterRow('Abiertas', 'open', 1, 'Con incisos y guía de respuesta') +
    '<button type="button" onclick="BUAP_HELP_UI.generate(this)" class="hg-btn relative w-full flex items-center justify-center gap-1.5 rounded-lg bg-[#003B5C] text-white text-[12px] font-bold py-2.5 mt-1">' + ic('spark', 15) + '<span data-role="gen-total">Crear 7 preguntas con sus respuestas</span>' + cursor('right:12px;top:18px') + '</button>' +
    '</div></div>' +

    '<div class="relative rounded-xl bg-white border-2 border-[#003B5C]/70 p-3 min-h-[260px]">' + pin(3, 'top:-11px;right:-8px') +
    '<div class="text-[10px] font-bold uppercase tracking-wide text-slate-500 mb-2">Tus preguntas ya redactadas</div>' +
    '<div data-role="empty" class="grid place-items-center h-52 text-center text-[11px] text-slate-400"><div><div class="mx-auto mb-1.5 text-slate-300 w-fit">' + ic('book', 30) + '</div>Aquí aparecerán las preguntas<br>con sus respuestas correctas.</div></div>' +
    '<div data-role="loading" class="hg-hide grid place-items-center h-52 text-center text-[11px] text-[#003B5C] font-semibold"><div><div class="mx-auto mb-2 w-fit text-[#009CDE] hg-spin">' + ic('refresh', 26) + '</div>Leyendo tu documento y redactando<br>las preguntas con sus respuestas...</div></div>' +
    '<div data-role="results" class="hg-hide space-y-2">' +
    '<div data-role="made" class="rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-[11px] font-semibold px-2.5 py-1.5"></div>' +
    '<div data-card="mc" class="rounded-lg border border-slate-200 p-2 text-[11px]"><div class="font-bold text-slate-800 mb-1">1. ¿Qué hace el planificador de un sistema operativo?</div>' +
    '<div class="space-y-0.5 text-slate-600"><div>A) Guarda los archivos en disco</div><div class="rounded bg-emerald-50 text-emerald-800 font-bold px-1 flex items-center justify-between"><span>B) Decide qué proceso usa la CPU</span>' + ic('check', 12) + '</div><div>C) Cambia el fondo de pantalla</div><div>D) Conecta la red</div></div></div>' +
    '<div data-card="tf" class="rounded-lg border border-slate-200 p-2 text-[11px] flex items-center gap-2"><div class="flex-1"><div class="font-bold text-slate-800">2. Un hilo comparte la memoria de su proceso.</div></div>' +
    '<span class="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 font-bold text-[10px] border border-emerald-200">Verdadero</span></div>' +
    '<div data-card="open" class="rounded-lg border border-slate-200 p-2 text-[11px]"><div class="font-bold text-slate-800 mb-1">3. Explica la memoria virtual.</div>' +
    '<div class="text-slate-600 space-y-0.5"><div>a) Define el concepto</div><div>b) Menciona una ventaja</div><div>c) Da un ejemplo cotidiano</div></div>' +
    '<div class="mt-1 rounded bg-sky-50 text-sky-900 px-1.5 py-1 text-[10px]"><b>Guía:</b> debe hablar de páginas, disco y más espacio que la RAM.</div></div>' +
    '</div></div></div></div>' +
    legend([[1, 'Pon tu documento.', 'PDF, Word o TXT.'], [2, 'Elige cantidades.', 'Sin configurar nada técnico.'], [3, 'Recibe todo listo.', 'Incisos y respuestas correctas.']]) +
    '<img alt="" width="1" height="1" class="hg-hide" src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==" onload="BUAP_HELP_UI.refresh(this.closest(\'[data-hg]\'))">'
  );

  /* ===== 4 · Editor de preguntas y ecuaciones ===== */
  function mathBtn(kind, label) {
    return '<button type="button" onclick="BUAP_HELP_UI.math(this,\'' + kind + '\')" class="hg-btn min-w-[40px] h-8 px-2 rounded-lg border border-slate-300 bg-white text-[13px] font-bold text-[#003B5C] hover:bg-[#E6F6FD] hover:border-[#009CDE]">' + label + '</button>';
  }

  var diagramSvg =
    '<svg viewBox="0 0 220 70" class="w-full h-16" aria-hidden="true">' +
    '<rect x="6" y="22" width="40" height="26" rx="4" fill="#E6F6FD" stroke="#009CDE" stroke-width="1.6"/><text x="26" y="39" font-size="10" text-anchor="middle" fill="#003B5C" font-weight="700">G1</text>' +
    '<rect x="90" y="22" width="40" height="26" rx="4" fill="#E6F6FD" stroke="#009CDE" stroke-width="1.6"/><text x="110" y="39" font-size="10" text-anchor="middle" fill="#003B5C" font-weight="700">G2</text>' +
    '<rect x="174" y="22" width="40" height="26" rx="4" fill="#E6F6FD" stroke="#009CDE" stroke-width="1.6"/><text x="194" y="39" font-size="10" text-anchor="middle" fill="#003B5C" font-weight="700">G3</text>' +
    '<path d="M46 35h44M130 35h44" stroke="#003B5C" stroke-width="1.6" fill="none"/><path d="M85 31l5 4-5 4M169 31l5 4-5 4" stroke="#003B5C" stroke-width="1.6" fill="none"/>' +
    '<path d="M0 35h6" stroke="#003B5C" stroke-width="1.6"/></svg>';

  var editorHtml = wrap('question_editor_and_math',
    hint('Toca los botones matemáticos, la imagen y el botón de incisos.') +
    '<div class="rounded-2xl border border-slate-200 bg-[#F2F5F8] overflow-hidden">' +
    '<div class="p-3 sm:p-4"><div class="rounded-xl bg-white border-2 border-[#003B5C]/70 overflow-hidden">' +
    '<div class="flex items-center justify-between bg-[#003B5C] text-white px-3 py-2"><span class="text-[12px] font-extrabold">Escribir una pregunta</span><span class="text-[10px] text-sky-200">Tipo: Abierta</span></div>' +
    '<div class="p-3 space-y-3">' +
    '<div><div class="text-[10px] font-bold uppercase tracking-wide text-slate-500 mb-1">Enunciado</div>' +
    '<div class="rounded-lg border border-slate-300 px-2.5 py-2 text-[12px] text-slate-700">Para el sistema de la figura, resuelve lo que se pide.</div></div>' +

    /* 1 ecuaciones */
    '<div class="relative rounded-xl border border-slate-200 p-2.5 bg-slate-50">' + pin(1, 'top:-11px;left:-8px') +
    '<div class="flex flex-wrap items-center gap-1.5 pl-4">' +
    '<span class="text-[10px] font-bold uppercase tracking-wide text-slate-500 mr-1">Ecuación</span>' +
    mathBtn('frac', 'a/b') + mathBtn('pow', 'x<sup>2</sup>') + mathBtn('sqrt', '&radic;x') + mathBtn('integral', '&int;') + mathBtn('pi', '&pi;') +
    '<button type="button" onclick="BUAP_HELP_UI.mathReset(this)" class="hg-btn ml-auto text-[10px] font-semibold text-slate-500 underline">Borrar</button></div>' +
    '<div class="grid sm:grid-cols-2 gap-2 mt-2">' +
    '<div><div class="text-[9px] text-slate-400 mb-0.5">Lo que se guarda</div><div data-role="raw" class="rounded-md bg-slate-100 font-mono text-[10px] text-slate-500 px-2 py-1.5 min-h-[34px] break-all"></div></div>' +
    '<div><div class="text-[9px] text-slate-400 mb-0.5">Cómo se ve en la hoja</div><div data-role="prev" data-empty="1" class="rounded-md bg-white border border-[#009CDE]/40 text-[14px] text-slate-800 px-2 py-1.5 min-h-[34px]"><span class="text-[11px] text-slate-400">Toca un botón de arriba y mira cómo queda</span></div></div>' +
    '</div>' + cursor('left:150px;top:12px') + '</div>' +

    /* 2 imagen */
    '<div class="relative rounded-xl border border-slate-200 p-2.5 bg-slate-50">' + pin(2, 'top:-11px;left:-8px') +
    '<div class="text-[10px] font-bold uppercase tracking-wide text-slate-500 mb-1.5 pl-4">Diagrama o gráfica</div>' +
    '<div data-role="img-empty" class="rounded-lg border-2 border-dashed border-[#009CDE]/60 bg-[#F0F9FF] px-3 py-3 flex items-center gap-2.5">' +
    '<span class="text-[#009CDE]">' + ic('image', 24) + '</span><div class="flex-1 text-[11px] text-slate-600">Sube una imagen PNG o JPG</div>' +
    '<button type="button" onclick="BUAP_HELP_UI.image(this)" class="hg-btn text-[11px] font-bold rounded-lg bg-[#003B5C] text-white px-3 py-1.5">Subir imagen</button></div>' +
    '<div data-role="img-full" class="hg-hide hg-fade rounded-lg border border-slate-300 bg-white p-2">' + diagramSvg +
    '<div class="flex items-center justify-between mt-1"><span class="text-[10px] text-slate-500">Figura 1. Diagrama de bloques</span><button type="button" onclick="BUAP_HELP_UI.image(this)" class="hg-btn text-[10px] font-semibold text-rose-600 underline">Quitar</button></div></div></div>' +

    /* 3 incisos */
    '<div class="relative rounded-xl border border-slate-200 p-2.5 bg-slate-50">' + pin(3, 'top:-11px;left:-8px') +
    '<div class="flex items-center justify-between mb-1.5 pl-4"><span class="text-[10px] font-bold uppercase tracking-wide text-slate-500">Incisos</span>' +
    '<button type="button" onclick="BUAP_HELP_UI.split(this)" class="hg-btn flex items-center gap-1 text-[11px] font-bold rounded-lg bg-[#009CDE] text-white px-2.5 py-1">' + ic('split', 13) + '<span data-role="splitbtn">Separar incisos a), b), c)</span></button></div>' +
    '<div data-role="inc-one" class="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-[11px] text-slate-700">a) Reduce el diagrama b) Obtén la función de transferencia c) Redibújalo</div>' +
    '<div data-role="inc-many" class="hg-hide hg-fade space-y-1">' +
    incRow('a)', 'Reduce el diagrama') + incRow('b)', 'Obtén la función de transferencia') + incRow('c)', 'Redibújalo') + '</div></div>' +
    '</div></div></div></div>' +
    legend([[1, 'Ecuaciones.', 'Botones, sin código.'], [2, 'Imagen.', 'Diagrama o gráfica.'], [3, 'Incisos.', 'Un renglón cada uno.']])
  );

  function incRow(l, t) {
    return '<div class="flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-[11px] text-slate-700"><span class="grid place-items-center w-6 h-5 rounded bg-[#E6F6FD] text-[#003B5C] font-extrabold text-[10px]">' + l + '</span>' + t + '</div>';
  }

  /* ===== 5 · Versiones y mezcla ===== */
  function topicRow(label, key, val, max) {
    return '<div class="flex items-center gap-2">' +
      '<div class="w-20 text-[11px] font-bold text-slate-700 truncate">' + label + '</div>' +
      '<div class="flex-1 h-2.5 rounded-full bg-slate-200 overflow-hidden"><div data-bar="' + key + '" class="h-full rounded-full bg-[#009CDE]" style="width:' + Math.round(val / max * 100) + '%"></div></div>' +
      '<button type="button" aria-label="Menos" onclick="BUAP_HELP_UI.count(this,\'' + key + '\',-1)" class="hg-btn w-5 h-5 grid place-items-center rounded border border-slate-300 text-slate-600">' + ic('minus', 11) + '</button>' +
      '<span class="w-9 text-center text-[11px] font-extrabold text-[#003B5C]"><span data-n="' + key + '" data-max="' + max + '">' + val + '</span><span class="text-slate-400 font-semibold">/' + max + '</span></span>' +
      '<button type="button" aria-label="Más" onclick="BUAP_HELP_UI.count(this,\'' + key + '\',1)" class="hg-btn w-5 h-5 grid place-items-center rounded bg-[#003B5C] text-white">' + ic('plus', 11) + '</button></div>';
  }

  function sheetPaper(tag, name, items) {
    var body = '';
    items.forEach(function (it, i) {
      body += '<div class="mb-1.5"><div class="font-bold text-slate-800">' + (i + 1) + '. ' + it[0] + '</div>';
      it[1].forEach(function (o, k) {
        body += '<div class="pl-3 text-slate-600">' + 'ABC'.charAt(k) + ') ' + o + '</div>';
      });
      body += '</div>';
    });
    return '<div data-sheet="' + tag + '" class="hg-paper rounded-md p-2.5 text-[10px] flex-1 min-w-0">' +
      '<div class="flex items-center justify-between border-b border-slate-300 pb-1 mb-2"><span class="font-extrabold text-[#003B5C]">' + name + '</span><span class="text-slate-400">Grupo 3A</span></div>' + body + '</div>';
  }

  var versionsHtml = wrap('versions_and_shuffle',
    hint('Mueve el control de versiones y compara las dos hojas.') +
    '<div class="rounded-2xl border border-slate-200 bg-[#F2F5F8] overflow-hidden">' +
    winBar('Paso 2 · Versiones y mezcla') +
    '<div class="p-3 sm:p-4 space-y-3">' +
    '<div class="grid md:grid-cols-2 gap-3">' +

    '<div class="relative rounded-xl bg-white border border-slate-200 p-3 space-y-2">' + pin(1, 'top:-11px;left:-8px') +
    '<div class="flex items-center justify-between pl-4"><span class="text-[10px] font-bold uppercase tracking-wide text-slate-500">Preguntas por tema</span><span class="text-[10px] font-bold text-[#003B5C]"><span data-role="tot">10</span> en total</span></div>' +
    topicRow('Procesos', 't1', 4, 8) + topicRow('Memoria', 't2', 3, 6) + topicRow('Archivos', 't3', 3, 5) +
    '<div data-role="perexam" class="text-[10px] text-slate-400">10 preguntas en cada examen</div></div>' +

    '<div class="relative rounded-xl bg-[#003B5C] text-white p-3">' + pin(2, 'top:-11px;right:-8px') +
    '<div class="text-[10px] font-bold uppercase tracking-wide text-sky-200">¿Cuántas versiones necesitas?</div>' +
    '<div class="flex items-baseline gap-1.5 mt-0.5"><span data-role="vn" class="text-4xl font-black leading-none">3</span><span data-role="vlabel" class="text-[12px] text-sky-200">versiones</span><span class="ml-auto text-[10px] text-sky-200">de 1 a 30</span></div>' +
    '<input type="range" min="1" max="30" value="3" class="hg-range mt-2" aria-label="Cantidad de versiones" oninput="BUAP_HELP_UI.versions(this)">' +
    '<div data-role="chips" class="flex flex-wrap gap-1.5 mt-2">' +
    '<span class="px-2 py-0.5 rounded-md bg-[#E6F6FD] border border-[#009CDE]/40 text-[#003B5C] text-[10px] font-bold">Caso #001</span>' +
    '<span class="px-2 py-0.5 rounded-md bg-[#E6F6FD] border border-[#009CDE]/40 text-[#003B5C] text-[10px] font-bold">Caso #002</span>' +
    '<span class="px-2 py-0.5 rounded-md bg-[#E6F6FD] border border-[#009CDE]/40 text-[#003B5C] text-[10px] font-bold">Caso #003</span></div></div>' +
    '</div>' +

    '<div class="relative rounded-xl bg-white border border-slate-200 p-3">' + pin(3, 'top:-11px;left:-8px') +
    '<div class="flex items-center justify-between mb-2 pl-4"><span class="text-[10px] font-bold uppercase tracking-wide text-slate-500">Así cambian las hojas</span>' +
    '<div class="flex rounded-lg overflow-hidden border border-slate-200 text-[10px] font-bold">' +
    '<button type="button" data-sheet-tab="both" onclick="BUAP_HELP_UI.sheet(this,\'both\')" class="hg-btn px-2 py-1" style="background:#003B5C;color:#fff">Comparar</button>' +
    '<button type="button" data-sheet-tab="a" onclick="BUAP_HELP_UI.sheet(this,\'a\')" class="hg-btn px-2 py-1" style="background:#fff;color:#475569">#001</button>' +
    '<button type="button" data-sheet-tab="b" onclick="BUAP_HELP_UI.sheet(this,\'b\')" class="hg-btn px-2 py-1" style="background:#fff;color:#475569">#002</button></div></div>' +
    '<div class="flex flex-col sm:flex-row gap-2">' +
    sheetPaper('a', 'Caso #001', [
      ['¿Qué es un proceso?', ['Un programa en ejecución', 'Un archivo en disco', 'Un tipo de memoria']],
      ['El planificador decide...', ['Qué proceso usa la CPU', 'Cuánta RAM comprar', 'El nombre de usuario']],
      ['V/F: un hilo comparte memoria con su proceso.', ['Verdadero', 'Falso']]
    ]) +
    sheetPaper('b', 'Caso #002', [
      ['V/F: un hilo comparte memoria con su proceso.', ['Verdadero', 'Falso']],
      ['¿Qué es un proceso?', ['Un archivo en disco', 'Un tipo de memoria', 'Un programa en ejecución']],
      ['El planificador decide...', ['El nombre de usuario', 'Qué proceso usa la CPU', 'Cuánta RAM comprar']]
    ]) +
    '</div>' +
    '<div class="mt-2.5 rounded-lg border-2 border-[#003B5C] overflow-hidden text-[10px]">' +
    '<div class="flex items-center gap-1.5 bg-[#003B5C] text-white font-bold px-2.5 py-1.5">' + ic('key', 13) + 'Hoja Maestra (solo para ti): la respuesta correcta de cada versión</div>' +
    '<table class="w-full border-collapse"><thead><tr class="bg-[#E6F6FD] text-[#003B5C]"><th class="px-2 py-1 text-left">Versión</th><th class="px-2 py-1">Pregunta 1</th><th class="px-2 py-1">Pregunta 2</th><th class="px-2 py-1">Pregunta 3</th></tr></thead>' +
    '<tbody><tr class="border-t border-slate-200"><td class="px-2 py-1 font-bold">Caso #001</td><td class="px-2 py-1 text-center">A</td><td class="px-2 py-1 text-center">A</td><td class="px-2 py-1 text-center">Verdadero</td></tr>' +
    '<tr class="border-t border-slate-200"><td class="px-2 py-1 font-bold">Caso #002</td><td class="px-2 py-1 text-center">Verdadero</td><td class="px-2 py-1 text-center">C</td><td class="px-2 py-1 text-center">B</td></tr></tbody></table></div>' +
    '</div>' +
    '</div></div>' +
    legend([[1, 'Por tema.', 'Tú decides cuántas entran.'], [2, 'Versiones.', 'De 1 a 30 para tu grupo.'], [3, 'Hoja Maestra.', 'Guarda la clave de cada una.']])
  );

  /* ===== 6 · Diseño y descarga ===== */
  function styleCard(mode, title, sub, icon, on) {
    return '<button type="button" data-style="' + mode + '" onclick="BUAP_HELP_UI.style(this,\'' + mode + '\')" class="hg-card hg-btn ' + (on ? 'hg-on ' : '') + 'flex items-center gap-2 text-left rounded-lg border-2 border-slate-200 bg-white px-2.5 py-2">' +
      '<span class="grid place-items-center w-7 h-7 rounded-md bg-[#003B5C] text-white flex-none">' + ic(icon, 15) + '</span>' +
      '<span class="min-w-0"><span class="block text-[11px] font-extrabold text-slate-900">' + title + '</span><span class="block text-[9px] text-slate-500">' + sub + '</span></span></button>';
  }

  var shieldSvg =
    '<svg width="30" height="34" viewBox="0 0 30 34" aria-hidden="true"><path d="M15 2l12 4v10c0 8-5 13-12 16C8 29 3 24 3 16V6z" fill="#003B5C"/><path d="M15 9v14M9 14h12" stroke="#fff" stroke-width="2" stroke-linecap="round"/></svg>';

  var designHtml = wrap('design_and_export',
    hint('Cambia el estilo de la hoja y mira el encabezado al instante.') +
    '<div class="rounded-2xl border border-slate-200 bg-[#F2F5F8] overflow-hidden">' +
    winBar('Paso 3 · Diseño y descarga') +
    '<div class="grid md:grid-cols-12 gap-3 p-3 sm:p-4">' +

    '<div class="md:col-span-5 space-y-3">' +
    '<div class="relative rounded-xl bg-white border border-slate-200 p-3 space-y-1.5">' + pin(1, 'top:-11px;left:-8px') +
    '<div class="text-[10px] font-bold uppercase tracking-wide text-slate-500 pl-4">Estilo de la hoja</div>' +
    styleCard('buap', 'Oficial BUAP', 'Escudo y datos de la facultad', 'book', true) +
    styleCard('logo', 'Tu propio logotipo', 'Sube el de tu escuela', 'image', false) +
    styleCard('ink', 'Ahorro de tinta', 'Solo texto, sin colores', 'pencil', false) + cursor('right:24px;top:62px') + '</div>' +

    '<div class="relative rounded-xl bg-[#003B5C] text-white p-3">' + pin(3, 'top:-11px;left:-8px') +
    '<div class="flex items-center gap-2 pl-4"><span class="text-sky-200">' + ic('zip', 20) + '</span><div><div class="text-[12px] font-extrabold">Examenes_BUAP.zip</div><div data-role="zipcount" class="text-[10px] text-sky-200">3 exámenes + 1 clave maestra</div></div></div>' +
    '<div class="mt-2 rounded-lg bg-white/10 px-2.5 py-2 text-[10px] space-y-1">' +
    '<div class="flex items-center gap-1.5">' + ic('file', 12) + 'Examen_Caso_001<span data-role="ext">.pdf</span></div>' +
    '<div class="flex items-center gap-1.5">' + ic('file', 12) + 'Examen_Caso_002<span data-role="ext">.pdf</span></div>' +
    '<div class="flex items-center gap-1.5">' + ic('file', 12) + 'Examen_Caso_003<span data-role="ext">.pdf</span></div>' +
    '<div class="flex items-center gap-1.5 font-bold text-[#7DD3FC]">' + ic('key', 12) + '00_Clave_Maestra_Respuestas<span data-role="ext">.pdf</span></div></div>' +
    '<div class="flex rounded-lg overflow-hidden border border-white/30 text-[11px] font-bold mt-2">' +
    '<button type="button" data-exp="pdf" onclick="BUAP_HELP_UI.export(this,\'pdf\')" class="hg-btn flex-1 py-1.5" style="background:#fff;color:#003B5C">PDF</button>' +
    '<button type="button" data-exp="docx" onclick="BUAP_HELP_UI.export(this,\'docx\')" class="hg-btn flex-1 py-1.5" style="background:#003B5C;color:#fff">Word</button></div>' +
    '<div class="flex items-center justify-center gap-1.5 rounded-lg bg-[#009CDE] text-white text-[12px] font-bold py-2 mt-2">' + ic('download', 15) + 'Descargar mis exámenes</div></div>' +
    '</div>' +

    '<div class="relative md:col-span-7 rounded-xl bg-white border-2 border-[#003B5C]/70 p-3">' + pin(2, 'top:-11px;right:-8px') +
    '<div class="flex items-center justify-between mb-2"><span class="text-[10px] font-bold uppercase tracking-wide text-slate-500">Vista en vivo · <span data-role="stylename" class="text-[#003B5C]">Oficial BUAP</span></span><span class="text-[9px] text-slate-400">Tamaño carta</span></div>' +
    '<div class="hg-paper rounded-md p-3 min-h-[250px]">' +

    '<div data-head="buap" class="flex items-center gap-2.5 border-b-2 border-[#003B5C] pb-2">' + shieldSvg +
    '<div class="flex-1"><div class="text-[9px] font-bold text-[#003B5C] tracking-wide">BENEMÉRITA UNIVERSIDAD AUTÓNOMA DE PUEBLA</div><div class="text-[10px] text-slate-600">Facultad de Ciencias de la Computación</div></div>' +
    '<span class="text-[9px] font-extrabold bg-[#003B5C] text-white rounded px-1.5 py-0.5">Caso #001</span></div>' +

    '<div data-head="logo" class="hg-hide flex items-center gap-2.5 border-b border-slate-400 pb-2">' +
    '<div class="grid place-items-center w-[34px] h-[34px] rounded border-2 border-dashed border-[#009CDE] text-[#009CDE]">' + ic('image', 16) + '</div>' +
    '<div class="flex-1"><div class="text-[9px] font-bold text-slate-800">TU ESCUELA O INSTITUTO</div><div class="text-[10px] text-slate-600">Materia y nombre del profesor</div></div>' +
    '<span class="text-[9px] font-bold border border-slate-500 rounded px-1.5 py-0.5">Caso #001</span></div>' +

    '<div data-head="ink" class="hg-hide flex items-center gap-2.5 border-b border-slate-300 pb-2">' +
    '<div class="flex-1"><div class="text-[10px] font-bold text-slate-900">Sistemas Operativos · Examen parcial</div><div class="text-[9px] text-slate-500">Nombre: ____________________   Fecha: __________</div></div>' +
    '<span class="text-[9px] font-bold text-slate-700">Caso #001</span></div>' +

    '<div class="grid grid-cols-3 gap-2 mt-2 text-[9px] text-slate-500"><div class="border-b border-slate-300 pb-0.5">Nombre del alumno</div><div class="border-b border-slate-300 pb-0.5">Matrícula</div><div class="border-b border-slate-300 pb-0.5">Calificación</div></div>' +
    '<div class="mt-3 space-y-2 text-[10px]">' +
    '<div><div class="font-bold text-slate-800">1. ¿Qué es un proceso?</div><div class="pl-3 text-slate-600">A) Un programa en ejecución</div><div class="pl-3 text-slate-600">B) Un archivo en disco</div><div class="pl-3 text-slate-600">C) Un tipo de memoria</div></div>' +
    '<div><div class="font-bold text-slate-800">2. El planificador decide...</div><div class="mt-1 h-1.5 rounded bg-slate-100 w-4/5"></div><div class="mt-1 h-1.5 rounded bg-slate-100 w-3/5"></div></div></div>' +
    '</div></div>' +
    '</div></div>' +
    legend([[1, 'Elige el estilo.', 'Oficial, con tu logo o ahorro.'], [2, 'Hoja en vivo.', 'Ves cada cambio al momento.'], [3, 'Descarga el .zip.', 'Con la clave maestra incluida.']])
  );

  /* ===== 7 · Panel lateral y biblioteca ===== */
  function railBtn(icon, label, onclick, style) {
    return '<button type="button" onclick="' + onclick + '" class="hg-btn flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-[11px] font-bold text-left ' + style + '">' + ic(icon, 14) + label + '</button>';
  }

  var libraryHtml = wrap('saved_library_and_rail',
    hint('Prueba cada botón del panel y lee abajo qué le pasa a tu examen.') +
    '<div class="rounded-2xl border border-slate-200 bg-[#F2F5F8] overflow-hidden">' +
    '<div class="grid md:grid-cols-12 gap-3 p-3 sm:p-4">' +

    '<div class="relative md:col-span-5 rounded-xl bg-[#003B5C] text-white p-3 space-y-2.5">' + pin(1, 'top:-11px;left:-8px') +
    '<div class="pl-4 flex items-center justify-between"><span class="text-[11px] font-bold text-sky-300">Tu examen actual</span>' +
    '<button type="button" onclick="BUAP_HELP_UI.libReset(this)" class="hg-btn text-[10px] text-sky-200 underline">Reiniciar maqueta</button></div>' +
    '<div class="rounded-lg bg-white/10 p-2.5 space-y-1.5">' +
    '<div class="flex items-baseline justify-between"><span class="text-[10px] text-sky-200">Preguntas</span><span data-role="q-count" class="text-2xl font-black leading-none">18</span></div>' +
    '<div class="flex items-center justify-between text-[11px]"><span class="text-sky-200">Materia</span><span data-role="q-subject" class="font-bold">Sistemas Operativos</span></div>' +
    '<div class="flex items-center justify-between text-[11px]"><span class="text-sky-200">Profesor</span><span data-role="q-prof" class="font-bold">Mtra. Elena Torres</span></div></div>' +

    '<div class="relative">' + pin(2, 'top:-6px;left:-14px;width:20px;height:20px;line-height:16px;font-size:11px') +
    '<label class="block text-[10px] text-sky-200/80 font-medium mb-1 pl-3">Probar ejemplo de...</label>' +
    '<select aria-label="Probar ejemplo de" onchange="BUAP_HELP_UI.libSample(this)" class="w-full rounded-lg bg-white text-slate-800 text-[11px] font-semibold px-2 py-1.5 border-0 cursor-pointer">' +
    '<option value="">Elige una materia...</option><option value="computacion">Computación</option><option value="matematicas">Matemáticas</option><option value="quimica">Química</option><option value="fisica">Física</option><option value="espanol">Español</option></select></div>' +

    '<div class="grid grid-cols-2 gap-2">' +
    '<div class="relative">' + pin(3, 'top:-8px;left:-8px;width:20px;height:20px;line-height:16px;font-size:11px') +
    railBtn('eraser', 'Vaciar preguntas', 'BUAP_HELP_UI.libClear(this)', 'w-full bg-white/10 hover:bg-white/20 text-white border border-white/30') + '</div>' +
    '<div class="relative">' + pin(4, 'top:-8px;left:-8px;width:20px;height:20px;line-height:16px;font-size:11px') +
    railBtn('trash', 'Nuevo desde cero', 'BUAP_HELP_UI.libNew(this)', 'w-full bg-white/10 hover:bg-white/20 text-white border border-white/30') + '</div></div>' +
    '<div class="relative">' + pin(5, 'top:-8px;left:-8px;width:20px;height:20px;line-height:16px;font-size:11px') +
    railBtn('folder', 'Mis exámenes guardados', 'BUAP_HELP_UI.libSave(this)', 'w-full bg-[#009CDE] hover:bg-[#0A8CC4] text-white justify-center') + '</div>' +
    cursor('right:18px;top:196px') +
    '</div>' +

    '<div class="md:col-span-7 space-y-3">' +
    '<div data-role="note" class="rounded-xl border-2 border-[#009CDE] bg-white px-3 py-2.5 text-[12px] text-slate-700 min-h-[64px]">Así empieza: un examen de 18 preguntas con su encabezado completo. Prueba los botones del panel azul.</div>' +
    '<div class="rounded-xl bg-white border border-slate-200 p-3">' +
    '<div class="flex items-center justify-between mb-2"><span class="text-[10px] font-bold uppercase tracking-wide text-slate-500">Mis exámenes guardados</span>' +
    '<span class="text-[9px] font-bold rounded bg-slate-100 text-slate-500 px-1.5 py-0.5">En esta página · respaldo .json</span></div>' +
    '<div data-role="saved" class="space-y-1.5">' +
    '<div class="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px]"><span class="text-[#009CDE]">' + ic('file', 14) + '</span><span class="font-semibold text-slate-700 flex-1 truncate">Álgebra · Parcial 1 · 15 preg.</span><span class="text-[10px] text-slate-400">Hace 2 días</span></div>' +
    '<div class="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px]"><span class="text-[#009CDE]">' + ic('file', 14) + '</span><span class="font-semibold text-slate-700 flex-1 truncate">Química · Final · 22 preg.</span><span class="text-[10px] text-slate-400">Hace 1 semana</span></div>' +
    '</div>' +
    '<div class="mt-2 flex items-center gap-1.5 text-[10px] text-slate-500">' + ic('save', 13) + 'Toca "Mis exámenes guardados" en el panel para guardar el examen que ves.</div></div>' +

    '<div class="rounded-xl bg-white border border-slate-200 overflow-hidden text-[10px]">' +
    '<table class="w-full border-collapse"><thead><tr class="bg-[#E6F6FD] text-[#003B5C] text-left"><th class="px-2 py-1.5">Botón</th><th class="px-2 py-1.5">Preguntas</th><th class="px-2 py-1.5">Encabezado</th></tr></thead><tbody>' +
    '<tr class="border-t border-slate-200"><td class="px-2 py-1 font-bold">Probar ejemplo de...</td><td class="px-2 py-1">Carga las de muestra</td><td class="px-2 py-1">Pone la materia del ejemplo</td></tr>' +
    '<tr class="border-t border-slate-200"><td class="px-2 py-1 font-bold">Vaciar preguntas</td><td class="px-2 py-1">Quedan en 0</td><td class="px-2 py-1">Se conserva</td></tr>' +
    '<tr class="border-t border-slate-200"><td class="px-2 py-1 font-bold">Nuevo desde cero</td><td class="px-2 py-1">Quedan en 0</td><td class="px-2 py-1">Se borra también</td></tr>' +
    '<tr class="border-t border-slate-200"><td class="px-2 py-1 font-bold">Mis exámenes guardados</td><td class="px-2 py-1" colspan="2">Guarda varios exámenes completos para abrirlos después</td></tr>' +
    '</tbody></table></div>' +
    '</div></div></div>' +
    legend([[1, 'Tu examen actual.', 'Lo que ves ahora.'], [2, 'Ejemplos.', 'Para probar sin preparar nada.'], [3, 'Vaciar o empezar de cero.', 'Conservan o borran el encabezado.']]) +
    '<img alt="" width="1" height="1" class="hg-hide" src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==" onload="var r=this.closest(\'[data-hg]\');if(r&&!r.__st){r.__st={q:18,subject:\'Sistemas Operativos\',prof:\'Mtra. Elena Torres\'};}">'
  );

  /* ------------------------------------------------------------ Catálogo */
  window.BUAP_HELP_GUIDES = {
    quick_overview: {
      id: 'quick_overview',
      category: 'Empieza aquí',
      title: '¿Cómo funciona el Generador de Exámenes? (Vista general en 3 pasos)',
      subtitle: 'En tres pasos tienes tus exámenes listos para imprimir.',
      mockupHtml: overviewHtml,
      steps: [
        { num: 1, title: 'Tus preguntas', desc: 'Sube tu archivo de Word o Excel, escribe las preguntas tú mismo o deja que el sistema las cree desde tus apuntes.', targetSelector: '#stepNav1, #stepNavRail' },
        { num: 2, title: 'Versiones y mezcla', desc: 'Elige cuántas preguntas entran por tema y cuántas versiones distintas quieres. Cada una cambia el orden para que no se copien.', targetSelector: '#stepNav2, #stepNavRail' },
        { num: 3, title: 'Diseño y descarga', desc: 'Escoge el encabezado, revisa la hoja en vivo y descarga todo junto con la clave de respuestas.', targetSelector: '#stepNav3, #stepNavRail' }
      ],
      tip: 'No tienes que hacerlo todo de una vez. Puedes guardar tu examen y regresar mañana justo donde lo dejaste.'
    },

    upload_and_templates: {
      id: 'upload_and_templates',
      category: 'Paso 1 · Tus preguntas',
      title: 'Subir mi archivo o crear una plantilla de Word/Excel a mi medida',
      subtitle: 'Descarga un archivo con el número exacto de preguntas que necesitas.',
      mockupHtml: uploadHtml,
      steps: [
        { num: 1, title: 'Sube tu archivo o abre la plantilla', desc: 'Arrastra tu Word o Excel a la zona punteada. Si todavía no tienes uno, toca "Crear plantilla a mi medida".', targetSelector: '#uploadDropzone, #uploadBar' },
        { num: 2, title: 'Elige cuántas preguntas de cada tipo', desc: 'Usa los botones + y − para decidir cuántas serán de opción múltiple, de verdadero o falso y abiertas.', targetSelector: '#btnCustomTemplate, #uploadBar' },
        { num: 3, title: 'Llena la tabla sin miedo', desc: 'En Word cada pregunta va en su propia celda. Puedes dar Enter dentro de ella y el archivo no se desacomoda.', targetSelector: '#templateDownloads, #btnCustomTemplate, #uploadBar' }
      ],
      tip: 'Descarga la plantilla, llénala con calma en tu computadora y súbela al terminar. Si te equivocas en algo, lo corriges después en la pantalla de revisión.'
    },

    study_doc_generator: {
      id: 'study_doc_generator',
      category: 'Paso 1 · Tus preguntas',
      title: 'Generar preguntas y respuestas automáticamente desde un PDF, Word o TXT',
      subtitle: 'Pasa tus apuntes y recibe preguntas ya redactadas, con su respuesta correcta.',
      mockupHtml: studyHtml,
      steps: [
        { num: 1, title: 'Pon tu documento', desc: 'Puede ser un PDF, un Word o un texto simple: tus apuntes, un capítulo o una lectura.', targetSelector: '#btnOpenStudyGenerator' },
        { num: 2, title: 'Dile cuántas quieres', desc: 'Escoge cuántas preguntas de opción múltiple, verdadero o falso y abiertas necesitas. No hay nada técnico que configurar.', targetSelector: '#btnOpenStudyGenerator' },
        { num: 3, title: 'Revisa lo que te entrega', desc: 'Cada pregunta llega con sus incisos y la respuesta correcta marcada. Las abiertas traen incisos a), b), c) y una guía para calificar.', targetSelector: '#btnOpenStudyGenerator, #questionList' }
      ],
      tip: 'Mientras más claro y ordenado esté tu documento, mejores salen las preguntas. Revísalas siempre antes de imprimir: tú tienes la última palabra.'
    },

    question_editor_and_math: {
      id: 'question_editor_and_math',
      category: 'Paso 1 · Tus preguntas',
      title: 'Escribir preguntas, usar el editor de ecuaciones, imágenes e incisos a), b), c)',
      subtitle: 'Agrega fórmulas, diagramas y partes a tus preguntas abiertas.',
      mockupHtml: editorHtml,
      steps: [
        { num: 1, title: 'Escribe tus ecuaciones con botones', desc: 'Toca a/b para una fracción, x² para una potencia, √x para una raíz, ∫ para una integral o π. Abajo ves cómo quedará en la hoja.', targetSelector: '#btnAddQuestion, #questionBankToolbar' },
        { num: 2, title: 'Agrega un diagrama o gráfica', desc: 'Sube una imagen PNG o JPG y aparecerá debajo del enunciado, con su pie de figura.', targetSelector: '#btnAddQuestion, #questionBankToolbar' },
        { num: 3, title: 'Separa los incisos', desc: 'Escribe a), b), c) seguidos y toca "Separar incisos". Cada uno queda en su propio renglón.', targetSelector: '#btnAddQuestion, #questionList' }
      ],
      tip: 'Abre el editor con "Agregar pregunta". Ahí están los botones de ecuaciones, la imagen y los incisos.'
    },

    versions_and_shuffle: {
      id: 'versions_and_shuffle',
      category: 'Paso 2 · Versiones y mezcla',
      title: 'Elegir cuántas preguntas entran por tema y crear versiones anti-copia',
      subtitle: 'Cada alumno recibe una hoja distinta, y tú conservas todas las respuestas.',
      mockupHtml: versionsHtml,
      steps: [
        { num: 1, title: 'Decide cuántas preguntas por tema', desc: 'Cada barra es un tema. Sube o baja el número para que el examen tenga el peso que quieres en cada uno.', targetSelector: '#topicSelectionPanel' },
        { num: 2, title: 'Elige cuántas versiones', desc: 'De 1 a 30 versiones (Caso #001, Caso #002...). Con 30 cubres de sobra cualquier grupo.', targetSelector: '#versionsPanel' },
        { num: 3, title: 'Compara y confía en la Hoja Maestra', desc: 'Cambian el orden de las preguntas y de los incisos. La Hoja Maestra guarda la respuesta correcta de cada versión.', targetSelector: '#livePreviewStep2, #versionsPanel' }
      ],
      tip: 'Para un grupo de 40 alumnos con filas juntas, con 4 o 5 versiones ya es muy difícil copiarse. No necesitas hacer 30.'
    },

    design_and_export: {
      id: 'design_and_export',
      category: 'Paso 3 · Diseño y descarga',
      title: 'Personalizar el encabezado, ver la hoja en vivo y descargar en PDF o Word',
      subtitle: 'Elige cómo se ve tu examen y llévatelo listo para imprimir.',
      mockupHtml: designHtml,
      steps: [
        { num: 1, title: 'Elige el estilo de hoja', desc: 'Oficial BUAP con el escudo, tu propio logotipo o ahorro de tinta para imprimir lo más económico posible.', targetSelector: '#sheetStylePanel' },
        { num: 2, title: 'Mira la hoja en vivo', desc: 'A la derecha ves una hoja tamaño carta. Cada cambio en el encabezado se refleja al momento.', targetSelector: '#livePreviewSheet' },
        { num: 3, title: 'Descarga tu paquete', desc: 'Recibes un .zip con un examen por versión y el archivo 00_Clave_Maestra_Respuestas con todas las respuestas.', targetSelector: '#btnDownloadExams, #exportFormatsPanel' }
      ],
      tip: 'Si vas a imprimir muchas copias, prueba "Ahorro de tinta". Se ve limpio y gastas mucho menos tóner.'
    },

    saved_library_and_rail: {
      id: 'saved_library_and_rail',
      category: 'Tu examen actual',
      title: 'Guardar mis exámenes en la página, vaciar preguntas o empezar de cero',
      subtitle: 'Cada botón del panel lateral hace algo distinto con tu examen.',
      mockupHtml: libraryHtml,
      steps: [
        { num: 1, title: 'Probar ejemplo de...', desc: 'Carga un examen de muestra de Computación, Matemáticas, Química, Física o Español para ver cómo funciona todo sin preparar nada.', targetSelector: '#railSampleSelect, #currentExamCard' },
        { num: 2, title: 'Vaciar preguntas', desc: 'Deja el examen con 0 preguntas, pero conserva el nombre de tu materia y de tu profesor. Ideal para armar otro examen del mismo curso.', targetSelector: '#btnClearQuestions, #currentExamCard' },
        { num: 3, title: 'Nuevo desde cero', desc: 'Limpia las preguntas y también el encabezado. Empiezas con todo en blanco.', targetSelector: '#btnStartFromScratch, #currentExamCard' },
        { num: 4, title: 'Mis exámenes guardados', desc: 'Guarda varios exámenes completos en la página o en un respaldo .json, y ábrelos cuando los necesites sin volver a subir tu archivo.', targetSelector: '#btnOpenLibrary, #currentExamCard' }
      ],
      tip: 'Antes de usar "Nuevo desde cero", guarda tu examen en "Mis exámenes guardados". Así puedes volver a él cuando quieras.'
    }
  };
})();
