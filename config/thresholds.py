# Detection thresholds and configurations for the Guardian Agent

# 1. Behavioral Baseline Check
# Minimum cosine similarity score required for an action to be considered "normal"
# relative to the agent's history. Below this threshold, actions are flagged.
# Value chosen empirically: 0.75 balances false positives and sensitivity.
BEHAVIORAL_SIMILARITY_THRESHOLD: float = 0.75

# 2. Memory Contradiction Check
# Cosine similarity score above which a new memory write matches an existing memory write.
# If similarity is above this and they conflict semantically (or source trust is low),
# it is quarantined.
# Value chosen empirically: 0.85 ensures high semantic overlap before flagging a contradiction.
CONTRADICTION_THRESHOLD: float = 0.85

# 3. Cross-agent Trust Check
# The trust tier required to allow uncorroborated cross-agent outputs.
# Options: 'standard', 'low', 'elevated'
MIN_CORROBORATION_TRUST_TIER: str = "elevated"

# 4. Default Embedding Details
# Dimensions of the vector embedding. Must match CockroachDB table schema.
EMBEDDING_DIMENSION: int = 768
