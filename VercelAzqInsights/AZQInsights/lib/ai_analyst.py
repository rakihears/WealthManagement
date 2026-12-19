"""
Dual-Mode AI Options & Market Analyst for AZQInsights.

Supports:
1. Local Models: Ollama (http://127.0.0.1:11434) or any OpenAI-compatible local server.
2. Provider API-Key Models: OpenAI, Google Gemini, Anthropic, Groq, OpenRouter.

Strictly analytical / view-only (zero live order execution).
API keys are used in-memory per request or read from environment variables and
are never persisted to disk.
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

import httpx

SYSTEM_PROMPT = (
    "You are an institutional Indian derivatives (NSE F&O) analyst. "
    "Analyze the live Option Chain, PE-CE OI Difference, PCR, Max Pain, IV, Greeks, "
    "and Futures data provided. Give a concise, structured read-only market brief: "
    "1) Market Bias & Sentiment, 2) Key Support / Resistance OI Walls, "
    "3) Volatility & Greeks Observation, 4) Risk Notes. "
    "Do NOT recommend or initiate any live order execution."
)

PROVIDER_DEFAULTS: Dict[str, Dict[str, str]] = {
    "ollama": {"url": "http://127.0.0.1:11434/api/chat", "model": "llama3.2", "env": ""},
    "local_openai": {"url": "http://127.0.0.1:1234/v1/chat/completions", "model": "local-model", "env": ""},
    "openai": {"url": "https://api.openai.com/v1/chat/completions", "model": "gpt-4o-mini", "env": "OPENAI_API_KEY"},
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", "model": "gemini-2.5-flash", "env": "GEMINI_API_KEY"},
    "anthropic": {"url": "https://api.anthropic.com/v1/messages", "model": "claude-3-5-sonnet-latest", "env": "ANTHROPIC_API_KEY"},
    "groq": {"url": "https://api.groq.com/openai/v1/chat/completions", "model": "llama-3.3-70b-versatile", "env": "GROQ_API_KEY"},
    "openrouter": {"url": "https://openrouter.ai/api/v1/chat/completions", "model": "openai/gpt-4o-mini", "env": "OPENROUTER_API_KEY"},
}


async def discover_local_models(ollama_url: str = "http://127.0.0.1:11434") -> Dict[str, Any]:
    """Probe local Ollama instance for installed models."""
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(f"{ollama_url.rstrip('/')}/api/tags")
            resp.raise_for_status()
            models = [m.get("name") for m in resp.json().get("models", []) if m.get("name")]
            return {"ollama_running": True, "models": models, "providers": list(PROVIDER_DEFAULTS.keys())}
    except Exception as exc:
        return {"ollama_running": False, "models": [], "error": str(exc), "providers": list(PROVIDER_DEFAULTS.keys())}


def build_market_prompt(chain: Dict[str, Any], user_question: str = "") -> str:
    rows = chain.get("rows", [])
    top_ce = max(rows, key=lambda r: r.get("ce_oi", 0), default={})
    top_pe = max(rows, key=lambda r: r.get("pe_oi", 0), default={})
    latest_pe_ce = (chain.get("pe_ce_series") or [{}])[0]

    lines = [
        f"Underlying: {chain.get('underlying')} | Source: {chain.get('source')}",
        f"Spot: {chain.get('spot_price')} | ATM: {chain.get('atm_strike')} | Synthetic Future: {chain.get('synthetic_future')}",
        f"Total CE OI: {chain.get('summary', {}).get('total_ce_oi')} | Total PE OI: {chain.get('summary', {}).get('total_pe_oi')} | PCR: {chain.get('summary', {}).get('pcr')}",
        f"Max Pain: {chain.get('max_pain_strike')} | ATM Straddle: {chain.get('atm_straddle_premium')}",
        f"Resistance (Max CE OI): {top_ce.get('strike')} ({top_ce.get('ce_oi')}) | Support (Max PE OI): {top_pe.get('strike')} ({top_pe.get('pe_oi')})",
        f"Latest PE-CE OI Diff: {latest_pe_ce.get('pe_ce_oi_diff')} | PE-CE Chg: {latest_pe_ce.get('pe_ce_oi_chg')} | Sentiment: {latest_pe_ce.get('sentiment')}",
        "Top Strikes Snapshot (Strike | CE OI | PE OI | IV | CE LTP | PE LTP):",
    ]
    for r in rows[:9]:
        lines.append(
            f"  {r.get('strike')} | CE_OI={r.get('ce_oi')} | PE_OI={r.get('pe_oi')} | IV={r.get('iv')}% | CE={r.get('ce_ltp')} | PE={r.get('pe_ltp')}"
        )
    if user_question.strip():
        lines.append(f"\nUser Focus Question: {user_question.strip()}")
    return "\n".join(lines)


async def run_ai_analysis(
    provider: str,
    chain: Dict[str, Any],
    model: str = "",
    api_key: str = "",
    local_url: str = "",
    user_question: str = "",
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> Dict[str, Any]:
    """Execute read-only AI analysis via a local model or API-key provider."""
    prov = provider.lower().strip()
    if prov not in PROVIDER_DEFAULTS:
        raise ValueError(f"Unsupported provider '{provider}'. Choose from: {', '.join(PROVIDER_DEFAULTS)}")

    cfg = PROVIDER_DEFAULTS[prov]
    chosen_model = model.strip() or cfg["model"]
    prompt_text = build_market_prompt(chain, user_question=user_question)
    key = api_key.strip() or (os.getenv(cfg["env"], "") if cfg["env"] else "")

    if cfg["env"] and not key:
        raise PermissionError(f"Missing API key for '{prov}'. Provide api_key or set {cfg['env']}.")

    async with httpx.AsyncClient(timeout=45.0, transport=transport) as client:
        if prov == "ollama":
            url = f"{(local_url or 'http://127.0.0.1:11434').rstrip('/')}/api/chat"
            resp = await client.post(
                url,
                json={
                    "model": chosen_model,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt_text},
                    ],
                },
            )
            resp.raise_for_status()
            text = resp.json().get("message", {}).get("content", "")
        elif prov == "gemini":
            url = cfg["url"].format(model=chosen_model)
            resp = await client.post(
                url,
                params={"key": key},
                json={
                    "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": [{"parts": [{"text": prompt_text}]}],
                },
            )
            resp.raise_for_status()
            cands = resp.json().get("candidates", [])
            text = cands[0]["content"]["parts"][0]["text"] if cands else ""
        elif prov == "anthropic":
            resp = await client.post(
                cfg["url"],
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": chosen_model,
                    "max_tokens": 900,
                    "system": SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": prompt_text}],
                },
            )
            resp.raise_for_status()
            blocks = resp.json().get("content", [])
            text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        else:
            # OpenAI / Groq / OpenRouter / local_openai
            url = local_url.strip() if (prov == "local_openai" and local_url.strip()) else cfg["url"]
            headers = {"Content-Type": "application/json"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": chosen_model,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt_text},
                    ],
                    "temperature": 0.2,
                },
            )
            resp.raise_for_status()
            choices = resp.json().get("choices", [])
            text = choices[0]["message"]["content"] if choices else ""

    return {
        "provider": prov,
        "model": chosen_model,
        "underlying": chain.get("underlying"),
        "source": chain.get("source"),
        "analysis": text.strip(),
    }
