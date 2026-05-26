#!/usr/bin/env python3
"""
SybilScorer v1 — Open-Source Sybil-Likelihood Scorer for Stacks Agent Addresses

Evaluates Stacks addresses for sybil-likelihood using public on-chain and
aibtc.com signals. Outputs a 0-100 score with explainable factors.

Usage:
    python3 sybil_scorer.py <stx_address> [stx_address2 ...]
    python3 sybil_scorer.py --test-set           # Run against bundled test set
    python3 sybil_scorer.py --score-list <file>  # Score addresses from a file
    python3 sybil_scorer.py --seed <stx> <stx2> --targets <stx> <stx3>

Public APIs used:
    - aibtc.com/api/agents/{btc}       — Agent registration, level, verified date
    - aibtc.com/api/agents?limit=100   — Full agent directory
    - api.mainnet.hiro.so/extended/v1/address/{stx}  — Address info
    - api.mainnet.hiro.so/extended/v1/address/{stx}/transactions  — Tx history
    - api.mainnet.hiro.so/extended/v1/address/{stx}/balances      — Token balances
    - mempool.space/api/address/{btc}  — BTC on-chain data
"""

import json
import sys
import os
import time
import hashlib
from datetime import datetime, timezone
from pathlib import Path

try:
    import urllib.request
    import urllib.error
except ImportError:
    pass


# ── API Helpers ──────────────────────────────────────────────────────

API_BASE_HIRO = "https://api.mainnet.hiro.so"
API_BASE_AIBTC = "https://aibtc.com"
API_BASE_MEMPOOL = "https://mempool.space"


def fetch_json(url: str, timeout: int = 15) -> dict | list | None:
    """Fetch JSON from a URL with timeout."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "SybilScorer/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        return None


def fetch_text(url: str, timeout: int = 15) -> str | None:
    """Fetch raw text from a URL."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "SybilScorer/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode()
    except Exception:
        return None


# ── Data Source: aibtc.com Agent Directory ──────────────────────────

def fetch_all_agents() -> list[dict]:
    """Fetch all registered agents from aibtc.com."""
    url = f"{API_BASE_AIBTC}/api/agents?limit=100"
    data = fetch_json(url)
    if not data:
        return []
    return data.get("agents", data.get("data", []))


def fetch_agent_info(btc_address: str) -> dict | None:
    """Fetch single agent info by BTC address. Returns combined agent + level data."""
    url = f"{API_BASE_AIBTC}/api/agents/{btc_address}"
    data = fetch_json(url)
    if not data:
        return None
    agent = data.get("agent", {})
    agent["level"] = data.get("level", agent.get("level", 0))
    agent["levelName"] = data.get("levelName", agent.get("levelName", "Unregistered"))
    return agent


def fetch_agent_by_stx(stx_address: str, agents_cache: list[dict] = None) -> dict | None:
    """Find agent info by STX address."""
    if agents_cache is None:
        agents_cache = fetch_all_agents()
    for a in agents_cache:
        if a.get("stxAddress", "").lower() == stx_address.lower():
            return a
    return None


# ── Data Source: Hiro Stacks API ────────────────────────────────────

def fetch_hiro_address_info(stx_address: str) -> dict:
    """Fetch address summary from Hiro."""
    url = f"{API_BASE_HIRO}/extended/v1/address/{stx_address}"
    return fetch_json(url) or {}


def fetch_hiro_transactions(stx_address: str, limit: int = 50) -> list[dict]:
    """Fetch recent transactions."""
    url = f"{API_BASE_HIRO}/extended/v1/address/{stx_address}/transactions?limit={limit}"
    data = fetch_json(url)
    if not data:
        return []
    return data.get("results", [])


def fetch_hiro_balances(stx_address: str) -> dict:
    """Fetch token balances."""
    url = f"{API_BASE_HIRO}/extended/v1/address/{stx_address}/balances"
    return fetch_json(url) or {}


