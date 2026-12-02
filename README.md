# IwontYR Stock Intelligence Prototype

This is a local-first prototype for a stock analysis program that can later be
connected to broker APIs such as Toss Securities when a trading API becomes
available. The main target is now a Windows desktop executable.

The first version focuses on:

- Theme rotation and theme flow visualization
- Multi-factor stock scoring
- Paper trading with 1,000,000 KRW starting capital
- Position, realized/unrealized loss review
- Evidence tracking across markets, news, indicators, and academic references
- Overfitting guardrails before any signal is trusted
- A frontend dashboard that can run by opening `index.html`

## Run

For the desktop app:

```powershell
python app.py
```

To build an executable after installing PyInstaller:

```powershell
.\build_exe.ps1
```

The previous HTML prototype remains available at `index.html`.

## Philosophy

The system should read broadly but decide conservatively. Humanities,
psychology, economics, management, market microstructure, global news, and
technical indicators can all inform context, but live trading decisions should
be based only on signals that survive robustness checks.

An annual 200% return can be treated as an aggressive goal or benchmark, but the
program must never present it as a guaranteed outcome.

## Future API Path

1. Replace mock market data in `assets/js/app.js` with a data provider module.
2. Add broker abstraction:
   - `BrokerClient`
   - `QuoteProvider`
   - `OrderRouter`
   - `RiskManager`
3. Replace the current desktop mock paper engine with real quote data while
   keeping paper trading and live trading behind the same interface.
4. Require a separate live-trading confirmation and risk budget.

## Paper Trading

The desktop app starts with 1,000,000 KRW of simulated capital. The paper engine
uses theme cycle, entry score, stock score, stop-loss thresholds, and simulated
prices until a real market data API is connected.

This is a validation harness, not a guarantee of future returns.
