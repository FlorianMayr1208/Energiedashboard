/* Ablesen: Live-Vorschau des Verbrauchs, Plausibilitätsprüfung, Rückfrage bei Ausreißern. */
'use strict';

(() => {
  const formular = document.getElementById('formular');
  const meldungen = document.getElementById('meldungen');
  const speichern = document.getElementById('speichern');
  const zeitFeld = document.getElementById('zeitpunkt');
  let info = null;
  let zeitGeaendert = false;

  const karte = (m) => formular.querySelector(`[data-medium="${m}"]`);
  const standFeld = (m) => document.getElementById(`stand-${m}`);
  const endstandFeld = (m) => document.getElementById(`endstand-${m}`);
  const tausch = (m) => karte(m).querySelector('[data-rolle="tausch"]');

  function zeitpunkt() {
    return zeitGeaendert && zeitFeld.value ? new Date(zeitFeld.value) : new Date();
  }

  async function ladeInfo() {
    try {
      info = await E.api('/api/eingabe-info');
    } catch (fehler) {
      zeigeMeldung(E.meldung('fehler', 'Letzte Ablesungen konnten nicht geladen werden.', fehler.meldungen));
      return;
    }
    for (const m of E.MEDIEN) {
      const letzte = info[m].letzte;
      E.leeren(karte(m).querySelector('[data-rolle="zaehlwerk"]'), E.zaehlwerk(letzte?.stand, { klein: true }));
      const tage = letzte ? (Date.now() - new Date(letzte.zeitpunkt)) / 86400000 : null;
      karte(m).querySelector('[data-rolle="zuletzt"]').textContent = letzte
        ? `zuletzt ${E.tag(letzte.zeitpunkt)} · ${E.vorTagen(tage)}`
        : 'erste Ablesung';
      vorschau(m);
    }
  }

  /** Was würde gespeichert? Gleiche Prüfungen wie am Server, nur als Hinweis. */
  function vorschau(m) {
    const ziel = document.getElementById(`vorschau-${m}`);
    ziel.classList.remove('problem');
    const text = standFeld(m).value.trim();
    standFeld(m).removeAttribute('aria-invalid');
    if (!text) { ziel.textContent = ''; return; }
    const stand = E.parseZahl(text);
    if (Number.isNaN(stand)) {
      ziel.classList.add('problem');
      standFeld(m).setAttribute('aria-invalid', 'true');
      ziel.textContent = 'Keine gültige Zahl.';
      return;
    }
    const letzte = info?.[m]?.letzte;
    if (!letzte) { ziel.textContent = 'Erste Ablesung für diesen Zähler.'; return; }

    let vergleich = stand;
    if (tausch(m).checked) {
      vergleich = E.parseZahl(endstandFeld(m).value);
      if (Number.isNaN(vergleich)) {
        ziel.textContent = 'Zählertausch: ohne Endstand des alten Zählers wird dieses Intervall nicht gezählt.';
        return;
      }
    }
    const differenz = vergleich - letzte.stand;
    const tage = (zeitpunkt() - new Date(letzte.zeitpunkt)) / 86400000;
    if (differenz < 0) {
      ziel.classList.add('problem');
      standFeld(m).setAttribute('aria-invalid', 'true');
      ziel.textContent = `Kleiner als die letzte Ablesung (${E.zahl(letzte.stand, 1)} ${E.EINHEIT[m]}). `
        + 'Tippfehler – oder wurde der Zähler getauscht?';
      return;
    }
    const kwh = differenz * info[m].faktor;
    const teile = [E.el('strong', { text: `+${E.zahl(kwh, 1)} kWh` })];
    if (m === 'gas') teile.push(` (${E.zahl(differenz, 2)} m³)`);
    if (tage > 0.04) {
      const proTag = kwh / tage;
      teile.push(` in ${E.zahl(tage, 1)} Tagen · ${E.zahl(proTag, 1)} kWh/Tag`);
      const typisch = info[m].typisch_kwh_pro_tag;
      if (typisch && tage >= 1 && proTag > 3 * typisch) {
        ziel.classList.add('problem');
        teile.push(` – deutlich mehr als üblich (${E.zahl(typisch, 1)} kWh/Tag)`);
      }
    }
    E.leeren(ziel, teile);
  }

  function zeigeMeldung(...inhalt) {
    E.leeren(meldungen, ...inhalt);
    meldungen.hidden = inhalt.length === 0;
    if (inhalt.length) meldungen.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function nutzdaten(bestaetigt) {
    const daten = { bestaetigt };
    if (zeitGeaendert && zeitFeld.value) daten.zeitpunkt = zeitFeld.value;
    const notiz = document.getElementById('notiz').value.trim();
    if (notiz) daten.notiz = notiz;
    for (const m of E.MEDIEN) {
      const stand = standFeld(m).value.trim();
      if (!stand) continue;
      daten[m] = { stand };
      if (tausch(m).checked) {
        daten[m].neuer_zaehler = true;
        daten[m].endstand_alt = endstandFeld(m).value.trim() || null;
      }
    }
    return daten;
  }

  async function absenden(bestaetigt = false) {
    const daten = nutzdaten(bestaetigt);
    if (!E.MEDIEN.some((m) => daten[m])) {
      zeigeMeldung(E.meldung('fehler', 'Bitte mindestens einen Zählerstand eintragen.'));
      standFeld('strom').focus();
      return;
    }
    speichern.disabled = true;
    try {
      const antwort = await E.api('/api/ablesungen', { methode: 'POST', daten });
      const zeilen = antwort.gespeichert.map((z) => (z.kwh === null
        ? `${E.NAME[z.medium]}: ${E.zahl(z.stand, 1)} ${E.EINHEIT[z.medium]} gespeichert.`
        : `${E.NAME[z.medium]}: +${E.zahl(z.kwh, 1)} kWh in ${E.zahl(z.tage, 1)} Tagen (${E.zahl(z.kwh_pro_tag, 1)} kWh/Tag)`));
      zeigeMeldung(E.meldung('ok', 'Gespeichert', zeilen),
        E.el('div', { class: 'knopfleiste' }, E.el('a', { class: 'knopf knopf-klein', href: '/', text: 'Zur Auswertung' })));
      E.toast('Ablesung gespeichert');
      formular.reset();
      zeitGeaendert = false;
      document.getElementById('zeitpunkt-feld').hidden = true;
      E.MEDIEN.forEach((m) => { karte(m).querySelector('[data-rolle="tausch-felder"]').hidden = true; });
      aktualisiereZeitAnzeige();
      await ladeInfo();
    } catch (fehler) {
      if (fehler.status === 409 && fehler.daten?.bestaetigung_noetig) {
        zeigeMeldung(
          E.meldung('warnung', 'Bitte prüfen', fehler.meldungen),
          E.el('div', { class: 'knopfleiste' },
            E.el('button', { type: 'button', class: 'knopf knopf-haupt knopf-klein', text: 'Stimmt so – speichern', onclick: () => absenden(true) }),
            E.el('button', { type: 'button', class: 'knopf knopf-klein', text: 'Korrigieren', onclick: () => { zeigeMeldung(); standFeld('strom').focus(); } })),
        );
      } else {
        zeigeMeldung(E.meldung('fehler', 'Nicht gespeichert', fehler.meldungen));
      }
    } finally {
      speichern.disabled = false;
    }
  }

  function aktualisiereZeitAnzeige() {
    const anzeige = document.getElementById('zeitpunkt-anzeige');
    anzeige.textContent = zeitGeaendert && zeitFeld.value ? E.datumZeit(zeitFeld.value) : `jetzt (${E.datumZeit(new Date().toISOString())})`;
  }

  // ------------------------------------------------------------- Ereignisse

  for (const m of E.MEDIEN) {
    standFeld(m).addEventListener('input', () => vorschau(m));
    endstandFeld(m).addEventListener('input', () => vorschau(m));
    tausch(m).addEventListener('change', () => {
      karte(m).querySelector('[data-rolle="tausch-felder"]').hidden = !tausch(m).checked;
      vorschau(m);
    });
  }
  document.getElementById('zeitpunkt-aendern').addEventListener('click', () => {
    const feld = document.getElementById('zeitpunkt-feld');
    feld.hidden = !feld.hidden;
    if (!feld.hidden) {
      zeitFeld.value = zeitFeld.value || E.lokalInput();
      zeitFeld.max = E.lokalInput();
      zeitGeaendert = true;
      zeitFeld.focus();
    } else {
      zeitGeaendert = false;
    }
    aktualisiereZeitAnzeige();
    E.MEDIEN.forEach(vorschau);
  });
  zeitFeld.addEventListener('input', () => { aktualisiereZeitAnzeige(); E.MEDIEN.forEach(vorschau); });
  formular.addEventListener('submit', (e) => { e.preventDefault(); absenden(false); });
  setInterval(aktualisiereZeitAnzeige, 30000);

  aktualisiereZeitAnzeige();
  ladeInfo();
})();
