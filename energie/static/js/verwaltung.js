/* Verwaltung: Abrechnungen, Tarife, Standort/Wetter, Export. */
'use strict';

(() => {
  const rolle = (wurzel, name) => wurzel.querySelector(`[data-rolle="${name}"]`);

  function tabelle(spalten, zeilen, zahlSpalten) {
    return E.el('table', {},
      E.el('thead', {}, E.el('tr', {}, spalten.map((s, i) => E.el('th', { class: zahlSpalten.includes(i) ? 'zahl' : null, text: s })))),
      E.el('tbody', {}, zeilen.map((z) => E.el('tr', {}, z.map((zelle, i) => E.el('td', { class: zahlSpalten.includes(i) ? 'zahl' : i === z.length - 1 ? 'aktionen' : null }, zelle))))));
  }
  const dezimal = (x) => (x === null || x === undefined ? '' : String(x).replace('.', ','));
  const oderStrich = (x, f) => (x === null || x === undefined ? '–' : f(x));

  /**
   * Liste + Formular zum Anlegen/Bearbeiten für einen Endpunkt.
   * Bearbeiten lädt den Eintrag ins Formular; Abbrechen setzt zurück.
   */
  function verwalte({ wurzel, pfad, titelNeu, titelBearbeiten, spalten, zahlSpalten, zeile, felder, leerText }) {
    const form = rolle(wurzel, 'form');
    let bearbeiteId = null;

    function nurGas() {
      const gas = form.elements.medium.value === 'gas';
      form.querySelectorAll('[data-nur="gas"]').forEach((f) => { f.hidden = !gas; });
    }

    function zuruecksetzen() {
      bearbeiteId = null;
      form.reset();
      rolle(wurzel, 'formtitel').textContent = titelNeu;
      rolle(wurzel, 'abbrechen').hidden = true;
      E.leeren(rolle(wurzel, 'meldung'));
      nurGas();
    }

    function bearbeiten(eintrag) {
      bearbeiteId = eintrag.id;
      for (const f of felder) {
        const feld = form.elements[f];
        const wert = eintrag[f];
        feld.value = typeof wert === 'number' && feld.type === 'text' ? dezimal(wert) : (wert ?? '');
      }
      rolle(wurzel, 'formtitel').textContent = titelBearbeiten;
      rolle(wurzel, 'abbrechen').hidden = false;
      E.leeren(rolle(wurzel, 'meldung'));
      nurGas();
      form.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }

    async function loeschen(eintrag, beschreibung) {
      if (!window.confirm(`${beschreibung} löschen?`)) return;
      try {
        await E.api(`${pfad}/${eintrag.id}`, { methode: 'DELETE' });
        E.toast('Gelöscht');
        if (bearbeiteId === eintrag.id) zuruecksetzen();
        await laden();
      } catch (fehler) {
        E.toast(fehler.meldungen.join(' '));
      }
    }

    async function laden() {
      const eintraege = await E.api(pfad);
      E.leeren(rolle(wurzel, 'liste'), eintraege.length
        ? tabelle(spalten, eintraege.map((e) => {
          const beschreibung = zeile(e).slice(0, 2).join(' ');
          return [...zeile(e), [
            E.iconKnopf('bearbeiten', `${beschreibung} bearbeiten`, () => bearbeiten(e)),
            E.iconKnopf('loeschen', `${beschreibung} löschen`, () => loeschen(e, beschreibung)),
          ]];
        }), zahlSpalten)
        : E.el('p', { class: 'unterzeile', text: leerText }));
    }

    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const daten = {};
      for (const f of felder) {
        const feld = form.elements[f];
        if (feld.closest('[data-nur]')?.hidden) continue;
        daten[f] = feld.value.trim() === '' ? null : feld.value.trim();
      }
      try {
        await E.api(bearbeiteId ? `${pfad}/${bearbeiteId}` : pfad, { methode: bearbeiteId ? 'PUT' : 'POST', daten });
        E.toast('Gespeichert');
        zuruecksetzen();
        await laden();
      } catch (fehler) {
        E.leeren(rolle(wurzel, 'meldung'), E.meldung('fehler', 'Nicht gespeichert', fehler.meldungen));
      }
    });
    form.elements.medium.addEventListener('change', nurGas);
    rolle(wurzel, 'abbrechen').addEventListener('click', zuruecksetzen);
    zuruecksetzen();
    return laden;
  }

  const ladeAbrechnungen = verwalte({
    wurzel: document.getElementById('abrechnungen'),
    pfad: '/api/abrechnungen',
    titelNeu: 'Neue Abrechnung',
    titelBearbeiten: 'Abrechnung bearbeiten',
    spalten: ['Medium', 'Zeitraum', 'Tage', 'kWh', 'kWh/Tag', 'Kosten', ''],
    zahlSpalten: [2, 3, 4, 5],
    felder: ['medium', 'von', 'bis', 'verbrauch_kwh', 'verbrauch_m3', 'kosten_brutto', 'notiz'],
    leerText: 'Noch keine Abrechnungen erfasst.',
    zeile: (a) => [E.NAME[a.medium], `${E.tag(a.von)}–${E.tag(a.bis)}`, String(a.tage), E.ganz(a.verbrauch_kwh),
      E.zahl(a.kwh_pro_tag, 2), oderStrich(a.kosten_brutto, E.euro)],
  });

  const ladeTarife = verwalte({
    wurzel: document.getElementById('tarife'),
    pfad: '/api/tarife',
    titelNeu: 'Neuer Tarif',
    titelBearbeiten: 'Tarif bearbeiten',
    spalten: ['Medium', 'Gültig ab', 'ct/kWh', '€/Jahr', 'Teilbetrag', 'kWh/m³', ''],
    zahlSpalten: [2, 3, 4, 5],
    felder: ['medium', 'gueltig_ab', 'arbeitspreis_ct_kwh', 'grundpreis_eur_jahr', 'teilbetrag_eur_monat',
      'teilbetraege_pro_jahr', 'brennwert', 'zustandszahl', 'notiz'],
    leerText: 'Noch keine Tarife erfasst – ohne Tarif gibt es keine Kostenprognose.',
    zeile: (t) => [E.NAME[t.medium], E.tag(t.gueltig_ab), oderStrich(t.arbeitspreis_ct_kwh, (x) => E.zahl(x, 2)),
      oderStrich(t.grundpreis_eur_jahr, (x) => E.zahl(x, 2)),
      oderStrich(t.teilbetrag_eur_monat, (x) => `${E.zahl(x, 2)} × ${t.teilbetraege_pro_jahr}`),
      oderStrich(t.gas_faktor, (x) => E.zahl(x, 3))],
  });

  // -------------------------------------------------------- Standort & Wetter

  const wetter = document.getElementById('wetter');
  const sicherung = document.getElementById('sicherung');

  function status(dl, paare) {
    E.leeren(dl, paare.flatMap(([k, v]) => [E.el('dt', { text: k }), E.el('dd', {}, v)]));
  }

  async function ladeEinstellungen() {
    const e = await E.api('/api/einstellungen');
    const w = e.wetter;
    status(rolle(wetter, 'status'), [
      ['Standort', e.ort ? `${e.ort.name || 'ohne Namen'} (${E.zahl(e.ort.lat, 2)}, ${E.zahl(e.ort.lon, 2)})` : 'nicht gesetzt'],
      ['Wetterdaten', w.tage ? `${E.ganz(w.tage)} Tage, ${E.tag(w.erster_tag)}–${E.tag(w.letzter_tag)}` : 'keine'],
      ['Zuletzt geladen', w.aktualisiert ? E.datumZeit(w.aktualisiert) : '–'],
    ]);
    rolle(wetter, 'aktualisieren').disabled = !e.ort;
    const hgt = rolle(wetter, 'hgt');
    hgt.elements.hgt_innen.value = dezimal(e.hgt_innen);
    hgt.elements.hgt_grenze.value = dezimal(e.hgt_grenze);
    status(rolle(sicherung, 'status'), [
      ['Letzte Sicherung', e.backup.letztes ? `${E.datumZeit(e.backup.letztes)} (${e.backup.datei})` : 'noch keine'],
      ['Anzahl', String(e.backup.anzahl)],
      ['Verzeichnis', e.backup.verzeichnis],
      ['Version', e.version],
    ]);
  }

  async function wetterAktualisieren() {
    const knopf = rolle(wetter, 'aktualisieren');
    knopf.disabled = true;
    E.leeren(rolle(wetter, 'meldung'), E.meldung('info', 'Lade Wetterdaten … beim ersten Mal 20 Jahre, das dauert einige Sekunden.'));
    try {
      const r = await E.api('/api/wetter/aktualisieren', { methode: 'POST' });
      E.leeren(rolle(wetter, 'meldung'), E.meldung('ok', `Wetter aktualisiert: ${E.ganz(r.archiv_tage)} Archivtage, ${r.aktuelle_tage} aktuelle Tage.`));
    } catch (fehler) {
      E.leeren(rolle(wetter, 'meldung'), E.meldung('fehler', 'Wetter konnte nicht geladen werden', fehler.meldungen));
    } finally {
      knopf.disabled = false;
      await ladeEinstellungen();
    }
  }

  rolle(wetter, 'suche').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const q = ev.target.elements.q.value.trim();
    const liste = rolle(wetter, 'orte');
    try {
      const orte = await E.api(`/api/orte?q=${encodeURIComponent(q)}`);
      E.leeren(liste, orte.length ? orte.map((o) => E.el('li', {}, E.el('button', {
        type: 'button',
        onclick: async () => {
          await E.api('/api/einstellungen', { methode: 'PUT', daten: { ort: { lat: o.lat, lon: o.lon, name: o.name } } });
          E.leeren(liste);
          await ladeEinstellungen();
          await wetterAktualisieren();
        },
      }, E.el('strong', { text: o.name }), ' ', E.el('small', { text: o.region })))) : [E.el('li', { class: 'hilfe', text: 'Kein Ort gefunden.' })]);
    } catch (fehler) {
      E.leeren(liste, E.el('li', {}, E.meldung('fehler', null, fehler.meldungen)));
    }
  });
  rolle(wetter, 'aktualisieren').addEventListener('click', wetterAktualisieren);
  rolle(wetter, 'hgt').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = ev.target.elements;
    try {
      await E.api('/api/einstellungen', { methode: 'PUT', daten: { hgt_innen: f.hgt_innen.value, hgt_grenze: f.hgt_grenze.value } });
      E.toast('Heizgradtag-Parameter gespeichert');
      E.leeren(rolle(wetter, 'meldung'));
    } catch (fehler) {
      E.leeren(rolle(wetter, 'meldung'), E.meldung('fehler', 'Nicht gespeichert', fehler.meldungen));
    }
    await ladeEinstellungen();
  });

  Promise.all([ladeAbrechnungen(), ladeTarife(), ladeEinstellungen()]).catch((fehler) => {
    document.querySelector('main').prepend(E.meldung('fehler', 'Daten konnten nicht geladen werden.', fehler.meldungen || [String(fehler)]));
  });
})();
