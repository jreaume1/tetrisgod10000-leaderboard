# tetrisgod10000-leaderboard

## Setup

### Prerequisites
Install the uv package manager following the instructions specific to your OS:
https://docs.astral.sh/uv/getting-started/installation/

### Install
```
git clone https://github.com/jwjeffr/tetrisgod10000-leaderboard
cd tetrisgod10000-leaderboard
uv sync
```

`uv sync` installs everything for both the dashboard and the Discord bot.

To install only the dependencies for either the PopFlash Leaderboard Dashboard or the PopFlash Discord Bot, use these commands:
```
uv sync --only-group dashboard
uv sync --only-group bot
```

### Discord bot token
1. Acquire the Tetrisbot10000 Discord bot token from MatthewGaming.
2. Get a free API key from [TheCatAPI](https://thecatapi.com) (used by the cat commands).
3. Create a file named `.env` in the project folder containing:
   ```
   DISCORD_BOT_TOKEN="insert-discord-bot-token-here"
   CAT_API_KEY="insert-cat-api-key-here"
   ```
   
## Run (Windows/macOS/Linux)

### PopFlash Leaderboard Dashboard
```
uv run --only-group dashboard streamlit run main.py
```

### PopFlash Discord Bot
```
uv run --only-group bot bot.py
```

## Discord bot (Tetrisbot10000)

### Commands
| Command | What it does |
|---|---|
| `/catfact` | A random cat with a fun fact, saved to your collection. Sometimes one of the bot's own cats, which players see as "famous cats". Costs 25 points, and the price doubles after every 20 in a day. Every use gives some points back, more for rarer cats (see below), and there are bonuses for using it 25 to 1,000 times. Legendary cats can only turn up after 50 uses. Once every 90 seconds. |
| `/catinventory [user]` | Someone's cat collection, rarest first, and how many of the shop cats they have. Once every 30 seconds. |
| `/inspectcat cat` | The picture or GIF of a cat from your collection. |
| `/cattradeup` | Swap duplicate cats for a random cat from the next tier (see below). |
| `/cattrade user` | Trade cats with someone (see below). Once every 30 seconds. |
| `/catauction cat minutes [amount] [starting_bid]` | Auction cats to the highest bidder, for 1 minute or longer (see below). |
| `/catauctionhouse` | Every auction going on right now, ending soonest first, with a link to each one. |
| `/sellcats` | Sell duplicate cats for points. You choose which cats and how many of each, then review the sale before anything is sold. The review warns you if it's every duplicate you have in a tier. Each sale is announced in the channel. |
| `/catshop` | Your points and streak, and the cats you can only get by spending points. Sort them by price, or show one category: video game, exploding, famous meme or silly cats, or dogs. Some are locked until you've used `/catfact` enough times or have enough different cats. Cats bought in a row share one message: the newest cat, then a summary 15 seconds after the last one. |
| `/dailycatpoints` | Your daily points, more for each day in a row you use it (see below). If you already got them today, it says how long until you can again. |
| `/meow` | Gives 125 points, enough for 5 `/catfact`s. 3 times a day, at least 1 hour apart (see below for when days change). |
| `/catpoints [user]` | How many points you have, and your daily streak. Only you see it. Mods can pick a `user` to see someone else's (same people as `/givecat`). |
| `/catpointleaderboard [page]` | The top 10 players by how many points they have right now (spent points don't count). Anyone below zero is ranked last. Shows your own rank too. |
| `/catleaderboard [page]` | The top 10 cat collectors, ranked by most different cats (special and shop cats count here). On a tie, the rarer collection wins: most different legendaries, then epics, rares and uncommons, then whoever got there first. The bot gets every cat, including new ones, each time it starts, so it isn't ranked. Shows your own rank too. Pass `page` to see the next 10, and so on. |
| `/catalog only_missing [user] [page]` | Every famous cat and breed, marked ✅ found or ❌ not yet, with counts per tier, plus the special cats (a bonus outside the total) and the shop cats. The top line says how many cats they've found in all and how many shop cats they've bought. Limited edition special cats, like Beta Cat, only show for people who have them. `only_missing` lists just the ones left to find. It splits into pages when there are too many cats for one message. Once every 30 seconds. |
| `/givecat user cat` | Give someone a special cat (admins and the roles in `GIVE_CAT_ROLES`). |
| `/undosale user` | Give someone back the cats from a `/sellcats` sale and take back the points (same people as `/givecat`). |
| `/undopurchase user` | Take back a cat someone bought in `/catshop` and return the points (same people as `/givecat`). |
| `/givecatpoints user points` | Give someone up to 1,000,000 cat points, or take them with a negative number like `-1000` (they can go below zero). Announced in the channel (same people as `/givecat`). |
| `/ily [user]`, `/undress [user]` | Silly commands. Members with a no-ping role are never pinged. |
| `/getstats [stat] [user]` | PopFlash stats (not wired up yet). |

The cat commands work in `#cat-fact` and `#bot-test`; `/getstats` works in `#bot-test`. After an update that changes a
command, the bot posts a tip in `#cat-fact` about refreshing Discord, which calls the old version outdated.

The bot also posts its log to `#bot-logs`: startup, connection events, warnings, errors with tracebacks, and every slash command someone uses. Lines are batched every few seconds. When the bot starts, shuts down (Ctrl-C, SIGTERM or closing its terminal) or reconnects to Discord with a new session, it also posts a bold 🔄 / 🛑 / 🔌 alert there, outside the code blocks, so restarts are easy to spot. When something is logged as an error (a command crashing, failing to sync commands, and so on), the bot pings the `@Developer` role there after the log lines, at most once every 5 minutes; change the role with `LOG_PING_ROLE_ID` in `tetrisbot/config.py`. To ping a role that isn't mentionable, the bot needs the Mention @everyone, @here, and All Roles permission in that channel. Create the channel and hide it from everyone but the mods (the bot needs View Channel and Send Messages there); without it, the log only goes to the terminal.

### Trade-ups, points and the shop
Trade-ups and selling only ever take duplicates: you always keep one of each cat. Special and shop cats can't be
traded up, traded or sold, and none of these change "used /catfact N times" on the leaderboard.

| Tier | Trade up | Sells for | Points from the `/catfact` that found it |
|---|---|---|---|
| Common | 20 → 1 uncommon | 25 | 5 to 10 |
| Uncommon | 10 → 1 rare | 100 | 15 to 25 |
| Rare | 10 → 1 epic | 300 | 75 to 125 |
| Epic | not allowed | 1,000 | 300 to 500 |
| Legendary | | 2,500 | 1,000 to 1,500 |

A cat with a lower `weight` is harder to trade up to and sells for more: Pingus (0.5) sells for 5,000. Legendaries
can't be traded up to, so they only come from `/catfact`. Trade-up costs are in `TRADE_UPS` (`tetrisbot/cats/tradeup.py`);
sell values, what `/catfact` costs and gives, and the streak are in `tetrisbot/cats/points.py`.

In the `/cattradeup` panel, pick a cat and set how many of it to use, or press Auto-fill to fill the places that are
still empty. Auto-fill takes one of each duplicate before a second of any, and only uses cats with a `weight` below 1
(like EVUL FROG) when nothing else is left.

`/cattrade` works like Steam's trade window. Each player picks their own cats in a private panel, both press Ready,
then both press Confirm trade. Any change to the cats takes both players back to not ready. Unlike trade-ups, you can
trade your last copy of a cat; the window marks it with ⚠️. One side can be empty, for a gift. The trade closes after
10 minutes without a click, and every finished trade is logged to `#bot-logs`.

`/catauction` takes the cats out of the seller's collection when it starts and gives them back if nobody bids. It takes
the same cats as `/cattrade`, last copies included. The starting bid is what the cats sell for in `/sellcats` unless the
seller sets one, and each bid has to beat the last by at least 5%. The top bidder's points are held until they win or are
outbid. A bid in the last 30 seconds resets the clock to 30 seconds. An auction
of any length ends after 24 hours without a bid: the top bidder wins, or the cats go back if nobody bid. Sellers are
told this privately when they start one longer than that. Everyone can have one auction at a time, and can
cancel it any time before it ends: the cats and the top bidder's points go back, and everyone who bid is pinged.
Auctions are saved, so they carry on after a restart, and ones that ran out while the bot was off end when it's back. The rules are in `tetrisbot/cats/auction.py`. The bot needs View Channel and Send Messages in
the cat channels to post who won.

`/undosale` lists a player's 25 newest sales. A sale can't be undone if they've already spent the points, unless the mod
presses the override button, which lets their points go below zero until they earn them back. Every undo is logged to
`#bot-logs`. Discord hides the command from everyone but admins until you allow other roles in Server Settings →
Integrations → Tetrisbot10000.

`/undopurchase` works the same way for the player's 25 newest shop purchases. A purchase can't be undone once they've traded
or auctioned the cat away. Purchases made before this command existed aren't listed.

Using `/catfact` often enough gives a one-time bonus. Anyone who was already past one gets it with their next `/catfact`.

| Uses | 25 | 50 | 100 | 250 | 500 | 750 | 1,000 |
|---|---|---|---|---|---|---|---|
| Points | 100 | 200 | 500 | 1,500 | 2,500 | 3,000 | 5,000 |

Four special cats are given automatically the first time someone does something: Auction Cat (starting an auction or
bidding on one), Seller Cat (a sale), Marketplace Cat (buying a shop cat) and Trader Cat (a finished trade, for both
players). Someone who did it before these cats existed gets theirs the next time. Mods can also give them with `/givecat`.

`/dailycatpoints` gives 25 points for each day of your streak, up to 175 from day 7. Missing a day starts it over. Days
change at midnight UTC, so that's when it can be used again and when everyone gets 3 more `/meow`s. The 1-hour wait between
`/meow`s still counts across midnight. Using `/catfact` doesn't count towards the streak.

`/catfact` costs 25 points for the first 20 in a day. After every 20 the price doubles (50, then 100, then 200...), and it's back
to 25 when the day changes. So someone who plays for half an hour a day never pays more, but someone who spams it for hours
runs out of points, even if they sell every duplicate.

Someone who can't afford it can't use `/catfact` until they get more from `/meow`, `/dailycatpoints` or `/sellcats`. Being
turned away doesn't start the 90-second wait. If TheCatAPI can't be reached, they get their points back and it doesn't count.

### Layout
```
bot.py                  starts the bot (python -m tetrisbot works too)
tetrisbot/
  config.py             channels, role IDs, file locations, secrets
  client.py             the bot: loads the commands, syncs them, replies to command errors
  checks.py             who can use what, and who may be pinged
  logchannel.py         posts the log to #bot-logs
  cats/
    catalog.py          rarity tiers, odds and the custom cats
    shop_cats.json      the cats sold in /catshop
    shop_cats.py        reads shop_cats.json and checks it for mistakes
    christmas.py        the Christmas Day 2026 /catfact gift
    rolls.py            each custom cat's chance, and rolling for one
    inventory.py        everyone's cat collections, points, streaks and sales (cat_data/cats.db)
    tradeup.py          trade-up costs and odds
    trade.py            the state of an open trade between two players
    auction.py          the rules of an auction
    points.py           what cats sell for, and the daily streak
    catapi.py           TheCatAPI client
    embeds.py           how cat messages look
    panel_embeds.py     how the trade-up, sell, shop, trade and undo panels look
  commands/
    cats.py             /catfact /catinventory /inspectcat /catalog /catleaderboard /givecat
    tradeup.py          /cattradeup
    shop.py             /sellcats /catshop /catpoints /dailycatpoints /meow /catpointleaderboard /givecatpoints
    shopping.py         one message for all the shop cats someone buys in a row
    gifts.py            the special cats for someone's first auction, sale, purchase or trade
    auction.py          /catauction /catauctionhouse
    trade.py            /cattrade
    undosale.py         /undosale
    undopurchase.py     /undopurchase
    spin.py             the spin /catfact and /cattradeup share
    panels.py           the buttons and menus those five share
    fun.py              /ily /undress
    stats.py            /getstats
scripts/                one-off maintenance scripts
tests/                  pytest tests
assets/                 custom cat pictures
```

### Adding a custom cat
1. Put its picture (JPG, PNG or GIF) in `assets/`.
2. Add an entry to `CUSTOM_CATS` in `tetrisbot/cats/catalog.py`. Give it a `tier`. Tier odds in
   `TIER_CHANCE` are a little better than CS2 case odds (uncommon 17% instead of 15.98%, rare 3.5% instead of 3.2%, epic
   0.7% instead of 0.64%, legendary 0.3% instead of 0.26%), shared between
   the tier's cats; `TIER_USES_NEEDED` is how many `/catfact`s
   someone needs before they can get a tier (legendary: 50); give a cat `"weight": 0.5` to make it half as likely as the others in its tier. Cats with tier `"special"` are never rolled:
   give them out with `/givecat`. Add `"how_to_get"` to a special cat only if anyone can still get it. Add `"hidden": True` to keep its name secret in `/catalog`
   and `/catinventory` (it shows as "???" to anyone who hasn't found it, whoever's cats they're looking at). If the photo needs a credit, add `"credit"` and list it in
   `assets/CREDITS.md`.
3. Run the tests and the check (below). The tests check the new cat automatically; they don't need updating.

### Adding a shop cat
1. Put its picture (JPG, PNG or GIF, no spaces in the file name) in `assets/`.
2. Open `tetrisbot/cats/shop_cats.json` and copy the `_example` entry into the `"cats"` list, with a comma between cats:
   ```json
   "cats": [
     {
       "name": "Golden Cat",
       "title": "Your cat: Golden Cat!",
       "photo": "golden_cat.jpg",
       "category": "famous",
       "price": 25000,
       "uses_needed": 500,
       "facts": ["Something fun about the cat."]
     }
   ]
   ```
   `category` is `video game`, `exploding`, `famous` (popular meme cats), `silly` or `dog`. To add another one, put it in
   `CATEGORIES` in `tetrisbot/cats/shop_cats.py`.
   `uses_needed` is optional: it locks the cat until someone has used `/catfact` that many times. Cooler cats need more:
   25 or 50 for a few of the 400 and 500 point cats, 100 at 600 points, 250 at 800, 500 from 1,200, and 1,000 for Bingus.
   `cats_needed` works the same way with how many different cats someone has: 10 for a few of the 200 point cats, 25 at 250,
   50 at 300, 75 at 400, 100 at 500, and 150 for Infinite Cat. Keep it well below the number of cats there are to collect.
   Price cats by how cool they are: 50 to 125 for plain ones, 150 to 250 for funny ones, 300 to 500 for cool ones, 600 to
   1,200 for the coolest, and more only for icons like Bingus. The whole shop costs about 42,000 points, which takes about a month
   for someone who does 20 `/catfact`s a day (half an hour), sells their duplicates and uses `/meow` and `/dailycatpoints`.
   Bingus takes longer: 1,000 uses is 50 days at that pace.
3. Run the check (below), then restart the bot. A cat with a mistake is left out of the shop, and the check and
   `#bot-logs` say what's wrong with it. Don't rename a cat people already own, or it won't match theirs anymore.

### Tests and checks
```
uv run --only-group bot --only-group dev pytest
uv run --only-group bot python -m tetrisbot --check
```
`--check` loads every command without logging in to Discord, and fails if a custom cat's picture is missing
or a cat can never be rolled.

### Maintenance scripts
Run from the project folder on the bot server. They only show what they would do unless given `--write`,
and back up `cat_data/cats.db` first.
```
uv run --only-group bot python -m scripts.give_beta_cat     # give Beta Cat to everyone who used /catfact
uv run --only-group bot python -m scripts.give_christmas_cat # give Christmas Pingus to anyone who used /catfact on Christmas 2026
uv run --only-group bot python -m scripts.backfill_cats     # add catches from before the collection existed
```
