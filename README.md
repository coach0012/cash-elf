# Cash Elf
Built during Fly.io Hack-mas 2026.

Upload a cash book CSV (date, description, account, money_in, money_out).
AI labels each new account name once, you approve it, and plain code then builds
the cash book and balance sheet with **0 AI calls**.

## How it uses Sprites
- Approved account types stay on the Sprite's disk.
- Gemini is called through a Sprites connector, so no API key is on the Sprite.
- The web page runs as a Sprite service.

## Limits
Cash basis only: no credit sales, amounts owed or depreciation. A wrong account
type still balances, so check the types before approving.

## Run your own
Add a Gemini connector, put its connection ID in `URL` in `cash.py`, then run
`cash.py` as a Sprite service on port 8080 with a `PASSCODE` variable.
