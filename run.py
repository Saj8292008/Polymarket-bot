#!/usr/bin/env python3
"""Entry point — run the Polymarket bot."""

import argparse
import logging
import time

import schedule
from rich.console import Console

from bot import PolymarketBot
from config import config
from portfolio import Portfolio

console = Console()


def setup_logging() -> None:
    logging.basicConfig(
        level=getattr(logging, config.LOG_LEVEL, logging.INFO),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(config.LOG_FILE),
        ],
    )


def cmd_run(args: argparse.Namespace) -> None:
    """Run the bot on a schedule."""
    setup_logging()
    bot = PolymarketBot()

    if config.DRY_RUN:
        console.print("[bold yellow]DRY RUN mode — no real orders will be placed[/bold yellow]")
    else:
        console.print("[bold red]LIVE mode — real money at risk![/bold red]")

    console.print(f"Scanning every {config.SCAN_INTERVAL_MINUTES} minutes.")
    console.print("Press Ctrl+C to stop.\n")

    # Run immediately, then on schedule
    bot.run_once(market_limit=args.markets)

    schedule.every(config.SCAN_INTERVAL_MINUTES).minutes.do(bot.run_once, market_limit=args.markets)

    try:
        while True:
            schedule.run_pending()
            time.sleep(10)
    except KeyboardInterrupt:
        console.print("\n[bold]Bot stopped.[/bold]")


def cmd_once(args: argparse.Namespace) -> None:
    """Run one scan and exit."""
    setup_logging()
    bot = PolymarketBot()
    bot.run_once(market_limit=args.markets)


def cmd_portfolio(_args: argparse.Namespace) -> None:
    """Show current portfolio."""
    setup_logging()
    p = Portfolio()
    console.print(p.summary())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Polymarket trading bot powered by Claude AI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run.py once              # Run one scan, print signals, exit
  python run.py run               # Run continuously on schedule
  python run.py portfolio         # Show current portfolio
  python run.py once --markets 30 # Scan 30 markets
        """,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # once
    p_once = sub.add_parser("once", help="Run one scan and exit")
    p_once.add_argument("--markets", type=int, default=20, help="Max markets to analyze (default 20)")
    p_once.set_defaults(func=cmd_once)

    # run
    p_run = sub.add_parser("run", help="Run continuously on schedule")
    p_run.add_argument("--markets", type=int, default=20, help="Max markets to analyze per cycle")
    p_run.set_defaults(func=cmd_run)

    # portfolio
    p_port = sub.add_parser("portfolio", help="Show portfolio summary")
    p_port.set_defaults(func=cmd_portfolio)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
