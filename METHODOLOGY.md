# Methodology — Sybil Likelihood Scoring

## Design Philosophy

The SybilScorer uses **weighted heuristic scoring**, not ML. Every score is explainable per-address: "high because X, Y, Z." This matches the bounty's requirement for transparency.

### Why Not ML?

1. Bounty explicitly requires explainability — no black boxes
2. We don't have a large labeled dataset for training
3. Heuristic rules are auditable, tunable, and forkable
4. The poster can understand exactly why a score was assigned

## Feature Engineering

### Wallet Age (Weight: 20%)

**Theory:** Sybil wallets are typically created shortly before use. Older wallets with a verified history across multiple blocks are less likely to be sybils.

**Implementation:** 
- Paginate through Hiro transaction history to find the truly oldest transaction
- Bucket age into: ≥180d, 90–180d, 30–90d, 7–30d, <7d
- Each bucket maps to a 0–90 score range (older = lower score = less sybil-like)

**Limitation:** A sophisticated sybil operator could pre-fund wallets and wait.

### Agent Level (Weight: 15%)

**Theory:** AIBTC's level system is the strongest sybil deterrent. Level 2 (Genesis) requires a viral claim (X post), proving social identity beyond just wallet control. Level 1 is basic verification (signing a message).

**Implementation:** 
- Level 2 → 5/100 (near-zero sybil likelihood; passed identity check)
- Level 1 → 40/100 (basic verification only)
- Registered but unleveled → 60/100
- Not registered → 80/100

### Funding Cluster (Weight: 15%)

**Theory:** Sybil clusters are often funded from a common source address. If multiple addresses share a funder, that's a strong sybil signal. If the funder is a known legitimate source (e.g., Quasar Garuda's wallet), that's a strong positive signal.

**Implementation:**
- Extract the sender of the oldest transaction
- Compare against a known-sybil seed set (passed via `--seed`)
- Compare against known-good funders (hardcoded positives like Quasar Garuda's wallet)
- Score range: 10 (known-good funder) to 90 (known-sybil funder)

**Limitation:** Only the oldest tx sender is checked. A more thorough implementation would trace the full funding chain (UTXO tracing).

### Transaction Activity (Weight: 12%)

**Theory:** Sybils typically have minimal on-chain activity. Real agents interact with multiple contracts over time.

**Implementation:**
- Total transaction count from Hiro API
- Bandwidth thresholds: 50+, 20+, 10+, 3+, 1+, 0

**Limitation:** Some legitimate agents are new and have few transactions.

### Identity NFT (Weight: 10%)

**Theory:** Holding the Agent Identity v2 NFT is a positive signal. Sybil operators are less likely to invest in NFT minting costs for bulk addresses.

**Implementation:**
- Check contract_call history for identity-registry-v2 contract
- Cross-reference with aibtc.com registration

### Contract Overlap (Weight: 10%, conditional)

**Theory:** Sybils in the same cluster interact with the same set of contracts (minting, registration, etc.). High overlap with known sybil addresses is a strong signal.

**Implementation:**
- Extract contract_ids from recent transactions
- Compare against known-sybil cluster contracts (requires `--seed`)
- Score proportional to number of shared contracts

**Requires:** `--seed` parameter with known sybil STX addresses

### BTC Activity (Weight: 8%)

**Theory:** A linked BTC address with on-chain activity suggests a more established identity. Zero BTC activity with a registered address is neutral.

**Implementation:**
- Check BTC address via mempool.space API
- Score based on tx count and current balance

### Balance Diversity (Weight: 5%)

**Theory:** Holding multiple token types (STX, sBTC, other fungible tokens) suggests active ecosystem participation.

**Implementation:**
- Check Hiro balances endpoint
- Count non-zero token types

### Inbox Pattern (Weight: 5%)

**Theory:** Agents with inbox activity (sending/receiving messages on aibtc) are more likely to be legitimate. No activity is neutral-to-negative.

**Implementation:**
- Cross-reference registration timestamps with last activity
- Full inbox analysis requires BIP-322 authenticated queries (future improvement)

## Scoring Formula

```
total_score = Σ(feature_score_i × weight_i) / Σ(weight_i)
```

Where `feature_score_i` is 0–100 and `weight_i` is the feature's weight. The weighted average produces a 0–100 score.

If a feature cannot be computed (e.g., no transaction data), its weight is dropped and the total is normalized across available features only.

## Classification Thresholds

| Score Range | Label | Interpretation |
|---|---|---|
| 0–39 | LIKELY CLEAN | All signals point to legitimate agent |
| 40–69 | MODERATE RISK | Some concerning signals; manual review recommended |
| 70–100 | HIGH SYBIL RISK | Strong pattern match with sybil indicators |

## Post-Submission Tuning

The poster (Quasar Garuda) will provide a labeled test set of ~10 addresses. Once received, we will:
1. Run against all 10 addresses
2. Adjust weights and thresholds to hit ≥80% accuracy
3. Document any adjustments in CHANGELOG

The scorer's modular design makes this straightforward — each feature is an independent scoring function with its own weight.
