# Cat points, /sellcats, /catshop and the daily streak

Approved by the owner on 2026-12-25 (in chat).

**Intent.** Something to grind for: sell duplicate cats for points, and spend points on cats that can't be
gotten any other way. The most expensive ones should feel like big achievements.

- **Selling:** duplicates only, so one of each cat always stays. Common 25, uncommon 100, rare 300, epic 1,000,
  legendary 2,500, divided by the cat's `weight` (Pingus 5,000). Special and shop cats can't be sold. Selling every
  duplicate from a tier asks "are you sure?" first, on a separate button.
  (Later on 2026-12-25 the owner asked for a review step on every sale; this one still gets the stronger warning.)
- **Trade-ups never earn points:** the cats handed in always sell for more than the cat that comes back.
- **Shop cats:** listed in `tetrisbot/cats/shop_cats.json`, which the owner fills in. One per person, never rolled, traded
  up to, given or sold. They count on the leaderboard as different cats. `uses_needed` can also lock a cat until
  someone has used /catfact that many times.
- **Prices:** 5,000 to 100,000 suggested. With every cat already found, a /catfact is worth about 62 points on
  average, so 100,000 is about 1,600 uses (40 hours of cooldowns).
- **Daily streak:** the first /catfact of the day gives 25 points x the streak, up to 175 from day 7. Missing a day
  starts over. Days change at midnight Eastern.

**Approaches.** A JSON file for shop cats (picked: the owner asked for it, and a typo in it can't stop the bot) or more
entries in catalog.py. Private panels (picked, same as /cattradeup) or slash command options for each sale.
