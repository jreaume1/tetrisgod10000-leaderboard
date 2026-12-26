# /cattrade design

Approved by the owner on 2026-12-25 (in chat).

**Intent.** Let players trade cats with each other, like Steam's classic trade window.

- `/cattrade @user` opens a trade in the channel. Each player changes their own side in a private panel.
- Both press Ready, then both press Confirm trade. Any change to the cats takes both back to not ready, and Ready
  doesn't work for a few seconds after the other player changes something, so nobody can swap a cat at the last second.
- Any cat /catfact can give may be traded, legendaries and someone's last copy included (marked as a last one). Shop
  cats, special cats and points can't.
- One side can be empty (a gift).
- Both collections are checked again at the end: everything moves or nothing does. Every trade is logged.
- It closes after 10 minutes without a click. Open trades are lost if the bot restarts; no cats move until the end.

**Approaches.** Live window (picked) or saved trade offers that can be answered hours later (more to build: offers have
to be stored and survive restarts). Duplicates only, or any cat (picked).
