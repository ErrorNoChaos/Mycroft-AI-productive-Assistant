# Mycroft

Mycroft is Fahad's local-first personal AI voice assistant for macOS on Apple Silicon.

## Setup

Install dependencies inside the `aria` Conda environment:

```bash
/opt/anaconda3/envs/aria/bin/pip install -r requirements.txt
```

Initialize the database:

```bash
/opt/anaconda3/envs/aria/bin/python data/db_init.py
```

Start Mycroft:

```bash
/opt/anaconda3/envs/aria/bin/python main.py
```

The dashboard runs at:

```text
http://localhost:5001
```

## Google Calendar

To enable Google Calendar sync, place your OAuth client file at:

```text
config/credentials.json
```

Mycroft will create `config/token.json` after the first successful sign-in.

## LaunchAgent

Install auto-start on macOS:

```bash
cp launch_agents/com.mycroft.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.mycroft.plist
```

Logs are written to `/tmp/mycroft.log` and `/tmp/mycroft_error.log`.