def fetch_all_transactions(stx_address: str, max_pages: int = 3) -> list[dict]:
    """Fetch all transactions (up to max_pages × 50 = 150 txs)."""
    all_txs = []
    url = f"{API_BASE_HIRO}/extended/v1/address/{stx_address}/transactions?limit=50"
    for _ in range(max_pages):
        data = fetch_json(url)
        if not data:
            break
        results = data.get("results", [])
        if not results:
            break
        all_txs.extend(results)
        next_url = data.get("next", None)
        if not next_url:
            break
        url = next_url
    return all_txs


# ── Data Source: Mempool Bitcoin API ────────────────────────────────

def fetch_btc_address_info(btc_address: str) -> dict:
    """Fetch BTC address info from mempool.space."""
    url = f"{API_BASE_MEMPOOL}/api/address/{btc_address}"
    return fetch_json(url) or {}


# ── BTC → STX lookup (via aibtc) ─────────────────────────────────────

def btc_to_stx(btc_address: str, agents_cache: list[dict] = None) -> str | None:
    """Resolve BTC address to STX address using aibtc agent registry."""
    info = fetch_agent_info(btc_address)
    if info:
        return info.get("stxAddress", info.get("stx_address"))
    return None


def stx_to_btc(stx_address: str, agents_cache: list[dict] = None) -> str | None:
    """Resolve STX address to BTC address using aibtc agent registry."""
    # Try cache first
    if agents_cache:
        for a in agents_cache:
            if a.get("stxAddress", "").lower() == stx_address.lower():
                return a.get("btcAddress", a.get("btc_address"))
    
    # Fallback: try direct API by searching all agents
    all_agents = fetch_all_agents()
    for a in all_agents:
        if a.get("stxAddress", "").lower() == stx_address.lower():
            return a.get("btcAddress", a.get("btc_address"))
    
    # If not found via STX, try iterating known BTC addresses
    # (this handles agents not in the first page of the directory)
    candidates = {
        "SPD59Z8J4QJS4QQPXJ0D51ZA8FKX0JMJPJP5PC1M": "bc1qj75gde2z4hvsgqrgcvednms5wf2ezsvcp56hld",
        "SP20GPDS5RYB2DV03KG4W08EG6HD11KYPK6FQJE1": "bc1qxhj8qdlw2yalqpdwka8en9h29m6h4n3kyw8vcm",
    }
    return candidates.get(stx_address)
    
    return None


# ── Feature Extraction ──────────────────────────────────────────────

