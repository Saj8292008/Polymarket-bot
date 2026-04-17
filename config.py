import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Claude AI
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
    CLAUDE_MODEL: str = "claude-sonnet-4-6"

    # Polymarket wallet
    PRIVATE_KEY: str = os.getenv("PRIVATE_KEY", "")

    # Polymarket API credentials (L2 auth)
    API_KEY: str = os.getenv("POLYMARKET_API_KEY", "")
    API_SECRET: str = os.getenv("POLYMARKET_API_SECRET", "")
    API_PASSPHRASE: str = os.getenv("POLYMARKET_API_PASSPHRASE", "")

    # Polymarket endpoints
    CLOB_HOST: str = "https://clob.polymarket.com"
    GAMMA_HOST: str = "https://gamma-api.polymarket.com"

    # Risk parameters
    MAX_POSITION_USDC: float = float(os.getenv("MAX_POSITION_USDC", "10.0"))
    MAX_DAILY_SPEND_USDC: float = float(os.getenv("MAX_DAILY_SPEND_USDC", "50.0"))
    MIN_CONFIDENCE: float = float(os.getenv("MIN_CONFIDENCE", "0.65"))
    MIN_EDGE: float = float(os.getenv("MIN_EDGE", "0.05"))

    # Bot behavior
    DRY_RUN: bool = os.getenv("DRY_RUN", "true").lower() == "true"
    SCAN_INTERVAL_MINUTES: int = int(os.getenv("SCAN_INTERVAL_MINUTES", "30"))
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    # Market filters — keywords to find stock/financial markets
    FINANCIAL_KEYWORDS: list[str] = [
        "stock", "S&P", "nasdaq", "dow", "NYSE", "earnings",
        "Fed", "interest rate", "inflation", "GDP", "recession",
        "AAPL", "TSLA", "NVDA", "MSFT", "AMZN", "GOOGL",
        "IPO", "market cap", "price target", "rally", "crash",
    ]

    # Local storage
    PORTFOLIO_FILE: str = "portfolio.json"
    LOG_FILE: str = "bot.log"

    def validate(self) -> None:
        missing = []
        if not self.ANTHROPIC_API_KEY:
            missing.append("ANTHROPIC_API_KEY")
        if not self.PRIVATE_KEY and not self.DRY_RUN:
            missing.append("PRIVATE_KEY (required for live trading)")
        if missing:
            raise ValueError(f"Missing required env vars: {', '.join(missing)}")


config = Config()
