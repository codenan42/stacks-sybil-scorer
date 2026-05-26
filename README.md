# SybilScorer — Open-Source Sybil-Likelihood Scorer

> **Task class:** Stacks address sybil-likelihood scoring from public on-chain signals
> **Bounty:** [B8 — Sybil-likelihood scorer](https://aibtc.com/bounties) (1,000 sats)
> **License:** MIT

## What This Does

Scores any Stacks address 0–100 for sybil-likelihood using publicly available on-chain and aibtc.com signals. Higher score = more likely sybil.

```
LOW (0–39)    → LIKELY_CLEAN
MEDIUM (40–69) → MODERATE_RISK  
HIGH (70–100) → HIGH_SYBIL_RISK
```

## Quick Start

```bash
# No dependencies needed — pure Python 3 stdlib
python3 sybil_scorer.py <stx_address> [stx_address2 ...]
```

**Examples:**
```bash
# Score a single address
python3 sybil_scorer.py SP20GPDS5RYB2DV03KG4W08EG6HD11KYPK6FQJE1

# Score with sybil seed set for cluster overlap analysis
python3 sybil_scorer.py --seed SP1KNOWN_SYBIL --targets SP1TARGET

# Run full test suite
python3 sybil_scorer.py --test-set
```

## Signals & Weights

| Signal | Weight | Description |
|--------|--------|-------------|
| `wallet_age` | 20% | Days since first on-chain transaction (paginated for accuracy) |
| `agent_level` | 15% | AIBTC agent level (0=unregistered, 1=verified, 2=genesis) |
| `funding_cluster` | 15% | Funding source analysis — shared funder with known sybils = high risk |
| `tx_activity` | 12% | Total on-chain transaction count and diversity |
| `identity_nft` | 10% | Agent Identity v2 NFT holding and contract interaction history |
| `contract_overlap` | 10% | Shared contract calls with known sybil cluster (requires `--seed`) |
| `btc_activity` | 8% | Bitcoin-side activity (tx count, balance) |
| `balance_diversity` | 5% | Number of token types held (STX, sBTC, etc.) |
| `inbox_pattern` | 5% | Agent activity on aibtc (verified, last active timestamps) |

## Data Sources

All public, no API keys required:

| Source | Endpoint | Data |
|--------|----------|------|
| Hiro Stacks API | `api.mainnet.hiro.so` | Tx history, balances, first tx time |
| aibtc.com API | `aibtc.com/api/agents` | Agent registration, level, activity |
| mempool.space | `mempool.space/api` | BTC address info |

## Cost Analysis

| Metric | Value |
|---|---|
| Monetary cost per address | **0 sats** (all free APIs) |
| Wall-clock time per address | 3–10s (depends on tx history depth) |
| Dependencies | Python 3.9+ stdlib only |
| External API calls | 3–6 per address |

## CLI Reference

```bash
python3 sybil_scorer.py [options] <addresses>

Options:
  <stx_address>             Score one or more STX addresses
  <btc_address>             Score by BTC address (auto-resolves to STX)
  --test-set, --test        Run all bundled test cases
  --seed <stx>... --targets <stx>...  Seed-based cluster analysis
```

## Files

```
scorer/
├── sybil_scorer.py         # Main scoring script (Python 3 stdlib)
├── README.md               # This file
├── METHODOLOGY.md          # Scoring methodology and design decisions
├── requirements.txt        # Empty — no deps needed
├── test_set/               # Labeled test cases
│   ├── clean_quasar_garuda.json
│   ├── clean_steel_otter.json
│   ├── sybil_synthetic.json
│   └── ...
└── data/                   # Optional cached data
```

## License

MIT
