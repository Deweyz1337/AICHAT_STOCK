# Free-Tier LLM Backend: Model Analysis & Integration Guide

> **Backend:** `https://nick-claw1.tail69eb28.ts.net:8443/v1` (OpenRouter proxy via Tailscale)  
> **Tested:** 2026-07-08 ~ 2026-07-09 ICT  
> **Last Updated:** 2026-07-09  
> **Purpose:** Evaluate 4 free-tier models for TradingAgents free-tier user plan  
> **Models Tested:** `oc/nemotron-3-ultra-free`, `oc/hy3-free`, `oc/mimo-v2.5-free`, `oc/deepseek-v4-flash-free`

---

## Table of Contents

- [1. Executive Summary](#1-executive-summary)
- [2. Model Classification](#2-model-classification)
- [3. Token Budget & Capacity Analysis](#3-token-budget--capacity-analysis)
- [4. Latency Profile](#4-latency-profile)
- [5. Trading Analysis Quality](#5-trading-analysis-quality)
- [6. Multi-turn Conversation](#6-multi-turn-conversation)
- [7. Streaming Support](#7-streaming-support)
- [8. Quirks & Edge Cases](#8-quirks--edge-cases)
- [9. Integration Guide](#9-integration-guide)
- [10. Final Verdict & Recommendations](#10-final-verdict--recommendations)

---

## 1. Executive Summary

| Model | Type | Avg Latency | Stability | Trading Quality | Verdict |
|-------|------|------------|-----------|-----------------|---------|
| `oc/hy3-free` | Standard | 2.62s | Excellent | Good (554 chars) | **PRIMARY** |
| `oc/deepseek-v4-flash-free` | Reasoning | 2.43s | Excellent | Good (418 chars) | **SECONDARY** |
| `oc/mimo-v2.5-free` | Reasoning | 3.73s | Moderate | Best (518 chars) | **TERTIARY** |
| `oc/nemotron-3-ultra-free` | Reasoning | 7.61s | Poor | Failed (0 chars) | **AVOID** |

**Key finding:** 3 out of 4 models are **reasoning models** that consume tokens internally for chain-of-thought before producing visible content. If `max_tokens` is set too low, these models return **empty content**.

---

## 2. Model Classification

### 2.1 Reasoning vs Standard Models

| Model | Type | Response Content Field | Reasoning Field | Reasoning Token Cost |
|-------|------|----------------------|-----------------|---------------------|
| `oc/nemotron-3-ultra-free` | **Reasoning** | `message.content` | `message.reasoning` | ~10 tokens (low) |
| `oc/hy3-free` | **Standard** | `message.content` | _(none)_ | 0 tokens |
| `oc/mimo-v2.5-free` | **Reasoning** | `message.content` | `message.reasoning` | ~100-157 tokens (high) |
| `oc/deepseek-v4-flash-free` | **Reasoning** | `message.content` | `message.reasoning_content` | ~196-367 tokens (very high) |

### 2.2 Actual Model IDs (from API response)

The models are proxied through OpenRouter. Actual model names returned in responses:

| Request Model | Actual `model` in Response | Provider |
|---------------|---------------------------|----------|
| `oc/nemotron-3-ultra-free` | `nemotron-3-ultra-free` | NVIDIA (via OpenRouter) |
| `oc/hy3-free` | `tencent/Hy3` | Tencent |
| `oc/mimo-v2.5-free` | `mimo-v2.5-free` | Xiaomi |
| `oc/deepseek-v4-flash-free` | `deepseek-v4-flash-free` | DeepSeek |

### 2.3 Important: Reasoning Field Name Differs

```
nemotron-3-ultra  → message.reasoning
mimo-v2.5         → message.reasoning
deepseek-v4-flash → message.reasoning_content   ← DIFFERENT!
hy3               → (no reasoning field)
```

Your content extraction code **must check both field names**.

---

## 3. Token Budget & Capacity Analysis

### 3.0 Max Token Capacity (Context Window & Output Limits)

#### Specs from OpenRouter (Web Research)

| Model | Context Window | Max Output (spec) | Source |
|-------|---------------|-------------------|--------|
| `oc/nemotron-3-ultra-free` | **1,000,000** tokens | **65,536** tokens | OpenRouter docs |
| `oc/hy3-free` | **262,144** tokens | _(not documented)_ | OpenRouter docs |
| `oc/mimo-v2.5-free` | **1,048,576** tokens | _(not documented)_ | OpenRouter docs |
| `oc/deepseek-v4-flash-free` | **1,048,576** tokens | _(not documented)_ | OpenRouter docs |

#### Backend Probe: `max_tokens` Acceptance Test

Tested by sending `max_tokens` values from 1K to 200K with a simple prompt ("Reply with exactly: OK"):

| Model | 1K | 4K | 8K | 16K | 32K | 65K | 131K | 200K |
|-------|:--:|:--:|:--:|:---:|:---:|:---:|:----:|:----:|
| `nemotron-3-ultra` | TIMEOUT | - | - | - | - | - | - | - |
| `hy3` | OK | OK | OK | OK | OK | OK | OK | **OK** |
| `mimo-v2.5` | OK | OK | OK | OK | OK | OK | OK | **OK** |
| `deepseek-v4-flash` | OK | OK | OK | OK | OK | OK | OK | **OK** |

> **Backend accepts `max_tokens` up to at least 200,000** for hy3, mimo, and deepseek. No hard rejection encountered.

#### Actual Long Output Test (max_tokens=8192, complex prompt)

Prompt: "List top 30 HOSE stocks with descriptions + 500-word market outlook"

| Model | Result | Time | Completion Tokens | Content Chars | Reasoning Tokens |
|-------|--------|------|-------------------|---------------|------------------|
| `nemotron-3-ultra` | **TIMEOUT** (120s) | - | - | - | - |
| `hy3` | **TIMEOUT** (120s) | - | - | - | - |
| `mimo-v2.5` | **SUCCESS** | 28.8s | 2,163 | **9,079 chars** | 222 |
| `deepseek-v4-flash` | **TIMEOUT** (120s) | - | - | - | - |

> [!IMPORTANT]
> **Only `mimo-v2.5-free` reliably generates long content!**
> - Generated 9,079 chars (2,163 tokens) in 28.8s with a structured table + analysis
> - Other models timed out at 120s on the same prompt
> - For long-form agent output, mimo-v2.5 is the best choice despite being ranked #3 for simple tasks

> [!WARNING]
> **Timeout ≠ Token limit rejection.** The backend *accepts* high `max_tokens` values but the free-tier models may hit provider-side rate limits or generation time limits on long outputs. Set your HTTP client timeout to **180-300s** for long-form tasks.

#### Practical Max Output Recommendations

| Model | Safe max_tokens | Practical Max Output | Notes |
|-------|----------------|---------------------|-------|
| `oc/nemotron-3-ultra-free` | ≤2,000 | ~500 content tokens | Unreliable, frequent timeouts |
| `oc/hy3-free` | ≤4,000 | ~2,000 content tokens | Times out on very long generation |
| `oc/mimo-v2.5-free` | **≤16,000** | **~8,000+ content tokens** | Best for long content (28s for 2K tokens) |
| `oc/deepseek-v4-flash-free` | ≤4,000 | ~2,000 content tokens | High reasoning overhead, may timeout |

### 3.1 The Critical Trap

For reasoning models, `max_tokens` is shared between reasoning and content:

```
max_tokens = reasoning_tokens + content_tokens
```

If reasoning consumes all tokens → **content is empty/null**.

### 3.2 Observed Token Distribution

| Model | @max_tokens=50 | @max_tokens=500 | Analysis |
|-------|---------------|-----------------|----------|
| **nemotron-3-ultra** | 10R + 11C → content OK | 10R + 11C → same | Low reasoning overhead |
| **hy3** | 0R + 3C → content OK | 0R + 3C → same | No reasoning overhead |
| **mimo-v2.5** | 28-49R + 0C → **NO content** | 103R + 26C → content OK | Needs ≥200 tokens for content |
| **deepseek-v4-flash** | 50R + 0C → **NO content** | 367R + 3C → content OK | Needs ≥400 tokens for content |

> **R** = reasoning tokens, **C** = content tokens

### 3.3 Prompt Token Overhead

All models report ~2000+ prompt tokens for even simple messages. This is the **system prompt injected by the OpenRouter proxy layer**. Factor this into rate-limit and cost calculations.

| Model | Prompt Tokens (simple "hello") |
|-------|-------------------------------|
| nemotron-3-ultra | 2,022 |
| hy3 | 2,021 |
| mimo-v2.5 | 2,253 |
| deepseek-v4-flash | 2,089 |

### 3.4 Recommended Token Budgets

| Model | Simple Q&A | Trading Analysis | Long Report / Agent Task | HTTP Timeout |
|-------|-----------|-----------------|------------------------|--------------|
| `oc/hy3-free` | 300 | 800 | 2,000 | 60s |
| `oc/mimo-v2.5-free` | 500 | 2,000 | **8,000-16,000** | **180s** |
| `oc/deepseek-v4-flash-free` | 500 | 2,000 | 4,000 | 120s |
| `oc/nemotron-3-ultra-free` | _(avoid)_ | _(avoid)_ | _(avoid)_ | - |

---

## 4. Latency Profile

### 4.1 Non-Streaming Latency (3 calls per model, max_tokens=50)

| Model | Avg | Min | Max | Spread | Stability Grade |
|-------|-----|-----|-----|--------|----------------|
| `oc/deepseek-v4-flash-free` | **2.43s** | 2.35s | 2.56s | 0.21s | **A+ (Excellent)** |
| `oc/hy3-free` | **2.62s** | 2.45s | 2.79s | 0.34s | **A+ (Excellent)** |
| `oc/mimo-v2.5-free` | 3.73s | 2.52s | 5.91s | 3.38s | **B (Moderate)** |
| `oc/nemotron-3-ultra-free` | 7.61s | 2.82s | **16.62s** | **13.79s** | **D (Poor)** |

### 4.2 Cold-Start Issue (Nemotron)

Nemotron exhibits severe **cold-start latency**: first call takes 15-18s, subsequent calls 2-3s. This is likely model loading/queueing on the provider side.

**Impact for Trading Agents:** The first API call in a user session may time out if using Nemotron. Not acceptable for a responsive trading agent UX.

### 4.3 Latency vs Token Budget

Higher `max_tokens` increases latency for reasoning models (more time spent thinking):

| Model | @50 tokens | @500 tokens | @1000 tokens |
|-------|-----------|-------------|-------------|
| hy3 | 2.4s | 2.4s | 3.3s |
| mimo-v2.5 | 2.9s | 6.0s | 7.7s |
| deepseek-v4-flash | 2.2s | 6.3s | 5.1s |
| nemotron-3-ultra | 15.9s | 36.1s | 1.2s (empty!) |

---

## 5. Trading Analysis Quality

### 5.1 Test Prompt

```
System: "You are a concise financial analyst for Vietnam stock market."
User: "Analyze VNM (Vinamilk) stock briefly: key strengths, risks, and your outlook in 3-4 sentences."
```

### 5.2 Results (max_tokens=1000)

#### oc/hy3-free — 554 chars, 3.34s
> VNM's key strengths lie in its dominant brand, extensive distribution network, and stable cash flows with consistent dividends...

**Assessment:** Concise, hits key points, good for quick summaries.

#### oc/mimo-v2.5-free — 518 chars, 7.74s (157 reasoning tokens)
> **VNM (Vinamilk) Analysis:**  
> - **Strengths:** Market leader in Vietnam's dairy sector with strong brand loyalty, extensive distribution network...  
> - **Risks:** Intensifying competition (local/foreign), potential margin pressure from rising input costs...  
> - **Outlook:** Steady growth expected from domestic demand and product diversification...

**Assessment:** Best structured output with clear categories. Shows reasoning model advantage for analysis tasks.

#### oc/deepseek-v4-flash-free — 418 chars, 5.11s (196 reasoning tokens)
> VNM benefits from its dominant market share, strong brand recognition, and high dividend yield, offering stability amid market volatility...

**Assessment:** Solid analysis, concise. Good balance of quality vs speed.

#### oc/nemotron-3-ultra-free — 0 chars, 1.23s ⚠️
> _(empty response)_

**Assessment:** FAILED. Returned empty content even with max_tokens=1000. Unreliable for production use.

---

## 6. Multi-turn Conversation

### 6.1 Test Setup

```
System: "You are a helpful trading assistant."
User: "What is RSI?"
Assistant: "RSI (Relative Strength Index) is a momentum oscillator..."
User: "What RSI value signals oversold?"
```

### 6.2 Results

| Model | Context Aware | Response Quality | Latency |
|-------|--------------|-----------------|---------|
| nemotron-3-ultra | ✅ Mentions "30" | Detailed with bullet points | 18.64s |
| hy3 | ✅ Mentions "30" | Clear, mentions strong downtrend caveat | 7.32s |
| mimo-v2.5 | ✅ Mentions "30" | Structured with classic/variation levels | 7.41s |
| deepseek-v4-flash | ✅ Mentions "30" | Concise, accurate | 7.07s |

**Conclusion:** All 4 models handle multi-turn conversation correctly. Context from previous messages is preserved.

---

## 7. Streaming Support

### 7.1 SSE Streaming Analysis (stream=true, max_tokens=500)

All models support Server-Sent Events (SSE) streaming format.

| Model | TTFB | Total Chunks | Content Extracted | Notes |
|-------|------|-------------|-------------------|-------|
| deepseek-v4-flash | 1.30s | 504 | ⚠️ Empty | Reasoning only in streaming |
| nemotron-3-ultra | 1.37s | 23 | ✅ Yes | 47 OPENROUTER PROCESSING heartbeats |
| mimo-v2.5 | 1.60s | 53 | ✅ Yes | Works well |
| hy3 | 2.05s | 5 | ✅ Yes | Few large chunks |

### 7.2 Streaming Quirks

1. **OPENROUTER PROCESSING heartbeats:** Nemotron sends many SSE comments (`: OPENROUTER PROCESSING`) during queueing. Your SSE parser must ignore lines starting with `:`.

2. **DeepSeek streaming content issue:** In streaming mode, DeepSeek puts all output into `delta.reasoning_content` with empty `delta.content`. You may need to extract reasoning content and display it, or use non-streaming mode.

3. **SSE Format:**
   ```
   : OPENROUTER PROCESSING          ← Ignore (comment)
   
   data: {"id":"...","choices":[{"delta":{"content":"Hello"}}]}
   
   data: {"id":"...","choices":[{"delta":{"content":"!"}}]}
   
   data: [DONE]                      ← End of stream
   ```

---

## 8. Quirks & Edge Cases

### 8.1 MiMo Defaults to Chinese

When asked "Say hello" without language specification, MiMo responds in Chinese:
```
你好！我是MiMo，很高兴认识你，有什么我可以帮助你的吗？😊
```

**Fix:** Always include language instruction in system prompt:
```json
{"role": "system", "content": "You are a trading assistant. Always respond in English."}
```

### 8.2 Nemotron Empty Responses

Nemotron intermittently returns empty content even with adequate `max_tokens`. This happened on both:
- Trading analysis prompt (max_tokens=1000) → 0 chars
- Simple hello (first call, max_tokens=50) → content OK but 15.9s latency

**Root cause:** Likely related to provider-side queueing or rate limiting on free-tier.

### 8.3 High Prompt Token Overhead

All models consume ~2000 prompt tokens due to OpenRouter's injected system prompt. For trading agents with long conversation histories, this means:
- Effective context window is reduced by ~2000 tokens
- Cost/rate calculations must account for this overhead

### 8.4 Models Not Listed in /v1/models

None of the 4 models appear in the `/v1/models` endpoint (which lists 150 models). They work via **dynamic routing** on the OpenRouter proxy. This means:
- You cannot programmatically verify model availability
- Must handle model-not-found errors gracefully

---

## 9. Integration Guide

### 9.1 Model Router Configuration

```python
FREE_TIER_MODEL_CONFIG = {
    "oc/hy3-free": {
        "type": "standard",
        "max_tokens": {
            "simple": 200,
            "analysis": 500,
            "agent": 800,
        },
        "reasoning_field": None,
        "priority": 1,
        "notes": "Best for: fast, reliable, no wasted tokens",
    },
    "oc/deepseek-v4-flash-free": {
        "type": "reasoning",
        "max_tokens": {
            "simple": 500,
            "analysis": 1500,
            "agent": 2000,
        },
        "reasoning_field": "reasoning_content",
        "priority": 2,
        "notes": "Best for: deep analysis, most stable latency",
    },
    "oc/mimo-v2.5-free": {
        "type": "reasoning",
        "max_tokens": {
            "simple": 500,
            "analysis": 1000,
            "agent": 1500,
        },
        "reasoning_field": "reasoning",
        "priority": 3,
        "notes": "Good quality, needs explicit language in system prompt",
    },
    "oc/nemotron-3-ultra-free": {
        "type": "reasoning",
        "max_tokens": {
            "simple": 500,
            "analysis": 1500,
            "agent": 2000,
        },
        "reasoning_field": "reasoning",
        "priority": 4,  # Fallback only
        "notes": "CAUTION: cold-start 15-18s, intermittent empty responses",
    },
}
```

### 9.2 Content Extraction Helper

```python
def extract_llm_content(response_json: dict) -> tuple[str, str]:
    """
    Extract (content, reasoning) from API response.
    Handles different reasoning field names across models.
    
    Returns:
        content: The visible response text
        reasoning: The model's chain-of-thought (for logging/debug)
    """
    msg = response_json["choices"][0]["message"]
    content = msg.get("content") or ""
    
    # Different models use different reasoning field names
    reasoning = (
        msg.get("reasoning")          # nemotron, mimo
        or msg.get("reasoning_content")  # deepseek
        or ""
    )
    
    return content.strip(), reasoning.strip()
```

### 9.3 Streaming Content Extraction

```python
def extract_streaming_chunk(chunk: dict) -> tuple[str, str]:
    """Extract (content_delta, reasoning_delta) from SSE chunk."""
    if not chunk.get("choices"):
        return "", ""
    
    delta = chunk["choices"][0].get("delta", {})
    content = delta.get("content") or ""
    reasoning = (
        delta.get("reasoning")
        or delta.get("reasoning_content")
        or ""
    )
    
    return content, reasoning
```

### 9.4 Fallback Strategy

```python
FALLBACK_ORDER = [
    "oc/hy3-free",              # Primary: fast, reliable
    "oc/deepseek-v4-flash-free", # Secondary: stable, deep analysis
    "oc/mimo-v2.5-free",         # Tertiary: good quality
    # nemotron excluded from auto-fallback
]

async def call_with_fallback(messages, task_type="simple"):
    for model in FALLBACK_ORDER:
        config = FREE_TIER_MODEL_CONFIG[model]
        max_tokens = config["max_tokens"][task_type]
        
        try:
            response = await call_llm(model, messages, max_tokens=max_tokens)
            content, reasoning = extract_llm_content(response)
            
            if content:  # Non-empty content
                return content, model
            
            # Reasoning model used all tokens, try next
            logger.warning(f"{model} returned empty content, falling back")
            continue
            
        except Exception as e:
            logger.error(f"{model} failed: {e}, falling back")
            continue
    
    raise LLMError("All free-tier models failed")
```

### 9.5 System Prompt Template

```python
FREE_TIER_SYSTEM_PROMPT = """You are a financial analysis assistant for Vietnam stock market (HOSE/HNX/UPCOM).
Always respond in English unless the user writes in Vietnamese.
Be concise and data-driven. Cite specific metrics when available.
Format analysis with clear sections: Strengths, Risks, Outlook."""
```

---

## 10. Final Verdict & Recommendations

### 10.1 Production Readiness

| Model | Ready? | Role | Key Advantage | Key Risk |
|-------|--------|------|---------------|----------|
| `oc/hy3-free` | **YES** | Primary | Fast (2.6s), stable, efficient tokens | Shortest replies |
| `oc/deepseek-v4-flash-free` | **YES** | Secondary | Most stable latency (0.21s spread) | Needs high token budget (2000) |
| `oc/mimo-v2.5-free` | **YES** | Tertiary | Best structured analysis | May respond in Chinese |
| `oc/nemotron-3-ultra-free` | **NO** | Avoid | _(none for free-tier)_ | Cold-start 16s, empty responses |

### 10.2 Cost-Efficiency for Free-Tier Users

Since all models are free, the "cost" is measured in latency and token waste:

| Model | Tokens Wasted on Reasoning (simple Q&A) | Effective Cost |
|-------|----------------------------------------|----------------|
| hy3 | 0 tokens | **Best** |
| nemotron | ~10 tokens | Good |
| mimo | ~100 tokens | Moderate |
| deepseek | ~367 tokens | **Worst** |

### 10.3 Recommended Architecture

```
┌─────────────────────────────────────────────────┐
│                 Trading Agent                    │
│                                                  │
│  ┌──────────────┐    ┌────────────────────────┐ │
│  │ Model Router │───→│ Task Classification    │ │
│  └──────────────┘    │ simple / analysis /    │ │
│         │            │ agent                  │ │
│         │            └────────────────────────┘ │
│         ▼                                        │
│  ┌──────────────────────────────────────────┐   │
│  │           Fallback Chain                  │   │
│  │                                           │   │
│  │  1. oc/hy3-free (fast, reliable)          │   │
│  │     ↓ if empty/error                      │   │
│  │  2. oc/deepseek-v4-flash (deep analysis)  │   │
│  │     ↓ if empty/error                      │   │
│  │  3. oc/mimo-v2.5 (structured output)      │   │
│  │                                           │   │
│  └──────────────────────────────────────────┘   │
│         │                                        │
│         ▼                                        │
│  ┌──────────────────────────────────────────┐   │
│  │         Content Extractor                 │   │
│  │  - Check message.content                  │   │
│  │  - Check message.reasoning (nemotron/mimo)│   │
│  │  - Check message.reasoning_content (ds)   │   │
│  │  - Log reasoning for debug                │   │
│  └──────────────────────────────────────────┘   │
└─────────────────────────────────────────────────┘
```

### 10.4 Environment Variables

```env
# .env for Trading Agents free-tier
AI_LLM_BACKEND_URL=https://nick-claw1.tail69eb28.ts.net:8443/v1
AI_LLM_API_KEY=<replace-with-gateway-api-key>

# Free-tier model selection (priority order)
AI_FREE_MODEL_PRIMARY=oc/hy3-free
AI_FREE_MODEL_SECONDARY=oc/deepseek-v4-flash-free
AI_FREE_MODEL_TERTIARY=oc/mimo-v2.5-free

# Token budgets
AI_FREE_MAX_TOKENS_SIMPLE=500
AI_FREE_MAX_TOKENS_ANALYSIS=2000
AI_FREE_MAX_TOKENS_AGENT=4000
AI_FREE_MAX_TOKENS_LONG_REPORT=16000

# HTTP timeouts (seconds)
AI_FREE_TIMEOUT_SIMPLE=60
AI_FREE_TIMEOUT_ANALYSIS=120
AI_FREE_TIMEOUT_LONG=180
```

### 10.5 Long Content Strategy

For trading agent tasks that require long output (e.g., multi-stock analysis, detailed reports):

```python
# For long content, use mimo-v2.5 as PRIMARY (not hy3)
LONG_CONTENT_FALLBACK = [
    "oc/mimo-v2.5-free",         # Best: handles 8K+ content tokens
    "oc/deepseek-v4-flash-free",  # Backup: may timeout
    "oc/hy3-free",                # Last resort: may timeout on long gen
]

async def call_for_long_content(messages, max_tokens=8000):
    """Use this for reports, multi-stock analysis, detailed summaries."""
    for model in LONG_CONTENT_FALLBACK:
        try:
            response = await call_llm(
                model, messages,
                max_tokens=max_tokens,
                timeout=180,  # 3 minutes for long generation
            )
            content, reasoning = extract_llm_content(response)
            if content:
                return content, model
        except TimeoutError:
            logger.warning(f"{model} timed out on long content, falling back")
            continue
    raise LLMError("All models failed for long content")
```

---

_Last updated: 2026-07-09 | Test script: `scratch_test_llm.py`_