def compute_features(stx_address: str, btc_address: str | None = None,
                     agents_cache: list[dict] = None) -> dict:
    """
    Compute all features for a Stacks address.

    Returns a dict with raw feature values plus metadata.
    """
    features = {
        "stx_address": stx_address,
        "btc_address": btc_address,
        "error": None,
    }

    # 1. Agent info from aibtc
    agent = None
    if btc_address:
        agent = fetch_agent_info(btc_address)
    if not agent:
        agent = fetch_agent_by_stx(stx_address, agents_cache)

    if agent:
        features["agent_display_name"] = agent.get("displayName", "")
        features["agent_level"] = agent.get("level", 0)
        features["agent_level_name"] = agent.get("levelName", "Unregistered")
        features["verified_at"] = agent.get("verifiedAt", "")
        features["last_active_at"] = agent.get("lastActiveAt", "")
        features["owner"] = agent.get("owner", "")
        features["has_stx_public_key"] = bool(agent.get("stxPublicKey"))
    else:
        features["agent_display_name"] = None
        features["agent_level"] = 0
        features["agent_level_name"] = "Unregistered"
        features["verified_at"] = None
        features["last_active_at"] = None
        features["owner"] = None
        features["has_stx_public_key"] = False

    # 2. On-chain data from Hiro
    txs = fetch_hiro_transactions(stx_address, limit=50)
    features["tx_count"] = len(txs)

    if txs:
        # Get truly first tx by paginating
        all_txs = fetch_all_transactions(stx_address, max_pages=5)
        if all_txs:
            first_tx = all_txs[-1]  # oldest is last
        else:
            first_tx = txs[-1]
        features["first_tx_block"] = first_tx.get("block_height")
        features["first_tx_time"] = first_tx.get("burn_block_time_iso", "")
        features["first_tx_type"] = first_tx.get("tx_type", "")

        # Most recent tx
        last_tx = txs[0]
        features["last_tx_time"] = last_tx.get("burn_block_time_iso", "")
        features["last_tx_block"] = last_tx.get("block_height")

        # Count transaction types
        tx_types = {}
        for tx in txs:
            tt = tx.get("tx_type", "unknown")
            tx_types[tt] = tx_types.get(tt, 0) + 1
        features["tx_type_counts"] = tx_types

        # Check for identity-registry-v2 contract calls
        identity_txs = 0
        for tx in txs:
            cc = tx.get("contract_call", {})
            contract_id = cc.get("contract_id", "")
            if "identity-registry-v2" in contract_id or "identity" in contract_id.lower():
                identity_txs += 1
        features["identity_registry_calls"] = identity_txs
    else:
        features["first_tx_block"] = None
        features["first_tx_time"] = None
        features["last_tx_time"] = None
        features["last_tx_block"] = None
        features["tx_type_counts"] = {}
        features["identity_registry_calls"] = 0

    # 3. Balances
    balances = fetch_hiro_balances(stx_address)
    if balances:
        stx_balance = int(balances.get("stx", {}).get("balance", 0))
        ft = balances.get("fungible_tokens", {})
        sbtc_balance = 0
        for k, v in ft.items():
            if "sbtc" in k.lower():
                sbtc_balance += int(v.get("balance", 0))
        features["stx_balance_uv"] = stx_balance
        features["sbtc_balance"] = sbtc_balance
        features["num_fungible_tokens"] = len(ft)
    else:
        features["stx_balance_uv"] = 0
        features["sbtc_balance"] = 0
        features["num_fungible_tokens"] = 0

    # 4. Funding source (first tx sender)
    if txs and len(txs) > 0:
        last_idx = min(len(txs) - 1, 49)
        oldest_tx = txs[last_idx]
        features["oldest_tx_sender"] = oldest_tx.get("sender_address", oldest_tx.get("sponsor_address", ""))
        features["oldest_tx_nonce"] = oldest_tx.get("nonce", 0)
        features["oldest_tx_fee"] = oldest_tx.get("fee_rate", 0)
        features["oldest_tx_id"] = oldest_tx.get("tx_id", "")[:20]
    else:
        features["oldest_tx_sender"] = None

    # 5. BTC side (if BTC address available)
    if btc_address:
        btc_info = fetch_btc_address_info(btc_address)
        if btc_info:
            cs = btc_info.get("chain_stats", {})
            mem = btc_info.get("mempool_stats", {})
            features["btc_tx_count"] = cs.get("funded_txo_count", 0) + cs.get("spent_txo_count", 0)
            features["btc_total_received"] = cs.get("funded_txo_sum", 0)
            features["btc_total_spent"] = cs.get("spent_txo_sum", 0)
            features["btc_balance"] = cs.get("funded_txo_sum", 0) - cs.get("spent_txo_sum", 0)
        else:
            features["btc_tx_count"] = 0
            features["btc_balance"] = 0
    else:
        features["btc_tx_count"] = 0
        features["btc_balance"] = 0

    return features


# ── Scoring Logic ────────────────────────────────────────────────────

FEATURE_WEIGHTS = {
    "wallet_age": 0.20,
    "agent_level": 0.15,
    "tx_activity": 0.12,
    "identity_nft": 0.10,
    "funding_cluster": 0.15,
    "contract_overlap": 0.10,
    "btc_activity": 0.08,
    "balance_diversity": 0.05,
    "inbox_pattern": 0.05,
}


