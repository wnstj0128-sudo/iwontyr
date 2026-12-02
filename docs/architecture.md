# Architecture Notes

## Core Modules

### Data Ingestion

Inputs can include:

- Domestic and global market prices
- Sector/theme mappings
- Macro indicators
- World news
- Company filings and earnings
- Academic paper summaries
- Behavioral and psychological market observations
- Economic and management theory references

Each input should be stored with:

- Source
- Timestamp
- Confidence
- Horizon
- A short reason why it matters

### Signal Engine

Signals should be grouped by decision role:

- `Momentum`: price and volume confirmation
- `Valuation`: relative cheapness or richness
- `Quality`: earnings, balance sheet, margin durability
- `Liquidity`: turnover, spread, tradability
- `Narrative`: theme strength, news, psychology, market attention
- `Macro`: rates, FX, commodities, global risk appetite
- `Structure`: supply chain, index flows, market microstructure

No single group should dominate the final score.

### Overfitting Guard

Before a signal becomes actionable, it should pass:

- Out-of-sample test
- Walk-forward validation
- Parameter sensitivity check
- Regime split check
- Transaction-cost simulation
- Liquidity filter
- Human-readable rationale review

The frontend exposes these checks so that a high score never looks falsely
precise.

### Theme Flow

Themes should be tracked as a network:

- Capital moving into the theme
- Related themes rising together
- News catalysts
- Global lead-lag relationships
- Whether the move is early, confirmed, crowded, or fading

### Trading Readiness

Live trading should stay disabled until:

- Paper trading is stable
- Risk manager is implemented
- Position sizing is capped
- Kill switch exists
- Broker API behavior is tested with tiny orders

