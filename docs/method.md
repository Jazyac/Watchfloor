# Method

Watchfloor Phase 0 ingests the newest GDELT 2.0 Events, Mentions and
Global Knowledge Graph batches, clusters conflict/coercion/protest-family
events by actor pair, CAMEO root code and geography cell, and ranks clusters
by provisional anomaly, impact, corroboration and recency components.

Anomaly scores are provisional until 14 days of baselines accumulate.
Tone is coverage tone, not public sentiment. Goldstein scale is a
theoretical conflict/cooperation weight, not measured impact. Location
precision is shown for every incident; country-level locations are not
precise points.

Absence of a corroborating signal means no match was found in available
feeds. It is not evidence that nothing happened.