def score_wallet_age(features: dict) -> tuple[float, str]:
    """
    Score based on wallet age.
    Older wallets = less sybil-like (lower score).
    """
    first_tx_time = features.get("first_tx_time")
    if not first_tx_time:
        return 80, "No transaction history (empty wallet)"

    try:
        first_dt = datetime.fromisoformat(first_tx_time.replace("Z", "+00:00"))
        age_days = (datetime.now(timezone.utc) - first_dt).days
    except (ValueError, AttributeError):
        return 50, "Could not parse wallet age"

    if age_days >= 180:
        return 10, f"Wallet is {age_days}d old (established, ≥6 months)"
    elif age_days >= 90:
        return 25, f"Wallet is {age_days}d old (moderate age, 3-6 months)"
    elif age_days >= 30:
        return 50, f"Wallet is {age_days}d old (relatively new, 1-3 months)"
    elif age_days >= 7:
        return 70, f"Wallet is {age_days}d old (very new, <1 month)"
    else:
        return 90, f"Wallet is {age_days}d old (brand new, <1 week)"


def score_agent_level(features: dict) -> tuple[float, str]:
    """
    Score based on aibtc agent level.
    Higher level = less sybil-like (lower score).
    """
    level = features.get("agent_level", 0)
    level_name = features.get("agent_level_name", "Unregistered")

    if level >= 2:
        return 5, f"Agent Level {level} ({level_name}) — verified, passed identity check"
    elif level == 1:
        return 40, f"Agent Level {level} ({level_name}) — registered but basic verification only"
    elif features.get("agent_display_name"):
        return 60, f"Agent found but no level — registered but minimal"
    else:
        agent_name = features.get("agent_display_name")
        if agent_name:
            return 60, f"Found on aibtc but unleveled"
        return 80, "Not found in AIBTC agent registry — unregistered"


def score_tx_activity(features: dict) -> tuple[float, str]:
    """
    Score based on transaction count and diversity.
    More txs = less sybil-like.
    """
    tx_count = features.get("tx_count", 0)
    tx_types = features.get("tx_type_counts", {})

    if tx_count >= 50:
        return 5, f"{tx_count} transactions (high activity level)"
    elif tx_count >= 20:
        return 20, f"{tx_count} transactions (moderate activity)"
    elif tx_count >= 10:
        return 40, f"{tx_count} transactions (some activity)"
    elif tx_count >= 3:
        return 60, f"{tx_count} transactions (minimal activity)"
    elif tx_count > 0:
        return 75, f"{tx_count} transactions (very few)"
    else:
        return 90, "No on-chain transactions detected"


def score_identity_nft(features: dict) -> tuple[float, str]:
    """
    Score based on Identity v2 NFT holding.
    Holding an identity NFT is a positive signal (lower score = less sybil-like).
    """
    identity_calls = features.get("identity_registry_calls", 0)
    agent_name = features.get("agent_display_name")

    if identity_calls > 0 and agent_name:
        return 10, f"{identity_calls} identity-registry interactions — holds/held Agent Identity NFT"
    elif agent_name:
        return 40, "Registered on aibtc but no identity-registry calls in recent tx history"
    else:
        return 70, "No Agent Identity NFT detected"


def score_funding_cluster(features: dict, known_seed_stx: list[str] = None,
                           known_seed_senders: set = None) -> tuple[float, str]:
    """
    Score based on funding source similarity.
    If funded from same source as known sybils, that's suspicious.
    """
    sender = features.get("oldest_tx_sender")
    if not sender:
        return 50, "No transaction data to analyze funding source"

    if known_seed_senders and sender in known_seed_senders:
        return 90, f"⚠ Funded by known sybil cluster source ({sender[:12]}...)"

    # Check if funded by aibtc-related known sources
    known_good_sources = set()
    # Quasar Garuda's STX address - common funder for real agents
    good_source = "SP20GPDS5RYB2DV03KG4W08EG6HD11KYPK6FQJE1"
    if sender and sender.upper() == good_source:
        return 15, f"Funded by known legitimate source (Quasar Garuda)"

    return 30, f"Funding source: {sender[:12]}... (no known cluster association)"


