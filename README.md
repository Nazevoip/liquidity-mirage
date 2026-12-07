# Liquidity Mirage

**How much of the liquidity Solana pools report is really there?**

Screeners rank pools by reported liquidity (`reserve_in_usd`). That number values both sides of a pool at the pool's own price. A token that trades in one pool, between a handful of wallets, can make that pool look like it holds billions.

Liquidity Mirage checks the Solana pools that report the most liquidity every day:

1. it gets the pools and tokens from the **CoinGecko API**;
2. it reads each pool's **token vaults on Solana mainnet**;
3. it values only the tokens that have an independent **CoinGecko market price**, and compares that with the reported number.

A pool where less than 5% of the reported liquidity is backed by independently priced assets is a **mirage**.

Live site: https://nazevoip.github.io/liquidity-mirage/ · Demo video (1:37): https://youtu.be/6iJfuSXQavg · Daily data: [`docs/data/latest.json`](docs/data/latest.json) · History: [`docs/data/history.json`](docs/data/history.json)

![Overview](docs/img/1-overview.png)
![A mirage pool, opened](docs/img/2-mirage-pool.png)
![Check a pool](docs/img/3-check-a-pool.png)

## What it found on the first scan (7 Dec 2026)

The 122 Solana pools with at least $25,000 of reported liquidity among the top, trending and most-traded pools (keyless run, before Megafilter access):

- They report **$9.05 billion** of liquidity. Vault balances worth **$137 million** have an independent CoinGecko price.
- **$8.91 billion (98%) sits in 17 mirage pools.**
- **Five pools of a "MONERO" token report $0.8–1.9 billion each.** The token uses Monero's name and ticker (XMR), is not listed on CoinGecko, and the pools price it close to the real XMR ($268–293 against $317). The real side of the largest one is 3,002 SOL (about $178,000).
- **A "USDT / USDT" pool reports $883 million.** Both tickers are spelled with Armenian, Cyrillic and Cherokee letters; neither token is listed. 24h volume: $609 million from 9 wallets.
- **An "ANSEM / USDC" pool reports $312 million** (found with *Check a pool*). Its USDC vault holds $25.69; 24h volume came from 2 wallets. The ticker belongs to another token.
- **Eight PumpSwap pools still reported $86,000–$135,000 while their vaults were empty.** In each, 1,300–2,000 wallets bought in 24h and 14–28 sold.

Numbers change with every scan; `docs/data/latest.json` has the evidence for each pool (vault accounts, amounts, prices).

## Who it is for

- **Bot and screener builders** who filter pools by liquidity: use `latest.json` to drop mirage pools.
- **Writers and analysts** who quote "the biggest pools on Solana": copy the daily recap or link a pool check.
- **Traders** who want to check one pool before trusting its liquidity: paste the address in *Check a pool*.

## How CoinGecko API is used

| Endpoint | What for |
|---|---|
| `/onchain/pools/megafilter?networks=solana&sort=reserve_in_usd_desc` | The pools that report the most liquidity (Analyst plan) |
| `/onchain/networks/solana/pools`, `/trending_pools` | Pools with the most volume, transactions and attention |
| `/onchain/networks/solana/tokens/multi/{addresses}` | Token symbol, name and `coingecko_coin_id` for both sides of every pool |
| `/simple/price` | CoinGecko's aggregated market price for every listed token: the independent price we value vaults at |
| `/coins/list?include_platform=true` | Listed Solana mints, to spot copycat tickers |
| `/coins/markets` (top 250) | Names, tickers and prices of the largest coins, to spot unlisted tokens that borrow them |

The browser tool (*Check a pool*) uses the same data from CoinGecko's keyless public endpoints, so no key ever reaches the browser. It reads Solana through PublicNode's free RPC, which answers browser requests for plain account reads.

## How Solana is used

All of this is read straight from Solana mainnet over JSON-RPC (read-only, no wallet needed):

- **Vault balances.** `getTokenAccountsByOwner` finds vaults owned by the pool account (Raydium CLMM, Orca Whirlpool, Meteora DLMM, PumpSwap). For programs that store vault addresses inside the pool account (Raydium AMM v4, Meteora DAMM v2 and others), the scanner decodes the account with `getAccountInfo`, takes the 32-byte keys stored next to the mint addresses, and checks them with `getMultipleAccounts`. The largest balance per mint wins, because anyone can send tokens to a pool address.
- **Token authorities.** `getMultipleAccounts` on each mint shows whether the mint authority and the freeze authority are still active.

## Verdicts and signals

- **Backed share** = value of the vault balances at CoinGecko prices ÷ reported liquidity.
- **Backed**: 35% or more. A normal pool of a new token against SOL sits near 50%, because only the SOL side has a market price.
- **Mostly self-priced**: 5% to 35%.
- **Mirage**: under 5%.
- **Signals**: borrowed identity (an unlisted token using the name or ticker of a top-250 coin), look-alike ticker (letters from other alphabets), copycat ticker, price gap above 20% against CoinGecko, more than $50,000 of 24h volume from fewer than 20 wallets, few sellers (200+ buyers, 5% or fewer as many sellers), empty vaults (under 1% of the reported number even at the pool's own prices), active mint or freeze authority on an unlisted token.

### Limits

- In concentrated-liquidity pools, part of the vault can sit outside the current price. "Backed" does not mean "tradable at this price".
- Tokens CoinGecko does not list count as $0, even honest new ones.
- Pools whose vaults cannot be found are marked *unchecked* and left out of the totals.
- Not investment advice. A mirage verdict says the reported number is not backed; it does not say a token is a scam.

## Run it

```bash
cp .env.example .env        # add ONE CoinGecko key (optional for a quick test)
python scanner/scan.py      # writes docs/data/latest.json and history.json
python -m http.server 8000 --directory docs
```

Python 3.10+ and no third-party packages. With no key, the scanner uses keyless public endpoints and is slow; with an Analyst key it also uses Megafilter.

The GitHub Action in `.github/workflows/scan.yml` runs the scan every day at 06:15 UTC and commits the new data. GitHub Pages serves `docs/`. Add the key as the repository secret `COINGECKO_PRO_API_KEY` (or `COINGECKO_DEMO_API_KEY`), and optionally `SOLANA_RPC_URL`.

## Built during the hackathon

Everything in this repository was built from 7 Dec 2026 for the Long Tail hackathon (CoinGecko API × Superteam), Analytics, Data & Media track.

## Attribution

Pool, token and price data: [Powered by CoinGecko API](https://www.coingecko.com/en/api?utm_source=liquidity-mirage&utm_medium=referral). On-chain pool data: [Source: GeckoTerminal](https://www.geckoterminal.com/?utm_source=liquidity-mirage&utm_medium=referral). This project is not affiliated with or endorsed by CoinGecko.

## License

MIT
