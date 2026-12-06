"""Face matching configuration.

SFace produces a cosine similarity between 0 and 1. A score at or above
``MATCH_THRESHOLD`` means the faces belong to the same person.

0.85 is the same as 850/1000.
"""

from __future__ import annotations

# Single source of truth for the face-matching decision.
MATCH_THRESHOLD_PER_MILLE = 850
MATCH_THRESHOLD = MATCH_THRESHOLD_PER_MILLE / 1000
