# /undopurchase and /givecatpoints

Asked for by the owner on 2026-12-25 (in chat).

- **/undopurchase:** a mod picks a player, then one of their 25 newest shop purchases. The cat goes back and the player gets
  the price back. Works like /undosale: same people, only the mod sees it, `#bot-logs` says who undid what.
- **Cat already gone:** if they traded or auctioned it away, the undo is blocked. Otherwise they'd get their points back and
  someone would keep a free cat. There's no override; a mod can use /givecatpoints instead.
- **Older purchases:** only ones made after this is deployed can be undone.
- **/givecatpoints:** gives 1 to 1,000,000 points and announces it in the channel, like /givecat. A negative number takes
  points away instead, and can leave someone below zero (added later the same day).
