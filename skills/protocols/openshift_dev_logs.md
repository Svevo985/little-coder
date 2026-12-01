---
name: openshift-dev-logs
topic: openshift-dev-logs
keywords: [openshift, oc, pod, log, logs, cluster, dev, af-rs, k8s, microservizio]
token_cost: 160
requires_tools: [bash]
---

# Consultazione Log OpenShift (Cluster DEV `af-rs`)

Per consultare i log in tempo reale dei microservizi GESTIM distribuiti su OpenShift DEV:
```bash
oc project wa0478-svil
oc get pods
oc logs -f deployment/ms-intervento --tail=100
```
Ispeziona sempre i log dei Pod prima di ipotizzare cause di errore o disallineamenti di configurazione.