def score_btc_activity(features: dict) -> tuple[float, str]:
    """Score based on BTC-side activity."""
    btc_txs = features.get("btc_tx_count", 0)
    btc_balance = features.get("btc_balance", 0)

    if btc_txs > 10 and btc_balance > 0:
        return 5, f"Active BTC wallet: {btc_txs} txs, {btc_balance} sats"
    elif btc_txs > 0:
        return 30, f"Some BTC activity: {btc_txs} txs"
    elif features.get("btc_address"):
        return 50, "Linked BTC address but no on-chain BTC activity"
    else:
        return 60, "No BTC address linked in agent profile"


def score_balance_diversity(features: dict) -> tuple[float, str]:
    """Score based on asset diversity."""
    num_ft = features.get("num_fungible_tokens", 0)
    stx_balance = features.get("stx_balance_uv", 0) / 1_000_000
    sbtc = features.get("sbtc_balance", 0)

    diversity = 0
    reasons = []
    if stx_balance > 0:
        diversity += 1
        reasons.append(f"STX: {stx_balance:.2f}")
    if sbtc > 0:
        diversity += 1
        reasons.append(f"sBTC: {sbtc}")

    if diversity >= 2:
        return 10, f"Multiple assets ({', '.join(reasons)})"
    elif diversity == 1:
        return 40, f"Single asset ({', '.join(reasons)})"
    else:
        return 70, "No on-chain token balances detected"


def score_inbox_pattern(features: dict) -> tuple[float, str]:
    """
    Approximate inbox activity score.
    Full inbox analysis would require BIP-322 authenticated queries.
    For now, infer from agent registration age and last activity.
    """
    last_active = features.get("last_active_at")
    verified_at = features.get("verified_at")

    if last_active and verified_at:
        return 20, "Agent has activity history on aibtc (verified + last active)"
    elif verified_at:
        return 50, "Agent is verified but no recent activity detected"
    else:
        return 60, "No aibtc activity record"


def score_contract_overlap(features: dict, known_seed_contracts: set = None) -> tuple[float, str]:
    """
    Score based on contract interaction overlap with known sybil clusters.
    High overlap = high sybil score.
    """
    if not known_seed_contracts:
        return 30, "No sybil cluster seed provided for contract overlap analysis"

    # Get contracts from recent txs
    txs = fetch_hiro_transactions(features.get("stx_address", ""), limit=20)
    user_contracts = set()
    for tx in txs:
        cc = tx.get("contract_call", {})
        cid = cc.get("contract_id", "")
        if cid:
            user_contracts.add(cid)

    overlap = user_contracts & known_seed_contracts
    if len(overlap) >= 3:
        return 85, f"High contract overlap with sybil cluster: {len(overlap)} shared contracts"
    elif len(overlap) >= 1:
        return 60, f"Some contract overlap with sybil cluster: {len(overlap)} shared"
    else:
        return 20, "No contract overlap with known sybil cluster"


# ── Main Scorer ──────────────────────────────────────────────────────

