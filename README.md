# Polymarket Trading Bot

A local trading bot that scans Polymarket financial prediction markets and uses **Claude AI** to decide whether to trade.

## How it works

1. Fetches active financial markets from Polymarket (stocks, Fed rates, indices, earnings, etc.)
2. Sends each market's question, price, order book, and volume to Claude
3. Claude returns a trading signal: `BUY_YES`, `BUY_NO`, or `SKIP` with confidence and edge estimate
4. The bot places a market order if the signal meets your configured thresholds
5. Positions and P&L are saved locally to `portfolio.json`

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

| Variable | Description |
|---|---|
| `ANTHROPIC_API_KEY` | Get from [console.anthropic.com](https://console.anthropic.com) |
| `PRIVATE_KEY` | Ethereum private key for your Polygon wallet (funded with USDC) |
| `POLYMARKET_API_KEY` | From Polymarket profile → API |
| `POLYMARKET_API_SECRET` | From Polymarket profile → API |
| `POLYMARKET_API_PASSPHRASE` | From Polymarket profile → API |

### 3. Run

```bash
# Dry run — see signals without placing orders (default)
python run.py once

# Scan 30 markets
python run.py once --markets 30

# Run continuously every 30 minutes
python run.py run

# Show portfolio
python run.py portfolio
```

## Configuration

Set in `.env`:

| Variable | Default | Description |
|---|---|---|
| `DRY_RUN` | `true` | Set `false` to enable live trading |
| `MAX_POSITION_USDC` | `10.0` | Max USDC per single trade |
| `MAX_DAILY_SPEND_USDC` | `50.0` | Daily USDC spending cap |
| `MIN_CONFIDENCE` | `0.65` | Min Claude confidence to trade |
| `MIN_EDGE` | `0.05` | Min edge (5%) over market price |
| `SCAN_INTERVAL_MINUTES` | `30` | Minutes between scans |

## Running on mobile (Termux / iSH)

**Android (Termux):**
```bash
pkg install python
pip install -r requirements.txt
python run.py run
```

**iOS (iSH Shell):**
```bash
apk add python3 py3-pip
pip3 install -r requirements.txt
python3 run.py run
```

## Project structure

```
run.py              # CLI entry point
bot.py              # Main orchestrator
claude_analyzer.py  # Claude AI market analysis
polymarket_client.py# Polymarket CLOB API wrapper
portfolio.py        # Local position & P&L tracker
config.py           # Config loaded from .env
portfolio.json      # Auto-created — local state
bot.log             # Auto-created — log file
```

## Risk warning

Prediction markets involve real financial risk. Start with `DRY_RUN=true` to
understand the bot's behavior before enabling live trading. Never risk more
than you can afford to lose.
