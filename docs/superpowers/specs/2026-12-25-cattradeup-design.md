# /cattradeup design

Approved by the owner on 2026-12-25 (in chat).

**Intent.** Give duplicate cats a use, like CS2 trade-up contracts: hand in spare cats of one tier, get one
random cat from the next tier.

**Rules**

| Trade | Cost |
|---|---|
| common -> uncommon | 20 |
| uncommon -> rare | 10 |
| rare -> epic | 10 |
| epic -> legendary | not allowed |

- Commons cost more because /catfact gives so many of them.
- Legendaries can't be traded up to at all, so Pingus only ever comes from /catfact.
- Only duplicates can be handed in: a trade always leaves at least one of each cat.
- Special cats can't be handed in or won.
- The cat won is random, using the same `weight` as /catfact, so Slungus and EVUL FROG come up half as often as
  the others in their tier.
- "Used /catfact N times" on the leaderboard is counted separately from the cats someone owns, so trading
  doesn't change it.

**What players see.** A private panel (buttons and a menu) in #cat-fact or #bot-test: spares per tier, the cats put
in, and the odds (hidden cats show as "???" until found). Auto-fill, Clear and Trade up! buttons. After a short
case-opening style spin, the new cat is posted in the channel.

**Approaches**

1. In-chat panel from Discord's buttons and menus (picked): works in any server, nothing to host.
2. Discord Activity: a full app window, but unverified Activities only run in servers with fewer than 25 members
   for invited testers. Verifying needs the team owner's ID and makes the bot public for good. It also needs a
   public web address. The trade rules are kept apart from the panel so an Activity could reuse them.

**Not included.** Trading between players, choosing which cat you get, an Activity.
