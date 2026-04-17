"""Claude AI market analyzer — asks Claude to evaluate Polymarket trades."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Optional

import anthropic

from config import config
from polymarket_client import Market, OrderBook

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a quantitative prediction market analyst specializing in financial markets.
You analyze Polymarket binary prediction markets and decide whether to trade based on:

1. Fundamental analysis — is the market price justified given public information?
2. Edge detection — is there a mispricing you can exploit?
3. Risk assessment — what could go wrong?

You think carefully and only recommend trades when you have genuine conviction.
You respond ONLY with a JSON object — no markdown, no prose outside the JSON.

JSON schema:
{
  "action": "BUY_YES" | "BUY_NO" | "SKIP",
  "confidence": 0.0-1.0,
  "fair_value": 0.0-1.0,
  "reasoning": "concise explanation under 150 words",
  "risk_factors": ["risk1", "risk2"],
  "edge": 0.0-1.0
}

Where:
- action: your recommended trade. SKIP if no edge or too uncertain.
- confidence: how confident you are in your assessment (not the probability of YES).
- fair_value: your estimate of the true probability this market resolves YES.
- edge: absolute edge over current market price (e.g. 0.08 = 8% edge).
"""


@dataclass
class TradeSignal:
    market_id: str
    action: str          # "BUY_YES", "BUY_NO", "SKIP"
    confidence: float
    fair_value: float
    reasoning: str
    risk_factors: list[str]
    edge: float
    target_token_id: Optional[str] = None
    target_price: float = 0.0


class ClaudeAnalyzer:
    def __init__(self) -> None:
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)

    def analyze_market(
        self,
        market: Market,
        order_book: Optional[OrderBook] = None,
    ) -> TradeSignal:
        """Send market data to Claude and return a trading signal."""
        prompt = self._build_prompt(market, order_book)

        try:
            message = self.client.messages.create(
                model=config.CLAUDE_MODEL,
                max_tokens=512,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = message.content[0].text.strip()
            return self._parse_response(raw, market)
        except anthropic.APIError as exc:
            logger.error("Claude API error for market %s: %s", market.condition_id, exc)
            return self._skip_signal(market.condition_id, f"API error: {exc}")
        except Exception as exc:
            logger.error("Unexpected error analyzing market: %s", exc)
            return self._skip_signal(market.condition_id, str(exc))

    def _build_prompt(self, market: Market, order_book: Optional[OrderBook]) -> str:
        yes_price = market.yes_price
        no_price = market.no_price

        book_info = ""
        if order_book:
            book_info = f"""
Order Book (YES token):
  Best bid: {order_book.best_bid:.3f}
  Best ask: {order_book.best_ask:.3f}
  Spread:   {order_book.spread:.3f}
  Mid:      {order_book.mid_price:.3f}
  Top bids: {order_book.bids[:3]}
  Top asks: {order_book.asks[:3]}
"""

        tags = ", ".join(market.tags) if market.tags else "none"

        return f"""Analyze this Polymarket prediction market and decide whether to trade.

Market: {market.question}
Description: {market.description or "N/A"}
End date: {market.end_date_iso or "unknown"}
Tags: {tags}
24h Volume: ${market.volume:,.0f}
Liquidity: ${market.liquidity:,.0f}

Current prices:
  YES token: {yes_price:.3f} (implies {yes_price*100:.1f}% probability)
  NO token:  {no_price:.3f} (implies {no_price*100:.1f}% probability)
{book_info}
Today's date: 2026-04-17

Based on your knowledge of financial markets, macroeconomics, and current events,
what is your assessment of the fair probability? Is there a tradeable edge?

Respond with a JSON object only."""

    def _parse_response(self, raw: str, market: Market) -> TradeSignal:
        # Strip potential markdown fences
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            logger.warning("Could not parse Claude response as JSON: %s\nRaw: %s", exc, raw)
            return self._skip_signal(market.condition_id, "JSON parse error")

        action = data.get("action", "SKIP")
        confidence = float(data.get("confidence", 0.0))
        fair_value = float(data.get("fair_value", 0.5))
        edge = float(data.get("edge", 0.0))

        # Determine target token and price
        target_token_id = None
        target_price = 0.0
        if action == "BUY_YES":
            t = market.yes_token
            if t:
                target_token_id = t.get("token_id")
                target_price = market.yes_price
        elif action == "BUY_NO":
            t = market.no_token
            if t:
                target_token_id = t.get("token_id")
                target_price = market.no_price

        return TradeSignal(
            market_id=market.condition_id,
            action=action,
            confidence=confidence,
            fair_value=fair_value,
            reasoning=data.get("reasoning", ""),
            risk_factors=data.get("risk_factors", []),
            edge=edge,
            target_token_id=target_token_id,
            target_price=target_price,
        )

    def _skip_signal(self, market_id: str, reason: str) -> TradeSignal:
        return TradeSignal(
            market_id=market_id,
            action="SKIP",
            confidence=0.0,
            fair_value=0.5,
            reasoning=reason,
            risk_factors=[],
            edge=0.0,
        )

    def summarize_session(self, signals: list[TradeSignal]) -> str:
        """Ask Claude to summarize the trading session."""
        if not signals:
            return "No markets analyzed this session."

        acted = [s for s in signals if s.action != "SKIP"]
        skipped = len(signals) - len(acted)

        lines = [f"Session summary: {len(signals)} markets analyzed, {len(acted)} trades, {skipped} skipped."]
        for s in acted:
            lines.append(f"  {s.action} | edge={s.edge:.2f} | conf={s.confidence:.2f} | {s.reasoning[:80]}")

        return "\n".join(lines)
