# /undosale

Approved by the owner on 2026-12-25 (in chat).

**Intent.** Someone who sells cats by accident can get them back, even if they only notice the next day.

- **What it does:** a mod picks a player, then one of their 25 newest sales. The player gets exactly those cats back and
  loses the points they were paid. It's all or nothing, and each sale can only be undone once.
- **Who can use it:** admins and `GIVE_CAT_ROLES`, like `/givecat`. Only the mod sees the panel; `#bot-logs` says who
  undid what.
- **Points already spent:** the undo is blocked, so nobody can buy a shop cat and get their sold cats back for free. A
  separate override button undoes it anyway and lets the player's points go below zero until they earn them back.
- **Older sales:** only sales made after this is deployed can be undone. Earlier ones are only in the log.

**Approaches.** Save each sale in the database (picked) or read sales back out of the log, which breaks if the log's
wording changes or old lines are deleted. A mod command (picked: it also works days later) or an Undo button on the sale.
