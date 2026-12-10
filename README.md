# BTCPay-sweeper.sh



BTCPay has no built-in auto-sweep, but you can poll the Greenfield API and send everything to a destination address. The script below checks the on-chain balance of every store the API key can see. 
If the confirmed balance is above a threshold, it sends the whole balance to your destination address.

**Setup**

1. Create an API key in BTCPay (Account → Manage Account → API Keys) with `btcpay.store.canviewstoresettings` and `btcpay.store.canmodifystoresettings`.
2. Put your settings in `.env` (copy `.env.example` and edit it).
3. Run it with `DRY_RUN=true` (the default) first, then set `DRY_RUN=false` once the output looks right.

Note: `.env` is git-ignored and never committed; `.env.example` is the committed template.

**Install (very simple)**

1. Install [uv](https://docs.astral.sh/uv/) once: `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. `uv sync` — creates `.venv` and installs dependencies
3. `cp .env.example .env`, then edit `.env` with your real values
4. Run it: `uv run sweeper.py`

**Manual alternative (pip, no uv)**

```
pip install requests python-dotenv
export BTCPAY_URL="https://your-btcpay.example.com"
export BTCPAY_API_KEY="your_api_key"
export SWEEP_ADDRESS="your_destination_address"
python sweeper.py
```



For testing, use testnet, signet or regtest.

Hot wallet access via API: the API key’s user needs permission to use the hot wallet. If you get a 403, check the server policies and the key’s permissions.
Cooldown: it keeps the script from trying to sweep the same funds twice while the first transaction is unconfirmed.
Several wallets in one store: the script handles one on-chain wallet per store (BTC). 
