"""Local portfolio tracker — persists positions and P&L to a JSON file."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from config import config

logger = logging.getLogger(__name__)


class Portfolio:
    """Tracks open positions and daily spend locally."""

    def __init__(self, filepath: str = config.PORTFOLIO_FILE) -> None:
        self.path = Path(filepath)
        self._data = self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load(self) -> dict:
        if self.path.exists():
            try:
                return json.loads(self.path.read_text())
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Could not load portfolio: %s — starting fresh", exc)
        return {"positions": {}, "daily_spend": {}, "trade_log": []}

    def _save(self) -> None:
        try:
            self.path.write_text(json.dumps(self._data, indent=2, default=str))
        except OSError as exc:
            logger.error("Could not save portfolio: %s", exc)

    # ------------------------------------------------------------------
    # Daily spend tracking
    # ------------------------------------------------------------------

    def today(self) -> str:
        return date.today().isoformat()

    def daily_spend(self) -> float:
        return float(self._data["daily_spend"].get(self.today(), 0.0))

    def can_spend(self, amount: float) -> bool:
        return self.daily_spend() + amount <= config.MAX_DAILY_SPEND_USDC

    def record_spend(self, amount: float) -> None:
        today = self.today()
        current = float(self._data["daily_spend"].get(today, 0.0))
        self._data["daily_spend"][today] = round(current + amount, 4)
        self._save()

    # ------------------------------------------------------------------
    # Position management
    # ------------------------------------------------------------------

    def open_position(
        self,
        market_id: str,
        market_question: str,
        token_id: str,
        side: str,          # "YES" or "NO"
        amount_usdc: float,
        entry_price: float,
        order_response: Optional[dict] = None,
    ) -> None:
        pos = {
            "market_id": market_id,
            "market_question": market_question,
            "token_id": token_id,
            "side": side,
            "amount_usdc": amount_usdc,
            "entry_price": entry_price,
            "shares": round(amount_usdc / entry_price, 4) if entry_price else 0,
            "opened_at": datetime.utcnow().isoformat(),
            "order_response": order_response,
            "closed": False,
            "exit_price": None,
            "pnl_usdc": None,
        }
        key = f"{market_id}_{side}"
        self._data["positions"][key] = pos
        self._data["trade_log"].append({"type": "open", **pos})
        self.record_spend(amount_usdc)
        logger.info("Opened position: %s %s @ %.3f ($%.2f)", side, market_question[:50], entry_price, amount_usdc)
        self._save()

    def close_position(self, market_id: str, side: str, exit_price: float) -> Optional[dict]:
        key = f"{market_id}_{side}"
        pos = self._data["positions"].get(key)
        if not pos or pos.get("closed"):
            logger.warning("No open position found for %s %s", market_id, side)
            return None

        pnl = round((exit_price - pos["entry_price"]) * pos["shares"], 4)
        pos["closed"] = True
        pos["exit_price"] = exit_price
        pos["pnl_usdc"] = pnl
        pos["closed_at"] = datetime.utcnow().isoformat()
        self._data["trade_log"].append({"type": "close", **pos})
        logger.info("Closed position: %s %s | P&L: $%.4f", side, pos["market_question"][:50], pnl)
        self._save()
        return pos

    # ------------------------------------------------------------------
    # Reporting
    # ------------------------------------------------------------------

    def open_positions(self) -> list[dict]:
        return [p for p in self._data["positions"].values() if not p.get("closed")]

    def summary(self) -> str:
        open_pos = self.open_positions()
        all_closed = [p for p in self._data["positions"].values() if p.get("closed")]
        total_pnl = sum(p.get("pnl_usdc") or 0 for p in all_closed)
        spent_today = self.daily_spend()
        remaining = config.MAX_DAILY_SPEND_USDC - spent_today

        lines = [
            "=" * 50,
            "PORTFOLIO SUMMARY",
            "=" * 50,
            f"Open positions:      {len(open_pos)}",
            f"Closed positions:    {len(all_closed)}",
            f"Total realized P&L:  ${total_pnl:.4f}",
            f"Spent today:         ${spent_today:.2f} / ${config.MAX_DAILY_SPEND_USDC:.2f}",
            f"Remaining budget:    ${remaining:.2f}",
        ]

        if open_pos:
            lines.append("\nOpen positions:")
            for p in open_pos:
                lines.append(
                    f"  [{p['side']}] {p['market_question'][:60]} | "
                    f"${p['amount_usdc']:.2f} @ {p['entry_price']:.3f}"
                )
        return "\n".join(lines)
