# BLADE & CO — демо-сайт барбершопа с записью и Telegram-ботом

3D-ножницы на тёмном фоне, онлайн-запись, уведомления мастеру в Telegram с кнопками «Подтвердить / Отменить».

## Файлы
- `main.py` — сервер (FastAPI), база SQLite, Telegram-бот
- `index.html` — весь сайт (Three.js для 3D подгружается с CDN)
- `requirements.txt`, `env.example`

## Шаг 1. Создай бота
1. В Telegram открой @BotFather → `/newbot`.
2. Придумай имя и username (должен заканчиваться на `bot`).
3. Скопируй токен вида `123456:ABC...`.

## Шаг 2. Запусти локально
```
python -m venv venv
venv\Scripts\activate        (Windows)   |   source venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
copy env.example .env        (Windows)   |   cp env.example .env        (Mac/Linux)
```
Открой `.env` и вставь `BOT_TOKEN`. Потом:
```
uvicorn main:app --reload
```
Сайт: http://127.0.0.1:8000

## Шаг 3. Узнай chat_id мастера
Напиши своему боту `/start`. Он ответит твоим `chat_id`. Вставь его в `.env` как `MASTER_CHAT_ID`, перезапусти сервер.
(Для настоящего мастера: он сам пишет боту `/start`, и ты берёшь его id.)

## Шаг 4. Проверь
Сделай запись на сайте. В Telegram придёт сообщение с кнопками. Команда `/today` показывает записи на сегодня.

## Шаг 5. Выложи в интернет (бесплатно)
1. Залей папку на GitHub (файл `.env` НЕ заливать!).
2. На render.com: New → Web Service → твой репозиторий.
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - В Environment добавь `BOT_TOKEN` и `MASTER_CHAT_ID`.
3. Получишь ссылку `https://...onrender.com` — её и отправляй клиентам.

Ограничения бесплатного Render: сервис засыпает через ~15 минут без заходов (первый заход ждёт ~30–60 сек), а база стирается при каждом деплое. Для демо это нормально. Для настоящего клиента нужен платный план с диском или маленький VPS.

## Как переделать под клиента
В `main.py` блок «Настройки салона»: название, услуги, цены, мастера, часы работы.
В `index.html`: цвета в `:root`, тексты, контакты. Чтобы 3D сменить на другую тему, меняется блок «3D ножницы» внизу.
