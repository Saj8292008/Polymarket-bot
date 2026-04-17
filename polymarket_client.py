"""Polymarket CLOB API client wrapper."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import requests

from config import config

logger = logging.getLogger(__name__)


@dataclass
class Market:
    condition_id: str
    question: str
    description: str
    end_date_iso: str
    active: bool
    closed: bool
    tokens: list[dict]  # [{token_id, outcome, price}, ...]
    volume: float
    liquidity: float
    tags: list[str]

    @property
    def yes_token(self) -> Optional[dict]:
        for t in self.tokens:
            if t.get("outcome", "").upper() == "YES":
                return t
        return self.tokens[0] if self.tokens else None

    @property
    def no_token(self) -> Optional[dict]:
        for t in self.tokens:
            if t.get("outcome", "").upper() == "NO":
                return t
        return self.tokens[1] if len(self.tokens) > 1 else None

    @property
    def yes_price(self) -> float:
        t = self.yes_token
        return float(t.get("price", 0.5)) if t else 0.5

    @property
    def no_price(self) -> float:
        t = self.no_token
        return float(t.get("price", 0.5)) if t else 0.5


@dataclass
class OrderBook:
    token_id: str
    bids: list[dict]  # [{price, size}, ...]
    asks: list[dict]
    best_bid: float
    best_ask: float
    spread: float
    mid_price: float


class PolymarketClient:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        self._clob_client = None

        # Attempt to init authenticated CLOB client if credentials are provided
        if config.PRIVATE_KEY and config.API_KEY:
            self._init_clob_client()

    def _init_clob_client(self) -> None:
        try:
            from py_clob_client.client import ClobClient
            from py_clob_client.clob_types import ApiCreds

            creds = ApiCreds(
                api_key=config.API_KEY,
                api_secret=config.API_SECRET,
                api_passphrase=config.API_PASSPHRASE,
            )
            self._clob_client = ClobClient(
                host=config.CLOB_HOST,
                chain_id=137,  # Polygon
                key=config.PRIVATE_KEY,
                creds=creds,
            )
            logger.info("Authenticated CLOB client initialized")
        except Exception as exc:
            logger.warning("Could not init authenticated CLOB client: %s", exc)

    # ------------------------------------------------------------------
    # Market data (public endpoints — no auth required)
    # ------------------------------------------------------------------

    def get_markets(
        self,
        limit: int = 100,
        active: bool = True,
        financial_only: bool = True,
    ) -> list[Market]:
        """Fetch open markets, optionally filtered to financial topics."""
        markets: list[Market] = []
        offset = 0

        while True:
            url = f"{config.GAMMA_HOST}/markets"
            params = {
                "limit": min(limit, 100),
                "offset": offset,
                "active": str(active).lower(),
                "closed": "false",
            }
            try:
                resp = self.session.get(url, params=params, timeout=15)
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:
                logger.error("Failed to fetch markets: %s", exc)
                break

            if not data:
                break

            for raw in data:
                m = self._parse_market(raw)
                if m and (not financial_only or self._is_financial(m)):
                    markets.append(m)

            offset += len(data)
            if len(data) < 100 or len(markets) >= limit:
                break

        logger.info("Fetched %d financial markets", len(markets))
        return markets[:limit]

    def _parse_market(self, raw: dict) -> Optional[Market]:
        try:
            tokens = raw.get("tokens", [])
            return Market(
                condition_id=raw["conditionId"],
                question=raw.get("question", ""),
                description=raw.get("description", ""),
                end_date_iso=raw.get("endDateIso", ""),
                active=raw.get("active", False),
                closed=raw.get("closed", False),
                tokens=tokens,
                volume=float(raw.get("volume", 0) or 0),
                liquidity=float(raw.get("liquidity", 0) or 0),
                tags=[t.get("label", "") for t in raw.get("tags", [])],
            )
        except (KeyError, TypeError, ValueError) as exc:
            logger.debug("Could not parse market: %s", exc)
            return None

    def _is_financial(self, market: Market) -> bool:
        text = (market.question + " " + market.description + " " + " ".join(market.tags)).lower()
        return any(kw.lower() in text for kw in config.FINANCIAL_KEYWORDS)

    def get_order_book(self, token_id: str) -> Optional[OrderBook]:
        """Fetch order book for a token."""
        try:
            resp = self.session.get(
                f"{config.CLOB_HOST}/book",
                params={"token_id": token_id},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()

            bids = sorted(data.get("bids", []), key=lambda x: float(x["price"]), reverse=True)
            asks = sorted(data.get("asks", []), key=lambda x: float(x["price"]))

            best_bid = float(bids[0]["price"]) if bids else 0.0
            best_ask = float(asks[0]["price"]) if asks else 1.0
            mid = (best_bid + best_ask) / 2

            return OrderBook(
                token_id=token_id,
                bids=bids[:5],
                asks=asks[:5],
                best_bid=best_bid,
                best_ask=best_ask,
                spread=best_ask - best_bid,
                mid_price=mid,
            )
        except Exception as exc:
            logger.warning("Could not fetch order book for %s: %s", token_id, exc)
            return None

    def get_last_trade_price(self, token_id: str) -> Optional[float]:
        """Fetch the most recent trade price for a token."""
        try:
            resp = self.session.get(
                f"{config.CLOB_HOST}/last-trade-price",
                params={"token_id": token_id},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            return float(data.get("price", 0))
        except Exception as exc:
            logger.debug("Could not get last trade price: %s", exc)
            return None

    # ------------------------------------------------------------------
    # Trading (authenticated)
    # ------------------------------------------------------------------

    def place_market_order(
        self,
        token_id: str,
        side: str,   # "BUY" or "SELL"
        amount_usdc: float,
        price: float,
    ) -> Optional[dict]:
        """Place a market order. Returns order response or None on failure."""
        if config.DRY_RUN:
            logger.info(
                "[DRY RUN] Would place %s order: token=%s amount=$%.2f @ %.3f",
                side, token_id, amount_usdc, price,
            )
            return {"dry_run": True, "token_id": token_id, "side": side, "amount": amount_usdc}

        if not self._clob_client:
            logger.error("No authenticated CLOB client — cannot place order")
            return None

        try:
            from py_clob_client.clob_types import MarketOrderArgs, OrderType

            size = round(amount_usdc / price, 2)
            args = MarketOrderArgs(token_id=token_id, amount=size)
            signed_order = self._clob_client.create_market_order(args)
            resp = self._clob_client.post_order(signed_order, OrderType.FOK)
            logger.info("Order placed: %s", resp)
            return resp
        except Exception as exc:
            logger.error("Order failed: %s", exc)
            return None

    def get_balances(self) -> dict:
        """Return wallet USDC balance."""
        if not self._clob_client:
            return {"usdc": 0.0, "note": "No authenticated client"}
        try:
            balance = self._clob_client.get_balance()
            return {"usdc": float(balance)}
        except Exception as exc:
            logger.warning("Could not fetch balance: %s", exc)
            return {"usdc": 0.0, "error": str(exc)}
