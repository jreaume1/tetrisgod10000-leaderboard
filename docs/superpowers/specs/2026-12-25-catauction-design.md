# /catauction design

Approved by the owner on 2026-12-25 (in chat).

**Intent.** Let players sell cats to the highest bidder for points.

- `/catauction cat minutes [amount] [starting_bid]`, 1 minute or longer with no maximum (first 5 to 30; the owner changed it). One kind of cat per auction, any amount of it.
  The starting bid defaults to what the cats sell for in /sellcats.
- Same cats as /cattrade: last copies are fine, special and shop cats aren't.
- The cats leave the seller's collection when it starts and come back if nobody bids.
- The top bidder's points are held. Being outbid gives them back right away, with a ping.
- Each bid has to beat the last by at least 5%. A bid in the last 30 seconds resets the clock to 30 seconds.
- 24 hours without a bid ends any auction, so really long ones don't run forever: the top bidder wins, or the cats go
  back if nobody bid.
- One auction per person at a time, no bidding on your own. The seller can cancel any time before it
  ends (first only before the first bid; the owner changed it): the top bidder's points go back and everyone who bid is pinged.
- At the end the winner gets the cats, the seller gets the points, and both are pinged (unless they have a no-ping role).
- `/catauctionhouse` lists every open auction, ending soonest first, with links (the owner asked for it while this was built).

**Approaches.** Saved in the database (picked: an auction holds people's cats and points, so it has to survive a
restart) or kept in memory like /cattrade. Points held while bidding (picked) or collected at the end, when the winner
may have spent them.
