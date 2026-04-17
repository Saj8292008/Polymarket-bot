"""Main trading bot orchestrator."""

from __future__ import annotations

import logging
import time
from datetime import datetime

from rich.console import Console
from rich.table import Table

from claude_analyzer import ClaudeAnalyzer, TradeSignal
from config import config
from polymarket_client import Market, PolymarketClient
from portfolio import Portfolio

console = Console()
logger = logging.getLogger(__name__)


class PolymarketBot:
    def __init__(self) -> None:
        config.validate()
        self.client = PolymarketClient()
        self.analyzer = ClaudeAnalyzer()
        self.portfolio = Portfolio()
        self.session_signals: list[TradeSignal] = []

    # ------------------------------------------------------------------
    # Single scan cycle
    # ------------------------------------------------------------------

    def run_once(self, market_limit: int = 20) -> None:
        """Scan markets once, analyze with Claude, execute qualifying trades."""
        mode_label = "[DRY RUN]" if config.DRY_RUN else "[LIVE]"
        console.rule(f"[bold cyan]{mode_label} Scan started — {datetime.utcnow().isoformat(timespec='seconds')} UTC")

        # Budget check
        remaining = config.MAX_DAILY_SPEND_USDC - self.portfolio.daily_spend()
        if remaining <= 0:
            console.print("[yellow]Daily spend limit reached. Skipping scan.[/yellow]")
            return

        # Fetch markets
        console.print(f"Fetching up to {market_limit} financial markets...")
        markets = self.client.get_markets(limit=market_limit)

        if not markets:
            console.print("[yellow]No markets found.[/yellow]")
            return

        self._display_markets(markets)

        # Analyze and trade
        for market in markets:
            if self.portfolio.daily_spend() >= config.MAX_DAILY_SPEND_USDC:
                console.print("[yellow]Daily budget exhausted. Stopping.[/yellow]")
                break
            self._process_market(market)
            time.sleep(1)  # Rate limit: 1 request/sec to Claude

        # Session summary
        console.print("\n" + self.portfolio.summary())
        console.print(self.analyzer.summarize_session(self.session_signals))

    # ------------------------------------------------------------------
    # Per-market processing
    # ------------------------------------------------------------------

    def _process_market(self, market: Market) -> None:
        console.print(f"\n[bold]Analyzing:[/bold] {market.question[:80]}")

        # Skip low-liquidity markets
        if market.liquidity < 500:
            console.print(f"  [dim]Skipped — low liquidity (${market.liquidity:,.0f})[/dim]")
            return

        # Get order book for YES token
        yes_token = market.yes_token
        order_book = None
        if yes_token and yes_token.get("token_id"):
            order_book = self.client.get_order_book(yes_token["token_id"])

        # Get Claude's signal
        signal = self.analyzer.analyze_market(market, order_book)
        self.session_signals.append(signal)

        self._display_signal(signal)

        # Decide whether to trade
        if self._should_trade(signal):
            self._execute_trade(market, signal)

    def _should_trade(self, signal: TradeSignal) -> bool:
        if signal.action == "SKIP":
            return False
        if signal.confidence < config.MIN_CONFIDENCE:
            console.print(f"  [dim]Skipped — confidence {signal.confidence:.2f} < {config.MIN_CONFIDENCE}[/dim]")
            return False
        if signal.edge < config.MIN_EDGE:
            console.print(f"  [dim]Skipped — edge {signal.edge:.2f} < {config.MIN_EDGE}[/dim]")
            return False
        if not signal.target_token_id:
            console.print("  [dim]Skipped — no token ID resolved[/dim]")
            return False
        if not self.portfolio.can_spend(config.MAX_POSITION_USDC):
            console.print("  [dim]Skipped — daily budget would be exceeded[/dim]")
            return False
        return True

    def _execute_trade(self, market: Market, signal: TradeSignal) -> None:
        side = "YES" if signal.action == "BUY_YES" else "NO"
        amount = min(config.MAX_POSITION_USDC, config.MAX_DAILY_SPEND_USDC - self.portfolio.daily_spend())
        price = signal.target_price or 0.5

        console.print(
            f"  [green]TRADE: {signal.action} | ${amount:.2f} @ {price:.3f} "
            f"| edge={signal.edge:.2f} conf={signal.confidence:.2f}[/green]"
        )

        result = self.client.place_market_order(
            token_id=signal.target_token_id,
            side="BUY",
            amount_usdc=amount,
            price=price,
        )

        if result:
            self.portfolio.open_position(
                market_id=market.condition_id,
                market_question=market.question,
                token_id=signal.target_token_id,
                side=side,
                amount_usdc=amount,
                entry_price=price,
                order_response=result,
            )

    # ------------------------------------------------------------------
    # Display helpers
    # ------------------------------------------------------------------

    def _display_markets(self, markets: list[Market]) -> None:
        table = Table(title="Financial Markets Found", show_lines=False)
        table.add_column("Question", style="cyan", max_width=60)
        table.add_column("YES", justify="right")
        table.add_column("NO", justify="right")
        table.add_column("Liquidity", justify="right")

        for m in markets[:15]:
            table.add_row(
                m.question[:58],
                f"{m.yes_price:.3f}",
                f"{m.no_price:.3f}",
                f"${m.liquidity:,.0f}",
            )
        console.print(table)

    def _display_signal(self, signal: TradeSignal) -> None:
        color = "green" if signal.action != "SKIP" else "dim"
        console.print(
            f"  [{color}]Claude: {signal.action} | "
            f"fair={signal.fair_value:.3f} | "
            f"edge={signal.edge:.2f} | "
            f"conf={signal.confidence:.2f}[/{color}]"
        )
        if signal.reasoning:
            console.print(f"  [dim]{signal.reasoning[:120]}[/dim]")
