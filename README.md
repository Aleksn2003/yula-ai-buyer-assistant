# Yula AI Buyer Assistant / ИИ-помощник покупателя на Юле

> **Work in progress / Проект в разработке.** This is an experimental personal project. Features, category coverage, search behavior, ranking quality, and setup instructions may change. It has not been validated as a production service.
>
> **Проект не завершён.** Это экспериментальный личный проект. Функции, охват категорий, работа поиска, качество рейтинга и инструкции могут меняться. Бот не проверен как готовый производственный сервис.

## Русский

Telegram-бот для поиска объявлений на Юле в Якутске и предварительной помощи покупателю. Бот собирает объявления по выбранной категории и типу товара, ограничивает выдачу бюджетом, анализирует выбранные карточки с помощью Gemini и формирует рейтинг с пояснениями. В чате можно задавать вопросы по найденным вариантам.

Анализ опирается на данные объявления и доступные фотографии. Он не подтверждает реальное состояние или исправность товара. Сомнительные детали нужно проверять лично и уточнять у продавца.

### Текущий статус

- Проект находится в активной разработке и предназначен для экспериментов.
- Поддержка и точность категорий пока неодинаковы; особенно проработана компьютерная техника.
- Поиск зависит от внутреннего API и структуры сайта Юлы, которые могут измениться.
- Выводы Gemini могут быть неполными или ошибочными; бот не гарантирует безопасность сделки или качество товара.
- Перед публичным размещением требуется собственная настройка, проверка и наблюдение за работой.

### Настройка

Требуется Python 3.10+ и установленный Google Chrome. Selenium и `webdriver-manager` используют Chrome для открытия сайта и загрузки драйвера.

1. Склонируйте репозиторий и перейдите в его папку.
2. Создайте и активируйте виртуальное окружение.
3. Установите зависимости:

   ```bash
   python -m pip install -r requirements.txt
   ```

4. Скопируйте `.env.example` в `.env` и заполните собственными значениями:
   - `TELEGRAM_TOKEN` — токен бота из BotFather.
   - `TELEGRAM_CHAT_ID` — числовой Telegram ID пользователя, которому разрешено управлять ботом.
   - `GEMINI_API_KEYS` — один или несколько Gemini API ключей через запятую.
   - `GEMINI_MODEL` — модель Gemini; по умолчанию используется значение из примера.
5. Запустите:

   ```bash
   python yula_bot.py
   ```

Не отправляйте `.env` в GitHub, чаты или скриншоты. Используйте только собственные ключи. Для непрерывной работы понадобится отдельный сервер и настройка перезапуска процесса.

## English

A Telegram bot that searches Youla listings in Yakutsk and provides preliminary buyer assistance. It collects listings for a selected category and item type, applies a maximum budget, analyzes selected listings with Gemini, and produces a ranked shortlist with explanations. Users can also ask questions about the results in Telegram.

The analysis is based on listing text and available photos. It does not verify the actual condition or operation of an item. Any uncertain details should be checked in person and confirmed with the seller.

### Current status

- This project is actively under development and intended for experimentation.
- Category coverage and accuracy are uneven; computer equipment is currently the most developed area.
- Search relies on Youla's internal API and website structure, which may change.
- Gemini can produce incomplete or incorrect conclusions. The bot does not guarantee a safe transaction or item quality.
- Self-configuration, validation, and operational monitoring are required before public deployment.

### Setup

Requires Python 3.10+ and Google Chrome. Selenium and `webdriver-manager` use Chrome to open the website and obtain a driver.

1. Clone the repository and enter its directory.
2. Create and activate a virtual environment.
3. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` and provide your own values:
   - `TELEGRAM_TOKEN` — token from BotFather.
   - `TELEGRAM_CHAT_ID` — numeric Telegram ID allowed to control the bot.
   - `GEMINI_API_KEYS` — one or more comma-separated Gemini API keys.
   - `GEMINI_MODEL` — Gemini model; defaults to the example value.
5. Run:

   ```bash
   python yula_bot.py
   ```

Never commit `.env` or share credentials in chats, screenshots, or issues. Use your own API keys. Continuous operation requires a server and process restart configuration.

## Copyright / Авторские права

Copyright © 2026 Aleksn2003. All rights reserved. The original source code, structure, prompts, and project documentation in this repository are the author's work. No license is granted to copy, modify, redistribute, or use these materials in another product without the author's prior written permission, except where applicable law or GitHub's Terms of Service provide otherwise. This notice does not claim ownership of Youla, Telegram, Google, Gemini, or other third-party names and services.

Авторские права © 2026 Aleksn2003. Все права защищены. Оригинальный исходный код, структура, промпты и документация проекта являются работой автора. Право копировать, изменять, распространять или использовать эти материалы в другом продукте не предоставляется без предварительного письменного разрешения автора, кроме случаев, предусмотренных применимым законодательством или Условиями использования GitHub. Это уведомление не заявляет прав на Юлу, Telegram, Google, Gemini и другие названия и сервисы третьих лиц.

This repository intentionally has no open-source license. Viewing the public repository does not grant a general license to reuse its contents. The copyright notice applies only to original material by the author; third-party libraries and services remain subject to their own terms.

В репозитории намеренно отсутствует лицензия открытого исходного кода. Просмотр публичного репозитория не предоставляет общего разрешения на повторное использование его содержимого. Уведомление относится только к оригинальным материалам автора; сторонние библиотеки и сервисы регулируются собственными условиями.
