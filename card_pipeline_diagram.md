# Card Pipeline Diagram

```mermaid
flowchart LR
    A["polymeteo_unified.py\n(runtime state + weather_snapshot)"] --> B["card_renderers.py\nrender_station_snapshot_card()"]
    B --> C["telegram_weather_card.py\nrender_telegram_weather_card()"]
    C --> D["Telegram user output"]
    A -. tomorrow / legacy fallback only .-> E["city_reply_* stack"]
```

## Interpretation

- Solid arrows are canonical user-facing flow.
- Dotted arrows are non-canonical helper/fallback paths and should not be treated as the production renderer.
