# OBD-II Decoder + Live Data Telegram Bot

A stateless Telegram webhook bot on Vercel. It decodes OBD-II codes, explains
symptoms, interprets live data screenshots and live data videos, and replies
with ranked causes, cheapest-first checks and a fix recommendation gated by a
confirming test — it never says "just replace X" without a test that proves it.

## Inputs

- Text fault code or symptoms, ideally with make, model, year, engine and mileage
- Live data screenshot as a photo or as a JPG, PNG or WebP document, up to 12 MB
- Live data video, video note, animation or document video, up to 60 seconds and 14 MB
- `/live` explains how to record useful live data safely
- Any language on request: add `answer in German`, `réponds en espagnol` or
  `جاوب بالدارجة` to a message or media caption and the whole answer, headings
  included, comes back in that language, dialect and script

Album messages arrive as separate Telegram updates, so the bot analyses one
screenshot or video at a time.

## Safety

Answers include a can-I-drive verdict and red lines for brakes, steering,
airbag, fuel leaks, overheating and flashing check-engine lights. The bot
never advises disabling safety systems or clearing a code to hide a fault.

## Stack

- Python serverless functions on Vercel (`api/webhook.py`, `api/setup.py`,
  `api/analyze.py`)
- Gemini via REST (`gemini-3.5-flash-lite` by default, override with
  `GEMINI_MODEL`)
- Telegram Bot API webhooks

## Deploy your own

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Get a Gemini API key from Google AI Studio.
3. Deploy this repo to Vercel and set the environment variables below
   (Production).
4. Redeploy, then call the protected setup endpoint once to register the
   Telegram webhook and bot commands.

## Environment variables

See `.env.example`. Never commit real values.

- `TELEGRAM_BOT_TOKEN` — from @BotFather
- `GEMINI_API_KEY` — from Google AI Studio
- `WEBHOOK_SECRET` — a long random string you choose; protects the setup
  endpoint
- `GEMINI_MODEL` — optional model override

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The tests mock Telegram and Gemini. They cover video, video note, document
image, document video, photo, text, `/live`, size and duration limits,
unsupported media and MIME normalisation.
