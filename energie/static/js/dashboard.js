/* Auswertung: Kennzahlen, Verbrauchsverlauf, Abrechnungsjahre, Ablesungen bearbeiten. */
'use strict';

(() => {
  const AUFLOESUNG_NAME = { tag: 'Tag', woche: 'Woche', monat: 'Monat' };
  const LIMIT = { tag: 120, woche: 104, monat: Infinity };
  const MONATE = ['Jän', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez'];
  const MONATE_LANG = ['Jänner', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September',
    'Oktober', 'November', 'Dezember'];

  let aufloesung = localStorage.getItem('aufloesung') || 'monat';
  let auswertung = null;
  let tabellen = null;
  const alleZeigen = { strom: false, gas: false };
  const diagramme = {};

  const bereich = (m) => document.getElementById(`medium-${m}`);
  const rolle = (wurzel, name) => wurzel.querySelector(`[data-rolle="${name}"]`);

  // ------------------------------------------------------------ Beschriftungen

  function isoWoche(j, m, t) {
    const d = new Date(Date.UTC(j, m - 1, t));
    d.setUTCDate(d.getUTCDate() + 4 - (d.getUTCDay() || 7));
    const jahresbeginn = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
    return Math.ceil(((d - jahresbeginn) / 86400000 + 1) / 7);
  }
  function bucketKurz(von) {
    const [j, m, t] = von.split('-').map(Number);
    if (aufloesung === 'monat') return `${MONATE[m - 1]} ${String(j).slice(2)}`;
    if (aufloesung === 'woche') return `KW ${isoWoche(j, m, t)}`;
    return `${String(t).padStart(2, '0')}.${String(m).padStart(2, '0')}.`;
  }
  function bucketLang(eintrag) {
    const [j, m, t] = eintrag.von.split('-').map(Number);
    if (aufloesung === 'monat') return `${MONATE_LANG[m - 1]} ${j}`;
    if (aufloesung === 'woche') return `KW ${isoWoche(j, m, t)} · ${E.tag(eintrag.von)}–${E.tag(eintrag.bis)}`;
    return E.tag(eintrag.von);
  }
  const periodeKurz = (von, bis) => `${von.slice(0, 4)}/${bis.slice(2, 4)}`;

  // --------------------------------------------------------------- Diagramme

  /** Ein einziger Direktwert über der hervorgehobenen Säule – nie ein Wert auf jeder Säule. */
  const endWert = {
    id: 'endWert',
    afterDatasetsDraw(chart, _args, opts) {
      if (!opts || opts.text === undefined || opts.index === undefined) return;
      const balken = chart.getDatasetMeta(0).data[opts.index];
      if (!balken) return;
      const { ctx } = chart;
      ctx.save();
      ctx.fillStyle = E.css('--tinte');
      ctx.font = `600 12px ${E.css('--schrift')}`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'bottom';
      ctx.fillText(opts.text, balken.x, balken.y - 5);
      ctx.restore();
    },
  };
  if (window.Chart) Chart.register(endWert);

  function zeichne(container, schluessel, beschreibung, config) {
    diagramme[schluessel]?.destroy();
    const canvas = E.el('canvas', { role: 'img', 'aria-label': beschreibung });
    E.leeren(container, canvas);
    container.classList.remove('laedt');
    diagramme[schluessel] = new Chart(canvas, config);
  }

  function leer(container, schluessel, text) {
    diagramme[schluessel]?.destroy();
    delete diagramme[schluessel];
    container.classList.remove('laedt');
    E.leeren(container, E.el('div', { class: 'diagramm-leer', text }));
  }

  function saeulenOptionen(tooltip, yTitel, extra = {}) {
    const t = E.diagrammThema();
    return {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      layout: { padding: { top: 18 } },
      plugins: { legend: { display: false }, tooltip: { callbacks: tooltip }, ...extra },
      scales: {
        x: {
          grid: { display: false },
          border: { color: t.achse },
          ticks: { maxRotation: 0, autoSkip: true, autoSkipPadding: 14 },
        },
        y: {
          beginAtZero: true,
          grid: { color: t.linie, lineWidth: 1 },
          border: { display: false },
          ticks: { callback: (v) => E.ganz(v), maxTicksLimit: 6 },
          title: { display: true, text: yTitel, color: t.tinte2 },
        },
      },
    };
  }

  function saeule(werte, farben) {
    return {
      data: werte,
      backgroundColor: farben,
      hoverBackgroundColor: farben,
      borderRadius: 4,
      borderSkipped: 'start',
      maxBarThickness: 24,
      categoryPercentage: 0.84,
      barPercentage: 0.92,
    };
  }

  function verlaufZeichnen(m, d) {
    const wurzel = bereich(m);
    const container = rolle(wurzel, 'reihe');
    const reihe = d.reihe.slice(-LIMIT[aufloesung]);
    rolle(wurzel, 'aufloesung-name').textContent = AUFLOESUNG_NAME[aufloesung]
      + (aufloesung === 'tag' ? ' (letzte 120 Tage)' : aufloesung === 'woche' ? ' (letzte 2 Jahre)' : '');
    if (!reihe.length) {
      leer(container, `reihe-${m}`, 'Ab zwei Ablesungen erscheint hier der Verbrauch.');
      rolle(wurzel, 'reihe-legende').hidden = true;
      E.leeren(rolle(wurzel, 'reihe-tabelle'));
      return;
    }
    const farbe = E.css(`--${m}`);
    const teilFarbe = E.mitAlpha(farbe, 0.42);
    const farben = reihe.map((r) => (r.vollstaendig ? farbe : teilFarbe));
    const tooltip = {
      title: (items) => bucketLang(reihe[items[0].dataIndex]),
      label: (item) => {
        const r = reihe[item.dataIndex];
        const zeilen = [`${E.zahl(r.kwh, r.kwh < 100 ? 1 : 0)} kWh`];
        if (r.hgt !== undefined && r.hgt !== null) zeilen.push(`${E.ganz(r.hgt)} Heizgradtage`);
        if (!r.vollstaendig) zeilen.push(`nur ${E.zahl(r.abgedeckt_tage, 1)} Tage belegt`);
        return zeilen;
      },
    };
    zeichne(container, `reihe-${m}`, `${E.NAME[m]}verbrauch je ${AUFLOESUNG_NAME[aufloesung]} in kWh`, {
      type: 'bar',
      data: { labels: reihe.map((r) => bucketKurz(r.von)), datasets: [saeule(reihe.map((r) => r.kwh), farben)] },
      options: saeulenOptionen(tooltip, 'kWh'),
    });

    const teilweise = reihe.some((r) => !r.vollstaendig);
    rolle(wurzel, 'reihe-legende').hidden = !teilweise;
    rolle(wurzel, 'swatch-voll').style.background = farbe;
    rolle(wurzel, 'swatch-teil').style.background = teilFarbe;

    const spalten = ['Zeitraum', 'kWh', 'belegte Tage'];
    if (m === 'gas') spalten.push('Heizgradtage');
    E.leeren(rolle(wurzel, 'reihe-tabelle'), tabelle(spalten, [...reihe].reverse().map((r) => [
      bucketLang(r), E.zahl(r.kwh, 1), E.zahl(r.abgedeckt_tage, 1),
      ...(m === 'gas' ? [r.hgt === undefined || r.hgt === null ? '–' : E.ganz(r.hgt)] : []),
    ]), [1, 2, 3]));
  }

  function periodenZeichnen(m, d) {
    const wurzel = bereich(m);
    const container = rolle(wurzel, 'perioden');
    const normal = d.vergleich.basis === 'normalwetter';
    const schluessel = normal ? 'bereinigt_kwh_pro_tag' : 'kwh_pro_tag';
    const perioden = d.perioden.filter((p) => p.vollstaendig && p[schluessel] !== null);
    const eintraege = perioden.map((p) => ({ ...p, wert: p[schluessel], laufend: false }));
    if (d.laufend && d.laufend.vergleich_kwh_pro_tag !== null) {
      eintraege.push({ ...d.laufend, wert: d.laufend.vergleich_kwh_pro_tag, laufend: true });
    }
    rolle(wurzel, 'perioden-text').textContent = normal
      ? 'Ø kWh pro Tag bei Normalwetter (witterungsbereinigt); laufendes Jahr hochgerechnet.'
      : 'Ø kWh pro Tag; laufendes Jahr hochgerechnet.';
    if (!eintraege.length) {
      leer(container, `perioden-${m}`, 'Noch keine vollständigen Abrechnungsjahre – Abrechnungen unter „Verwaltung“ erfassen.');
      E.leeren(rolle(wurzel, 'perioden-tabelle'));
      return;
    }
    const farbe = E.css(`--${m}`);
    const farben = eintraege.map((p) => (p.laufend ? farbe : E.mitAlpha(farbe, 0.5)));
    const labels = eintraege.map((p) => periodeKurz(p.von, p.bis) + (p.laufend ? ' lfd.' : ''));
    const letzter = eintraege.length - 1;
    const tooltip = {
      title: (items) => {
        const p = eintraege[items[0].dataIndex];
        const quelle = p.laufend ? 'laufend, hochgerechnet' : p.quelle === 'abrechnung' ? 'Abrechnung' : 'aus Ablesungen';
        return `${E.tag(p.von)}–${E.tag(p.bis)} · ${quelle}`;
      },
      label: (item) => {
        const p = eintraege[item.dataIndex];
        const zeilen = [`${E.zahl(p.wert, 2)} kWh/Tag${normal ? ' bei Normalwetter' : ''}`];
        if (normal && !p.laufend && p.kwh_pro_tag !== null) zeilen.push(`gemessen: ${E.zahl(p.kwh_pro_tag, 2)} kWh/Tag`);
        if (p.laufend && p.kwh_pro_tag !== null) zeilen.push(`bisher gemessen: ${E.zahl(p.kwh_pro_tag, 2)} kWh/Tag`);
        if (!p.laufend && p.kwh !== null) zeilen.push(`${E.ganz(p.kwh)} kWh in ${p.tage} Tagen`);
        return zeilen;
      },
    };
    zeichne(container, `perioden-${m}`, `${E.NAME[m]}: durchschnittlicher Verbrauch je Abrechnungsjahr`, {
      type: 'bar',
      data: { labels, datasets: [saeule(eintraege.map((p) => p.wert), farben)] },
      options: saeulenOptionen(tooltip, 'kWh/Tag', {
        endWert: eintraege[letzter].laufend ? { index: letzter, text: E.zahl(eintraege[letzter].wert, 1) } : {},
      }),
    });

    const spalten = ['Zeitraum', 'Quelle', 'kWh', 'Tage', 'kWh/Tag'];
    if (normal) spalten.push('bei Normalwetter');
    E.leeren(rolle(wurzel, 'perioden-tabelle'), tabelle(spalten, [...d.perioden].reverse().map((p) => [
      `${E.tag(p.von)}–${E.tag(p.bis)}`,
      p.quelle === 'abrechnung' ? 'Abrechnung' : `Ablesungen${p.vollstaendig ? '' : ' (unvollständig)'}`,
      E.ganz(p.kwh), String(p.tage), E.zahl(p.kwh_pro_tag, 2),
      ...(normal ? [E.zahl(p.bereinigt_kwh_pro_tag, 2)] : []),
    ]), [2, 3, 4, 5]));
  }

  // ---------------------------------------------------------- Kennzahlen

  function kennzahl(bez, wert, einheit, ...zusatz) {
    return E.el('div', { class: 'kennzahl' },
      E.el('span', { class: 'bez', text: bez }),
      E.el('span', { class: 'wert' }, wert, einheit ? E.el('small', { text: einheit }) : null),
      ...zusatz.filter(Boolean).map((z) => E.el('span', { class: 'zusatz' }, z)));
  }

  function kennzahlenZeichnen(m, d) {
    const wurzel = bereich(m);
    const l = d.laufend;
    const v = d.vergleich;
    const p = d.prognose;
    rolle(wurzel, 'periode').textContent = l
      ? `Abrechnungsjahr ${E.tag(l.von)}–${E.tag(l.bis)} · Tag ${l.tage_vergangen} von ${l.tage}`
      : 'Noch keine Daten';

    const kacheln = [];
    const proTag = l?.vergleich_kwh_pro_tag ?? l?.kwh_pro_tag ?? null;
    const vorjahrProzent = d.vorjahr
      ? (v.basis === 'normalwetter' ? d.vorjahr.bereinigt_differenz_prozent : d.vorjahr.differenz_prozent)
      : null;
    kacheln.push(kennzahl(
      'Ø pro Tag, dieses Jahr', proTag === null ? '–' : E.zahl(proTag, 1), 'kWh',
      v.letzte_periode ? E.delta(v.letzte_periode.differenz_prozent, periodeKurz(v.letzte_periode.von, v.letzte_periode.bis)) : null,
      d.vorjahr ? E.el('span', {}, 'gleicher Zeitraum Vorjahr: ', E.delta(vorjahrProzent)) : null,
      l?.vergleich_kwh_pro_tag !== null && l?.vergleich_kwh_pro_tag !== undefined
        ? (v.basis === 'normalwetter' ? 'bei Normalwetter, hochgerechnet' : 'hochgerechnet aufs Jahr')
        : (l ? 'bisher gemessen' : null),
    ));

    kacheln.push(kennzahl(
      'Prognose Jahresverbrauch', p ? E.ganz(p.gesamt_kwh) : '–', 'kWh',
      p ? `bis ${E.tag(p.bis)} · ${E.ganz((p.abgedeckt_tage / p.tage) * 100)} % gemessen` : null,
      p && p.methode === 'durchschnitt' && m === 'gas' ? 'ohne Wetterbereinigung' : null,
    ));

    let saldo = null;
    if (p && p.saldo_eur !== null) {
      const nach = p.saldo_eur > 0;
      saldo = E.el('span', { class: `delta ${nach ? 'delta-schlecht' : 'delta-gut'}` },
        nach ? '↑ Nachzahlung ≈ ' : '↓ Gutschrift ≈ ', E.euro(Math.abs(p.saldo_eur)));
    }
    kacheln.push(kennzahl(
      'Kosten laut Prognose', p && p.kosten_eur !== null ? E.euro(p.kosten_eur) : '–', null,
      saldo,
      p && p.kosten_eur === null ? E.el('a', { href: '/verwaltung#tarife', text: 'Tarif erfassen' }) : null,
      p && p.teilbetraege_eur !== null ? `Teilbeträge ${E.euro(p.teilbetraege_eur)}` : null,
    ));

    const la = d.letzte_ablesung;
    kacheln.push(kennzahl(
      'Letzte Ablesung', la ? E.vorTagen(la.alter_tage) : '–', null,
      la ? `${E.tag(la.zeitpunkt)} · ${E.zahl(la.stand, 1)} ${d.einheit}` : null,
      !la || la.alter_tage > 14 ? E.el('a', { href: '/eingabe', text: 'Jetzt ablesen' }) : null,
    ));
    E.leeren(rolle(wurzel, 'kennzahlen'), kacheln);
  }

  function modellZeichnen(m, d) {
    const ziel = rolle(bereich(m), 'modell');
    if (!d.modell) { E.leeren(ziel); return; }
    const mo = d.modell;
    E.leeren(ziel,
      E.el('div', { class: 'etikett' }, 'Gasmodell', mo.status === 'vorlaeufig' ? E.el('span', { class: 'marke-klein', text: 'vorläufig' }) : null),
      E.el('dl', { class: 'statusliste' },
        E.el('dt', { text: 'Grundlast (Warmwasser, Kochen)' }), E.el('dd', { text: `${E.zahl(mo.grundlast_kwh_tag, 1)} kWh/Tag` }),
        E.el('dt', { text: 'Heizung' }), E.el('dd', { text: `${E.zahl(mo.kwh_je_hgt, 2)} kWh je Heizgradtag` }),
        E.el('dt', { text: 'Modellgüte (R²)' }), E.el('dd', { text: mo.r2 === null ? '–' : E.zahl(mo.r2, 2) }),
        E.el('dt', { text: 'Datengrundlage' }),
        E.el('dd', { text: `${mo.aus_ablesungen} Ableseintervalle, ${mo.aus_abrechnungen} Abrechnungen (letzte 3 Jahre)` })));
  }

  // -------------------------------------------------------------- Tabellen

  function tabelle(spalten, zeilen, zahlSpalten = []) {
    return E.el('table', {},
      E.el('thead', {}, E.el('tr', {}, spalten.map((s, i) => E.el('th', { class: zahlSpalten.includes(i) ? 'zahl' : null, text: s })))),
      E.el('tbody', {}, zeilen.map((z) => E.el('tr', {}, z.map((zelle, i) => E.el('td', { class: zahlSpalten.includes(i) ? 'zahl' : null }, zelle))))));
  }

  function ablesungenZeichnen(m) {
    const wurzel = document.querySelector(`[data-tabelle="${m}"]`);
    const zeilen = tabellen?.[m] || [];
    const sichtbar = alleZeigen[m] ? zeilen : zeilen.slice(0, 12);
    const knopf = rolle(wurzel, 'alle');
    knopf.hidden = zeilen.length <= 12 || alleZeigen[m];
    knopf.textContent = `Alle ${zeilen.length} anzeigen`;
    if (!zeilen.length) {
      E.leeren(rolle(wurzel, 'tabelle'), E.el('p', { class: 'unterzeile', text: 'Noch keine Ablesungen.' }));
      return;
    }
    const einheit = E.EINHEIT[m];
    E.leeren(rolle(wurzel, 'tabelle'), tabelle(
      ['Zeitpunkt', `Stand (${einheit})`, 'kWh', 'Tage', 'kWh/Tag', ''],
      sichtbar.map((z) => [
        E.el('div', {}, E.datumZeit(z.zeitpunkt),
          z.neuer_zaehler ? [' ', E.el('span', { class: 'marke-klein', text: 'Zählertausch' })] : null,
          z.notiz ? E.el('div', { class: 'notiz', text: z.notiz }) : null),
        E.zahl(z.stand, m === 'gas' ? 2 : 1),
        z.kwh === null ? '–' : E.zahl(z.kwh, 1),
        z.tage === null ? '–' : E.zahl(z.tage, 1),
        z.kwh_pro_tag === null ? '–' : E.zahl(z.kwh_pro_tag, 1),
        [E.iconKnopf('bearbeiten', `Ablesung vom ${E.datumZeit(z.zeitpunkt)} bearbeiten`, () => bearbeiten(m, z)),
          E.iconKnopf('loeschen', `Ablesung vom ${E.datumZeit(z.zeitpunkt)} löschen`, () => loeschen(m, z))],
      ]),
      [1, 2, 3, 4],
    ));
    rolle(wurzel, 'tabelle').querySelectorAll('tbody td:last-child').forEach((td) => td.classList.add('aktionen'));
  }

  // ------------------------------------------------------- Bearbeiten / Löschen

  const dialog = document.getElementById('dialog-ablesung');
  const dForm = document.getElementById('form-ablesung');
  let bearbeitet = null;

  function bearbeiten(m, z) {
    bearbeitet = { m, z };
    dForm.reset();
    dForm.zeitpunkt.value = E.lokalInput(new Date(z.zeitpunkt));
    dForm.stand.value = String(z.stand).replace('.', ',');
    dForm.neuer_zaehler.checked = z.neuer_zaehler;
    dForm.endstand_alt.value = z.endstand_alt === null ? '' : String(z.endstand_alt).replace('.', ',');
    dForm.notiz.value = z.notiz || '';
    rolle(dForm, 'endstand').hidden = !z.neuer_zaehler;
    rolle(dForm, 'einheit').textContent = `(${E.EINHEIT[m]})`;
    document.getElementById('dialog-titel').textContent = `${E.NAME[m]}: Ablesung bearbeiten`;
    E.leeren(rolle(dForm, 'meldung'));
    dialog.showModal();
  }

  async function dialogSpeichern(bestaetigt) {
    const { z } = bearbeitet;
    const daten = {
      zeitpunkt: dForm.zeitpunkt.value,
      stand: dForm.stand.value,
      neuer_zaehler: dForm.neuer_zaehler.checked,
      endstand_alt: dForm.endstand_alt.value || null,
      notiz: dForm.notiz.value,
      bestaetigt,
    };
    try {
      await E.api(`/api/ablesungen/${z.id}`, { methode: 'PUT', daten });
      dialog.close();
      E.toast('Ablesung geändert');
      await laden();
    } catch (fehler) {
      if (fehler.status === 409 && fehler.daten?.bestaetigung_noetig) {
        E.leeren(rolle(dForm, 'meldung'), E.meldung('warnung', 'Bitte prüfen', fehler.meldungen),
          E.el('div', { class: 'knopfleiste' }, E.el('button', {
            type: 'button', class: 'knopf knopf-klein', text: 'Stimmt so – speichern', onclick: () => dialogSpeichern(true),
          })));
      } else {
        E.leeren(rolle(dForm, 'meldung'), E.meldung('fehler', 'Nicht gespeichert', fehler.meldungen));
      }
    }
  }

  async function loeschen(m, z) {
    if (!window.confirm(`${E.NAME[m]}: Ablesung vom ${E.datumZeit(z.zeitpunkt)} (${E.zahl(z.stand, 1)} ${E.EINHEIT[m]}) löschen?`)) return;
    try {
      await E.api(`/api/ablesungen/${z.id}`, { methode: 'DELETE' });
      E.toast('Ablesung gelöscht');
      await laden();
    } catch (fehler) {
      E.toast(fehler.meldungen.join(' '));
    }
  }

  dForm.addEventListener('submit', (e) => { e.preventDefault(); dialogSpeichern(false); });
  dForm.neuer_zaehler.addEventListener('change', () => { rolle(dForm, 'endstand').hidden = !dForm.neuer_zaehler.checked; });
  rolle(dForm, 'abbrechen').addEventListener('click', () => dialog.close());

  // ------------------------------------------------------------- Laden

  function allesZeichnen() {
    if (!auswertung) return;
    document.getElementById('stand').textContent = `Stand ${E.datumZeit(auswertung.stand)}`;
    const w = auswertung.wetter;
    E.leeren(document.getElementById('wetterstatus'), w.verfuegbar
      ? `Heizgradtage ${E.ganz(w.hgt_innen)}/${E.ganz(w.hgt_heizgrenze)} · Wetter bis ${E.tag(w.letzter_tag)}`
      : E.el('a', { href: '/verwaltung#wetter', text: 'Standort setzen für witterungsbereinigten Gasvergleich' }));
    for (const m of E.MEDIEN) {
      const d = auswertung.medien[m];
      kennzahlenZeichnen(m, d);
      verlaufZeichnen(m, d);
      periodenZeichnen(m, d);
      modellZeichnen(m, d);
      E.leeren(rolle(bereich(m), 'hinweise'), d.hinweise.map((h) => E.el('li', { text: h })));
      ablesungenZeichnen(m);
    }
  }

  async function laden() {
    document.querySelectorAll('.diagramm').forEach((c) => c.classList.add('laedt'));
    document.querySelectorAll('[data-aufloesung]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.aufloesung === aufloesung)));
    try {
      [auswertung, tabellen] = await Promise.all([
        E.api(`/api/auswertung?aufloesung=${aufloesung}`),
        E.api('/api/ablesungen'),
      ]);
      E.leeren(document.getElementById('ladefehler'));
      allesZeichnen();
    } catch (fehler) {
      document.querySelectorAll('.diagramm').forEach((c) => c.classList.remove('laedt'));
      E.leeren(document.getElementById('ladefehler'), E.meldung('fehler', 'Auswertung konnte nicht geladen werden.', fehler.meldungen));
    }
  }

  document.querySelectorAll('[data-aufloesung]').forEach((knopf) => knopf.addEventListener('click', () => {
    aufloesung = knopf.dataset.aufloesung;
    localStorage.setItem('aufloesung', aufloesung);
    laden();
  }));
  for (const m of E.MEDIEN) {
    rolle(document.querySelector(`[data-tabelle="${m}"]`), 'alle').addEventListener('click', () => {
      alleZeigen[m] = true;
      ablesungenZeichnen(m);
    });
  }
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    E.diagrammGrundlagen();
    allesZeichnen();
  });

  E.diagrammGrundlagen();
  laden();
})();
