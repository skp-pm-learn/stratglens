---
name: whitespace-analysis
description: Compare a baseline capability taxonomy against competitor dossiers to find overlaps and whitespace (gaps/opportunities). Use when deriving where competitors match and where nobody plays.
---

# Whitespace analysis

Derive overlaps and whitespace across the baseline + competitor set.

## Procedure
1. Recall the baseline taxonomy (`memory_search` kind="capability_profile") and
   each competitor dossier (kind="competitor_dossier").
2. Build a capability-by-company matrix over the baseline categories.
3. For each capability, classify each competitor as: **matches**, **partial**,
   or **absent**, citing the dossier source URL.
4. Derive:
   - **Overlaps** — capabilities most/all competitors match (commoditized; hard
     to differentiate on).
   - **Whitespace** — capabilities absent or weak across the whole set
     (opportunity space), or present in the baseline but in no competitor.
5. Assign each finding a **confidence** (0–1) from evidence strength.

## Output
Overlaps and whitespace lists, each item with supporting source URLs and a
confidence. Be explicit about thin evidence.
