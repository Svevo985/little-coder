---
name: azure-variable-group-automation
topic: azure-variable-group-automation
keywords: [azure, devops, variable, group, pipeline, fluent, dom, console, script, browser]
token_cost: 200
requires_tools: [read, edit, write]
---

# Protocollo: Automazione Variable Groups Azure DevOps via Browser Console

> **Destinazione**: Little-Coder Protocols Library  
> **Scopo**: Fornire script console pronti all'uso per la compilazione massiva di variabili d'ambiente nei Variable Group di Azure DevOps da sessione utente autenticata.

---

## 1. Contesto e Vincoli DOM (Microsoft Fluent UI)
1. **Virtualizzazione**: La tabella dei Variable Group (`DetailsList`) rigenera i nodi DOM ad ogni modifica. Re-interrogare `document.querySelectorAll('div[role="row"]')` fresco per ogni variabile.
2. **Trigger Accessibilità**: La cella del valore è a riposo un `role="button"`. Richiede focus, click e l'invio sequenziale di `Space` ed `Enter` per attivare l'input.
3. **Digitazione e Setter React**: Utilizzare il setter nativo `window.HTMLInputElement.prototype` combinato con `document.execCommand('insertText')` e dispatch di `input`, `change`, `keydown` (Enter) e `keyup`.

---

## 2. Template per Little Coder: Generazione Script Console

Quando l'utente chiede di aggiornare o popolare un Variable Group di Azure DevOps, Little Coder genera il seguente script JavaScript auto-eseguibile da incollare nella console F12 del browser dell'utente:

```javascript
(async function popolaVariabiliAzure(map) {
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    const reactSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;

    for (const [nome, valore] of Object.entries(map)) {
        const rows = Array.from(document.querySelectorAll('div[role="row"]'));
        const row = rows.find(r => (r.getAttribute('aria-label') || '').includes(nome) || r.textContent.includes(nome));

        if (!row) {
            console.warn(`[!] Riga non trovata per ${nome}`);
            continue;
        }

        const valCell = row.querySelector('[data-automation-key="value"]');
        if (!valCell) continue;

        const trigger = valCell.querySelector('[role="button"], [data-is-focusable="true"]') || valCell;
        trigger.scrollIntoView({ block: 'nearest' });
        trigger.focus();
        trigger.click();
        trigger.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', code: 'Space', keyCode: 32, which: 32, bubbles: true }));
        trigger.dispatchEvent(new KeyboardEvent('keyup', { key: ' ', code: 'Space', keyCode: 32, which: 32, bubbles: true }));
        trigger.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
        trigger.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));

        await sleep(200);

        let input = valCell.querySelector('input') || document.querySelector(`input[aria-label*="${nome}"]`);
        if (!input && document.activeElement && document.activeElement.tagName === 'INPUT') {
            input = document.activeElement;
        }

        if (input) {
            input.focus();
            reactSetter.call(input, valore);
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new Event('change', { bubbles: true }));
            document.execCommand('selectAll', false, null);
            document.execCommand('insertText', false, valore);

            input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 13, which: 13, bubbles: true }));
            input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', keyCode: 13, which: 13, bubbles: true }));
            input.blur();

            console.log(`[OK] Popolato ${nome} = ${valore}`);
        } else {
            console.warn(`[!] Input non aperto per ${nome}`);
        }

        await sleep(250);
    }
    console.log("✅ Valori compilati con successo! Clicca su Salva in alto.");
})({
    /* MAPPA CHIAVE-VALORE GENERATA DA LITTLE CODER */
});
```