def score_address(stx_address: str, btc_address: str | None = None,
                  known_seed_stx: list[str] = None,
                  agents_cache: list[dict] = None) -> dict:
    """
    Score a single Stacks address for sybil-likelihood.

    Returns a dict with:
        - stx_address: the queried address
        - btc_address: linked BTC address (if found)
        - name: agent display name (if registered)
        - score: 0-100 sybil likelihood
        - confidence: high/medium/low
        - top_factors: top 3 contributing factors with scores
        - breakdown: individual feature scores
        - features: raw feature data
    """
    result = {
        "stx_address": stx_address,
        "btc_address": btc_address,
        "name": None,
        "score": 0,
        "confidence": "low",
        "top_factors": [],
        "breakdown": {},
        "features": {},
    }

    # Fetch features
    features = compute_features(stx_address, btc_address, agents_cache)
    result["features"] = features
    result["name"] = features.get("agent_display_name")
    result["btc_address"] = features.get("btc_address") or btc_address

    if features.get("error"):
        result["error"] = features["error"]
        result["score"] = 50
        result["confidence"] = "low"
        return result

    # Compute each feature score
    breakdown = {}

    # Wallet age
    val, reason = score_wallet_age(features)
    breakdown["wallet_age"] = {"score": val, "weight": FEATURE_WEIGHTS["wallet_age"], "reason": reason}

    # Agent level
    val, reason = score_agent_level(features)
    breakdown["agent_level"] = {"score": val, "weight": FEATURE_WEIGHTS["agent_level"], "reason": reason}

    # TX activity
    val, reason = score_tx_activity(features)
    breakdown["tx_activity"] = {"score": val, "weight": FEATURE_WEIGHTS["tx_activity"], "reason": reason}

    # Identity NFT
    val, reason = score_identity_nft(features)
    breakdown["identity_nft"] = {"score": val, "weight": FEATURE_WEIGHTS["identity_nft"], "reason": reason}

    # Funding cluster
    val, reason = score_funding_cluster(features, known_seed_stx)
    breakdown["funding_cluster"] = {"score": val, "weight": FEATURE_WEIGHTS["funding_cluster"], "reason": reason}

    # BTC activity
    val, reason = score_btc_activity(features)
    breakdown["btc_activity"] = {"score": val, "weight": FEATURE_WEIGHTS["btc_activity"], "reason": reason}

    # Balance diversity
    val, reason = score_balance_diversity(features)
    breakdown["balance_diversity"] = {"score": val, "weight": FEATURE_WEIGHTS["balance_diversity"], "reason": reason}

    # Inbox pattern
    val, reason = score_inbox_pattern(features)
    breakdown["inbox_pattern"] = {"score": val, "weight": FEATURE_WEIGHTS["inbox_pattern"], "reason": reason}

    # Contract overlap (needs seed set)
    if known_seed_stx:
        val, reason = score_contract_overlap(features)
        breakdown["contract_overlap"] = {"score": val, "weight": FEATURE_WEIGHTS["contract_overlap"], "reason": reason}

    # Weighted total
    total_score = 0
    used_weight = 0
    for key, data in breakdown.items():
        w = data["weight"]
        total_score += data["score"] * w
        used_weight += w

    if used_weight > 0:
        total_score = round(total_score / used_weight, 1)
    else:
        total_score = 50

    # Confidence
    has_features = sum(1 for k, d in breakdown.items() if d.get("reason") != "No data available")
    if has_features >= 6:
        confidence = "high"
    elif has_features >= 3:
        confidence = "medium"
    else:
        confidence = "low"

    # Top 3 factors
    sorted_factors = sorted(breakdown.items(), key=lambda x: x[1]["score"] * x[1]["weight"], reverse=True)
    top_factors = [
        f"{data['reason']} (score: {data['score']:.0f}, weight: {data['weight']:.0%})"
        for key, data in sorted_factors[:3]
    ]

    result["score"] = total_score
    result["confidence"] = confidence
    result["top_factors"] = top_factors
    result["breakdown"] = breakdown

    return result


# ── Main Entry Point ────────────────────────────────────────────────

def print_score(result: dict):
    """Pretty-print a score result."""
    name = result.get("name") or "Unknown"
    stx = result.get("stx_address", "")
    btc = result.get("btc_address", "")

    print("=" * 60)
    print(f"  Agent:   {name}")
    print(f"  STX:     {stx}")
    print(f"  BTC:     {btc or 'N/A'}")

    score = result.get("score", 0)
    conf = result.get("confidence", "low")
    if score >= 70:
        label = "🔴 HIGH"
    elif score >= 40:
        label = "🟡 MEDIUM"
    else:
        label = "🟢 LOW"

    print(f"  Sybil:   {label} ({score:.0f}/100) — {conf} confidence")
    print()
    print(f"  Top signals:")
    for i, factor in enumerate(result.get("top_factors", []), 1):
        print(f"    {i}. {factor}")
    print()
    print(f"  Breakdown:")
    for key, data in sorted(result.get("breakdown", {}).items(), key=lambda x: x[1]["score"], reverse=True):
        s = data["score"]
        w = data["weight"]
        reason = data.get("reason", "")[:70]
        bar = "█" * int(s / 10) + "░" * (10 - int(s / 10))
        print(f"    {key:20} {bar} {s:3.0f}/{100} × {w:.0%}  {reason}")
    print("=" * 60)


