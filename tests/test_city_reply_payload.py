import unittest

from core.card_renderers import render_station_detailed_payload_card, render_station_payload_card
from core.city_reply_payload import CityDetailedPresentationPayload, build_city_reply_payload


class CityReplyPayloadTests(unittest.TestCase):
    def test_build_city_reply_payload_keeps_core_fields(self):
        payload = build_city_reply_payload(
            headline="<b>Paris 🇫🇷 (LFPG)</b>",
            subheadline="🕐 Твоё: <b>21:00</b>",
            status_label="⚠️ <b>Ответ сейчас частично ограничен.</b>",
            current_summary="🌡 Сейчас <b>22.0°C</b>",
            current_details=["💨 Ветер слабый", None],
            forecast_summary="🎯 <b>Максимум за день ожидаю около 23.5°C</b>",
            trust_label="Надёжность: средняя",
            freshness_label="Свежесть: данные свежие",
            reason_lines=["Первая причина", "", "Вторая причина", None, "Третья причина", "Четвёртая причина", "Пятая причина"],
            risk_line="⚠️ Ограничение: нужен контроль.",
            conclusion_line="Базовый сценарий устойчив.",
            metadata={"icao": "LFPG"},
        )

        self.assertEqual(payload.headline, "<b>Paris 🇫🇷 (LFPG)</b>")
        self.assertEqual(payload.status_label, "⚠️ <b>Ответ сейчас частично ограничен.</b>")
        self.assertEqual(payload.current_summary, "🌡 Сейчас <b>22.0°C</b>")
        self.assertEqual(payload.reason_lines, ["Первая причина", "Вторая причина", "Третья причина", "Четвёртая причина"])
        self.assertEqual(payload.metadata["icao"], "LFPG")

    def test_render_station_payload_card_uses_payload_sections(self):
        payload = build_city_reply_payload(
            headline="<b>Ankara 🇹🇷 (LTAC)</b>",
            subheadline="🕐 Местное: <b>11:49</b>",
            status_label="⚠️ <b>LTAC сейчас частично ограничен.</b>",
            verdict_line="База дня: <b>20.6°C</b>, риск-сценарий <b>21.3°C</b>. Сценарий пока держится; дождь пока не базовый риск.",
            now_lines=["METAR 10 мин | сейчас 18.0°C | темп +0.5°C/ч.", "Spread 7.0°C; небольшая облачность и умеренный ветер."],
            tmax_lines=["База: <b>20.6°C</b> | риск-сценарий: <b>21.3°C</b> | пик около <b>14:00</b>.", "TAF рядом: TX 21.0°C."],
            timing_lines=["Пик Tmax около 14:00 местного, до него ~2.0ч.", "Ближайшие часы выглядят сухими: явного окна дождя пока нет."],
            why_lines=["Главный драйвер — сухой воздух и ещё живой прогрев."],
            risk_lines=["Срежем Tmax, если облачность уплотнится.", "Подтвердит базу следующий METAR без разворота температуры."],
            current_summary="🌡 Сейчас <b>18.0°C</b>",
            current_details=["💨 Ветер умеренный"],
            forecast_summary="🎯 <b>Максимум за день ожидаю около 20.6°C</b>",
            trust_label="Надёжность: высокая",
            freshness_label="Свежесть: данные свежие",
            reason_lines=["Солнце ещё работает", "Сценарий читается устойчиво"],
            conclusion_line="Пока базовый сценарий выглядит устойчиво.",
        )

        text = render_station_payload_card(payload)

        self.assertIn("<b>ВЕРДИКТ</b>", text)
        self.assertIn("<b>СЕЙЧАС</b>", text)
        self.assertIn("<b>TMAX</b>", text)
        self.assertIn("<b>ТАЙМИНГ</b>", text)
        self.assertIn("<b>ПОЧЕМУ ТАК</b>", text)
        self.assertIn("<b>РИСК И ПЕРЕСМОТР</b>", text)
        self.assertIn("<b>ЧЕЛОВЕЧЕСКИЙ ВЫВОД</b>", text)
        self.assertIn("LTAC сейчас частично ограничен", text)
        self.assertIn("База дня", text)
        self.assertIn("14:00", text)
        self.assertIn("Срежем Tmax", text)
        self.assertIn("Пока базовый сценарий выглядит устойчиво", text)

    def test_render_station_detailed_payload_card_uses_detailed_sections(self):
        base_payload = build_city_reply_payload(
            headline="<b>Ankara 🇹🇷 (LTAC)</b>",
            subheadline="🕐 Местное: <b>11:49</b>",
            current_summary="unused",
            forecast_summary="unused",
            trust_label="Надёжность: средняя",
            freshness_label="Свежесть: данные свежие",
            reason_lines=["Причина 1"],
            detailed_lines=["Технический сигнал"],
            metadata={"model_agreement_line": "Модели в целом согласны"},
        )
        payload = CityDetailedPresentationPayload(
            base_payload=base_payload,
            current_block_lines=["\n━━━━━━━━━━━━━━━━━━━━━━━━", "🔵 <b>СЕЙЧАС</b>", "  текущая строка"],
            forecast_block_lines=["\n━━━━━━━━━━━━━━━━━━━━━━━━", "📊 <b>ПРОГНОЗ СЕГОДНЯ</b>", "  прогнозная строка"],
            key_signal_lines=["Технический сигнал"],
            trust_lines=["Надёжность: средняя", "Свежесть: данные свежие", "Модели в целом согласны"],
            expert_lines=["Итог: ожидаю MAX 22.0°C"],
            opportunity_lines=["Value нет"],
            yesterday_lines=["\n━━━━━━━━━━━━━━━━━━━━━━━━", "📊 Вчера: ⏳ данные накапливаются"],
            footer_lines=["🔗 https://example.com"],
        )

        text = render_station_detailed_payload_card(payload)

        self.assertIn("🔵 <b>СЕЙЧАС</b>", text)
        self.assertIn("📊 <b>ПРОГНОЗ СЕГОДНЯ</b>", text)
        self.assertIn("🧭 <b>ЧТО СЕЙЧАС ВАЖНО</b>", text)
        self.assertIn("🛡 <b>НАДЁЖНОСТЬ И СВЕЖЕСТЬ</b>", text)
        self.assertIn("🧠 <b>ПОДРОБНЫЙ РАЗБОР</b>", text)
        self.assertIn("💎 <b>РЫНОЧНЫЕ ВОЗМОЖНОСТИ</b>", text)


if __name__ == "__main__":
    unittest.main()
