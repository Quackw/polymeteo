# Telegram Output

## Canonical pipeline

`runtime data -> weather_snapshot -> card_renderers.render_station_snapshot_card() -> telegram_weather_card.render_telegram_weather_card() -> Telegram`

## Single point of truth

- Canonical user-facing renderer: `telegram_weather_card.py`
- Canonical live bridge into that renderer: `card_renderers.py`
- Canonical runtime producer of `weather_snapshot`: `polymeteo_unified.py`

## Notes

- Standard and full live city cards now bypass the old presenter stack and render directly from `weather_snapshot`.
- The older `city_reply_*` stack remains only for non-canonical fallback/helper paths; in practice `city_reply_payload.py` survives as a tomorrow/fallback schema, while standard/full live cards bypass the stack.
- A layer is not considered deployed just because it builds payloads internally; it must materially affect the text sent to Telegram.