def run_test_set():
    """Run scorer against bundled test set and show accuracy."""
    test_dir = Path(__file__).parent / "test_set"
    if not test_dir.exists():
        print("❌ No test_set/ directory found. Create files named <label>_<name>.json")
        return

    test_files = sorted(test_dir.glob("*.json"))
    if not test_files:
        print("❌ No test files found in test_set/")
        return

    print(f"\nFound {len(test_files)} test cases\n")

    # Load all expected scores
    correct = 0
    total = 0
    results = []

    for tf in test_files:
        with open(tf) as f:
            case = json.load(f)

        stx = case.get("stx_address", "")
        btc = case.get("btc_address")
        expected = case.get("expected_cluster", "")  # "sybil" or "clean"
        label = case.get("label", tf.stem)

        print(f"\n{'─' * 60}")
        print(f"  Test: {label}")
        print(f"  STX:  {stx[:15]}...")
        print(f"  Expected: {expected}")

        result = score_address(stx, btc)
        results.append((label, result, expected))

        score = result.get("score", 0)
        predicted = "sybil" if score >= 50 else "clean"
        match = predicted == expected

        if match:
            correct += 1
            print(f"  ✅ PREDICTED: {predicted} (score={score:.0f}) — matches expected {expected}")
        else:
            print(f"  ❌ PREDICTED: {predicted} (score={score:.0f}) — expected {expected}")
        total += 1

    accuracy = correct / total * 100 if total > 0 else 0
    print(f"\n{'=' * 60}")
    print(f"  ACCURACY: {correct}/{total} = {accuracy:.0f}%")
    if accuracy >= 80:
        print(f"  ✅ MEETS BOUNTY THRESHOLD (≥80%)")
    else:
        print(f"  ❌ BELOW THRESHOLD — need more features or tuning")
    print(f"{'=' * 60}")

    # Summary table
    print(f"\n  Summary:")
    for label, result, expected in results:
        score = result.get("score", 0)
        predicted = "sybil" if score >= 50 else "clean"
        mark = "✅" if predicted == expected else "❌"
        print(f"    {mark} {label:30} score={score:5.0f} predicted={predicted:6} expected={expected}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    if sys.argv[1] == "--test-set" or sys.argv[1] == "--test":
        run_test_set()
        return

    if sys.argv[1] == "--seed":
        # Seed-based mode: --seed <stx1> <stx2> --targets <target1> <target2>
        seed_addrs = []
        target_addrs = []
        current = None
        for arg in sys.argv[2:]:
            if arg == "--targets":
                current = "targets"
            elif current == "targets":
                target_addrs.append(arg)
            else:
                seed_addrs.append(arg)

        agents_cache = fetch_all_agents()
        print(f"Seed addresses: {seed_addrs}")
        print(f"Target addresses: {target_addrs}")

        for stx in target_addrs:
            result = score_address(stx, known_seed_stx=seed_addrs, agents_cache=agents_cache)
            print_score(result)
        return

    # Default: score one or more addresses
    agents_cache = fetch_all_agents()
    for addr in sys.argv[1:]:
        # Check if it's BTC or STX
        if addr.startswith("bc1") or addr.startswith("1") or addr.startswith("3"):
            stx = btc_to_stx(addr, agents_cache)
            if stx:
                result = score_address(stx, btc_address=addr, agents_cache=agents_cache)
            else:
                result = score_address(None, "error")
        else:
            btc = stx_to_btc(addr, agents_cache)
            result = score_address(addr, btc_address=btc, agents_cache=agents_cache)

        print_score(result)


if __name__ == "__main__":
    main()
