/* Gemeinsame Helfer für alle Seiten – klassisches Skript, kein Build-Schritt. */
'use strict';

const E = (() => {
  const LOCALE = 'de-AT';
  const MEDIEN = ['strom', 'gas'];
  const NAME = { strom: 'Strom', gas: 'Gas' };
  const ZAEHLER = { strom: 'Stromzähler', gas: 'Gaszähler' };
  const EINHEIT = { strom: 'kWh', gas: 'm³' };

  // ------------------------------------------------------------ Formatierung

  function zahl(x, stellen = 1) {
    if (x === null || x === undefined || Number.isNaN(x)) return '–';
    return Number(x).toLocaleString(LOCALE, { minimumFractionDigits: stellen, maximumFractionDigits: stellen });
  }
  function ganz(x) { return zahl(x, 0); }
  function euro(x) {
    if (x === null || x === undefined) return '–';
    return Number(x).toLocaleString(LOCALE, { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 });
  }
  /** 'YYYY-MM-DD…' → 'TT.MM.JJJJ' ohne Zeitzonen-Umweg */
  function tag(iso) {
    const [j, m, t] = iso.slice(0, 10).split('-');
    return `${t}.${m}.${j}`;
  }
  function datumZeit(iso) {
    return new Date(iso).toLocaleString(LOCALE, {
      day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
    });
  }
  function vorTagen(tage) {
    if (tage === null || tage === undefined) return '';
    if (tage < 1) return 'heute';
    const t = Math.floor(tage);
    return t === 1 ? 'vor 1 Tag' : `vor ${t} Tagen`;
  }
  /** Lokale Zeit als Wert für <input type="datetime-local"> */
  function lokalInput(datum = new Date()) {
    const d = new Date(datum.getTime() - datum.getTimezoneOffset() * 60000);
    return d.toISOString().slice(0, 16);
  }

  /** Wie validierung.parse_zahl_text am Server: 12.345,67 · 12345,67 · 12345.67 */
  function parseZahl(text) {
    if (text === null || text === undefined) return NaN;
    let t = String(text).trim().replace(/[\s  ']/g, '');
    if (!t) return NaN;
    const komma = t.includes(','), punkt = t.includes('.');
    if (komma && punkt) {
      t = t.lastIndexOf(',') > t.lastIndexOf('.') ? t.replace(/\./g, '').replace(',', '.') : t.replace(/,/g, '');
    } else if (komma) {
      t = (t.match(/,/g).length > 1) ? t.replace(/,/g, '') : t.replace(',', '.');
    } else if ((t.match(/\./g) || []).length > 1) {
      t = t.replace(/\./g, '');
    }
    return /^[+-]?\d+(\.\d+)?$/.test(t) ? parseFloat(t) : NaN;
  }

  // -------------------------------------------------------------------- DOM

  /** Sichere Element-Erzeugung: Texte immer über textContent, nie innerHTML. */
  function el(tagName, attrs = {}, ...kinder) {
    const knoten = document.createElement(tagName);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') knoten.className = v;
      else if (k === 'text') knoten.textContent = v;
      else if (k.startsWith('on')) knoten.addEventListener(k.slice(2), v);
      else if (k === 'dataset') Object.assign(knoten.dataset, v);
      else knoten.setAttribute(k, v === true ? '' : v);
    }
    for (const kind of kinder.flat()) {
      if (kind === null || kind === undefined || kind === false) continue;
      knoten.append(kind instanceof Node ? kind : document.createTextNode(String(kind)));
    }
    return knoten;
  }
  function leeren(knoten, ...neu) { knoten.replaceChildren(...neu.flat().filter(Boolean)); return knoten; }

  function meldung(art, titel, punkte = []) {
    return el('div', { class: `meldung meldung-${art}`, role: art === 'fehler' ? 'alert' : 'status' },
      titel ? el('strong', { text: titel }) : null,
      punkte.length ? el('ul', {}, punkte.map((p) => el('li', { text: p }))) : null);
  }

  let toastTimer;
  function toast(text) {
    document.querySelectorAll('.toast').forEach((t) => t.remove());
    const t = el('div', { class: 'toast', role: 'status', text });
    document.body.append(t);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.remove(), 3200);
  }

  /** Rollenzählwerk wie am Zähler: Nachkommastellen auf roten Walzen. */
  function zaehlwerk(stand, { klein = false, mindestStellen = 5 } = {}) {
    if (stand === null || stand === undefined) return el('span', { class: 'zaehlwerk-leer', text: 'noch keine Ablesung' });
    const text = String(stand);
    const nachkomma = Math.min(3, Math.max(1, (text.split('.')[1] || '').length));
    const [vor, nach] = Number(stand).toFixed(nachkomma).split('.');
    const ziffern = vor.padStart(mindestStellen, '0').split('');
    return el('span', {
      class: `zaehlwerk${klein ? ' klein' : ''}`, role: 'img',
      'aria-label': `${zahl(stand, nachkomma)}`,
    },
    ziffern.map((z) => el('span', { text: z })),
    nach.split('').map((z) => el('span', { class: 'dez', text: z })));
  }

  /** Veränderung des Verbrauchs: weniger ist gut. Pfeil + Wort + Farbe, nie Farbe allein. */
  function delta(prozent, bezug) {
    if (prozent === null || prozent === undefined) return null;
    const gerundet = Math.round(prozent * 10) / 10;
    if (Math.abs(gerundet) < 1) {
      return el('span', { class: 'delta delta-neutral' }, '≈ gleich', bezug ? ` wie ${bezug}` : '');
    }
    const weniger = gerundet < 0;
    return el('span', { class: `delta ${weniger ? 'delta-gut' : 'delta-schlecht'}` },
      weniger ? '↓' : '↑', ` ${zahl(Math.abs(gerundet), 0)} % ${weniger ? 'weniger' : 'mehr'}`,
      bezug ? ` als ${bezug}` : '');
  }

  const ICONS = {
    bearbeiten: 'M4 20h4L18.5 9.5a2.12 2.12 0 0 0-3-3L5 17v3zM13.5 8.5l3 3',
    loeschen: 'M4 7h16M10 11v6M14 11v6M9 7V4h6v3M6 7l1 13h10l1-13',
  };
  /** Kompakter Knopf mit Symbol; die Beschriftung steckt in aria-label und title. */
  function iconKnopf(art, beschriftung, onclick) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    for (const [k, v] of Object.entries({ fill: 'none', stroke: 'currentColor', 'stroke-width': '2', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })) svg.setAttribute(k, v);
    const pfad = document.createElementNS(ns, 'path');
    pfad.setAttribute('d', ICONS[art]);
    svg.append(pfad);
    return el('button', { type: 'button', class: `icon-knopf${art === 'loeschen' ? ' gefahr' : ''}`, 'aria-label': beschriftung, title: beschriftung, onclick }, svg);
  }

  // -------------------------------------------------------------------- API

  class ApiFehler extends Error {
    constructor(status, meldungen, daten) {
      super(meldungen.join(' '));
      this.status = status;
      this.meldungen = meldungen;
      this.daten = daten;
    }
  }

  async function api(pfad, { methode = 'GET', daten } = {}) {
    let antwort;
    try {
      antwort = await fetch(pfad, {
        method: methode,
        headers: daten !== undefined ? { 'Content-Type': 'application/json' } : {},
        body: daten !== undefined ? JSON.stringify(daten) : undefined,
      });
    } catch (_e) {
      throw new ApiFehler(0, ['Keine Verbindung zum Server. Bitte später erneut versuchen.']);
    }
    if (methode === 'GET') {
      document.getElementById('offline-band').hidden = antwort.headers.get('X-Offline') !== '1';
    }
    let inhalt = null;
    try { inhalt = await antwort.json(); } catch (_e) { /* leer */ }
    if (!antwort.ok) {
      const liste = inhalt?.fehler || inhalt?.warnungen || [`Serverfehler (${antwort.status}).`];
      throw new ApiFehler(antwort.status, liste, inhalt);
    }
    return inhalt;
  }

  // ------------------------------------------------------------ Diagramm-Thema

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function mitAlpha(hex, alpha) {
    const h = hex.replace('#', '');
    const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
  }
  function diagrammThema() {
    return {
      strom: css('--strom'), gas: css('--gas'),
      tinte: css('--tinte'), tinte2: css('--tinte-2'), linie: css('--linie'), achse: css('--achse'),
      flaeche: css('--flaeche'), rahmen: css('--achse'),
    };
  }
  function diagrammGrundlagen() {
    if (!window.Chart) return;
    const t = diagrammThema();
    Chart.defaults.font.family = css('--schrift');
    Chart.defaults.font.size = 12;
    Chart.defaults.color = t.tinte2;
    Chart.defaults.borderColor = t.linie;
    Chart.defaults.animation.duration = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 400;
    Object.assign(Chart.defaults.plugins.tooltip, {
      backgroundColor: t.flaeche, titleColor: t.tinte2, bodyColor: t.tinte, borderColor: t.rahmen,
      borderWidth: 1, padding: 10, cornerRadius: 8, displayColors: true, boxWidth: 10, boxHeight: 2,
      titleFont: { weight: '500' }, bodyFont: { weight: '600', size: 13 },
    });
  }

  // ---------------------------------------------------------- Service Worker

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => { /* ohne SW geht es auch */ });
    });
  }

  return {
    MEDIEN, NAME, ZAEHLER, EINHEIT,
    zahl, ganz, euro, tag, datumZeit, vorTagen, lokalInput, parseZahl,
    el, leeren, meldung, toast, zaehlwerk, delta, iconKnopf,
    api, ApiFehler, css, mitAlpha, diagrammThema, diagrammGrundlagen,
  };
})();
