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
2. Create a file named `.env` in the project folder containing:
   ```
   DISCORD_BOT_TOKEN="insert-discord-bot-token-here"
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
