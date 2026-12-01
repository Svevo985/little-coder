---
name: artemis-message-audit
topic: artemis-message-audit-gestim
keywords: [artemis, jms, activemq, topic, coda, consumer, producer, outbox, evento, eventi, notificheoper, intervento, congruita, verifiche, monitoraggio]
token_cost: 240
requires_tools: [read, edit, bash]
---

# Matrice Tassativa Eventi ActiveMQ Artemis GESTIM

Non alterare o inventare consumer/producer asincroni. La matrice fisica verificata su codice Java è:

| Topic / Coda | Producer | Consumers | Descrizione Funzionale |
| :--- | :--- | :--- | :--- |
| `MS02279.MS.pmp.upload.evt` | `ms-documentale` | `ms-orchestratore` (SSE), `ms-notificheoper` (Alert) | Upload Excel PMP da Gestore RTI |
| `MS02278.MS.interventi.evt` | `ms-intervento` | `ms-congruita`, `ms-verifiche`, `ms-notificheoper`, `ms-monitoraggio` | Variazioni stato ordini canone ed extra-canone |
| `MS02284.MS.congruita.evt` | `ms-congruita` | `ms-intervento`, `ms-notificheoper` | Parere congruità economica CGTE |
| `MS02327.MS.verifiche.evt` | `ms-verifiche` | `ms-intervento`, `ms-notificheoper` | Esito campionatura e verbali conformità |
| `MS02290.MS.monitoraggio.evt` | `ms-monitoraggio` | `ms-notificheoper` | Variazioni anagrafiche immobili e avvisi |
| `MS02293.AS.comunicaz.ack` | `ms-notificheoper` | `ms-intervento` | Ricevuta invio mail/PEC via ICONA |

> **Nota Architetturale**: `ms-acl` (MS02282) e `ms-utenze` (MS02292) sono a zero JMS (disaccoppiati). `ms-orchestratore` (MS02276) è stateless senza database.
